"""Gera acesso.js: os dados do painel criptografados por grupo de processos.

Uso:
    python gerar_acesso.py <cadastros.xlsx> <dados-fonte.json> <saida/acesso.js>
    python gerar_acesso.py --dados <chaves_grupos.json> <dados-fonte.json> <saida/acesso.js>

O primeiro modo (com a planilha de cadastros) também grava chaves_grupos.json ao lado do
dados-fonte.json. O modo --dados usa esse arquivo para regerar só os dados, sem precisar das
senhas (é o que roda na atualização pelo botão, no repositório privado painel-frotas-dados).

cadastros.xlsx: colunas USUARIO, PROCESSO, SENHA (primeira aba) e, opcional, ATUALIZA.
  PROCESSO = "todos" vê tudo. Vários processos: separe com ";".
  ATUALIZA = SIM: o usuário vê o botão "Atualizar dados", que pede ao GitHub para rodar a
  atualização (workflow .github/workflows/atualizar.yml). O token do GitHub que o botão usa
  vem da variável PAINEL_GH_TOKEN ou do arquivo token_atualizar.txt ao lado do dados-fonte.json
  (nunca no repositório) e vai trancado com a senha de cada usuário autorizado.
dados-fonte.json: os dados em texto puro (mesma estrutura do antigo dados.js).
  Esse arquivo NUNCA deve ir para o repositório.

Nada em acesso.js revela senhas, nomes de usuário ou dados sem a senha certa:
- cada grupo de processos tem uma chave aleatória (AES-256-GCM) que tranca os dados dele;
- cada usuário recebe essa chave trancada com uma chave derivada da senha (PBKDF2-SHA256);
- o usuário aparece só como hash, para a lista de nomes não ficar exposta.
"""
import base64, hashlib, json, os, re, sys, unicodedata
from datetime import datetime

import openpyxl
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

ITERACOES = 600_000
SENHA_MIN = 10


def b64(b):
    return base64.b64encode(b).decode()


def norm(s):
    return unicodedata.normalize("NFC", str(s or "")).strip()


def chave_proc(s):
    return norm(s).lower()


def id_usuario(u):
    return hashlib.sha256(("painel-frotas:" + norm(u).lower()).encode()).hexdigest()


def cifrar(chave, dados, aad):
    iv = os.urandom(12)
    return {"iv": b64(iv), "ct": b64(AESGCM(chave).encrypt(iv, dados, aad.encode()))}


def ler_cadastros(caminho):
    ws = openpyxl.load_workbook(caminho, data_only=True).worksheets[0]
    linhas = [r for r in ws.iter_rows(values_only=True) if any(c not in (None, "") for c in r)]
    cab = [norm(c).upper() for c in linhas[0]]
    try:
        iu, ip, isn = cab.index("USUARIO"), cab.index("PROCESSO"), cab.index("SENHA")
    except ValueError:
        sys.exit("A planilha precisa das colunas USUARIO, PROCESSO e SENHA. Encontrei: %s" % cab)
    ia = cab.index("ATUALIZA") if "ATUALIZA" in cab else None
    for n, r in enumerate(linhas[1:], start=2):
        atu = ia is not None and ia < len(r) and norm(r[ia]).upper() in ("SIM", "S", "X", "1")
        yield n, norm(r[iu]), norm(r[ip]), norm(r[isn]), atu


def token_atualizar(fonte):
    """Token do GitHub do botão Atualizar (só para disparar o workflow). Nunca vai para o repositório."""
    t = os.environ.get("PAINEL_GH_TOKEN", "").strip()
    pasta = os.path.dirname(os.path.abspath(fonte))
    for nome in ("token_atualizar.txt", "token_atualizar.txt.txt"):  # o Bloco de Notas às vezes dobra a extensão
        arq = os.path.join(pasta, nome)
        if not t and os.path.exists(arq):
            t = open(arq, encoding="utf-8-sig").read().strip()
    return t


def recorte(D, procs):
    """Cópia dos dados só com os processos do grupo (procs=None: tudo)."""
    d = json.loads(json.dumps(D))
    d["escopo"] = "todos" if procs is None else sorted(procs)
    if procs is None:
        return d
    d.pop("ativasOcultas", None)  # frotas ocultas não têm processo: só entram no total do escopo "todos"
    if "comportamento" in d:
        C = d["comportamento"]
        C["frotas"] = {f: v for f, v in C["frotas"].items() if chave_proc(v["processo"]) in procs}
        C["ev"] = [e for e in C["ev"] if e[2] in C["frotas"]]
        if "vlim" in C:
            C["vlim"] = dict(C["vlim"], ev=[e for e in C["vlim"]["ev"] if e[3] in C["frotas"]])
        if "mapa" in C:
            M = C["mapa"]
            ok = {i for i, g in enumerate(M["grupos"]) if chave_proc(g[1]) in procs}
            M["pts"] = [e for e in M["pts"] if e[2] in ok]
        C.pop("diverg", None)  # divergências ocorrências × tratativas: só no escopo "todos"
        if not C["ev"]:
            d.pop("comportamento")
    if "motorOcioso" in d:
        d["motorOcioso"]["veiculos"] = [v for v in d["motorOcioso"]["veiculos"] if chave_proc(v["processo"]) in procs]
        if not d["motorOcioso"]["veiculos"]:
            d.pop("motorOcioso")
    if "conectividade" in d:
        K = d["conectividade"]
        K["frotas"] = {f: v for f, v in K["frotas"].items() if chave_proc(v["processo"]) in procs}
        K["hist"] = {f: h for f, h in K["hist"].items() if f in K["frotas"]}
        K["atual"] = {f: a for f, a in K["atual"].items() if f in K["frotas"]}
        K["pendencias"] = [p for p in K["pendencias"] if p["f"] in K["frotas"]]
        if not K["frotas"]:
            d.pop("conectividade")
    if "permanencia" in d:
        P = d["permanencia"]
        P["veiculos"] = {f: v for f, v in P["veiculos"].items() if chave_proc(v["processo"]) in procs}
        P["eventos"] = [e for e in P["eventos"] if e[0] in P["veiculos"]]
        if not P["eventos"]:
            d.pop("permanencia")
    if "paradoLigado" in d:
        Q = d["paradoLigado"]
        Q["veiculos"] = {f: v for f, v in Q["veiculos"].items() if chave_proc(v["processo"]) in procs}
        Q["ev"] = [e for e in Q["ev"] if e[0] in Q["veiculos"]]
        if not Q["ev"]:
            d.pop("paradoLigado")
    if "kmFrotas" in d:  # só as frotas que o grupo enxerga
        vis_k = set((d.get("comportamento") or {}).get("frotas", {})) | set((d.get("permanencia") or {}).get("veiculos", {})) | \
            {v["id"] for v in (d.get("motorOcioso") or {}).get("veiculos", [])} | set((d.get("conectividade") or {}).get("frotas", {}))
        d["kmFrotas"] = {f: v for f, v in d["kmFrotas"].items() if f in vis_k}
    if "ativas" in d:  # só as frotas que o grupo enxerga
        vis = set((d.get("comportamento") or {}).get("frotas", {})) | set((d.get("permanencia") or {}).get("veiculos", {})) | \
            {v["id"] for v in (d.get("motorOcioso") or {}).get("veiculos", [])} | set((d.get("conectividade") or {}).get("frotas", {}))
        d["ativas"] = [f for f in d["ativas"] if f in vis]
    if "cameras" in d:
        M = d["cameras"]
        M["proc"] = {p: r for p, r in M["proc"].items() if chave_proc(p) in procs}
        M["lista"] = [x for x in M["lista"] if chave_proc(x["processo"]) in procs]
        if not M["proc"]:
            d.pop("cameras")
    return d


def unificar_processos(D):
    """Aplica o de-para de ferramentas/processos.json em todas as abas."""
    caminho = os.path.join(os.path.dirname(os.path.abspath(__file__)), "processos.json")
    if not os.path.exists(caminho):
        return
    mapa = {chave_proc(k): v for k, v in json.load(open(caminho, encoding="utf-8")).items() if not k.startswith("_")}
    # Mesmo processo escrito com e sem acento (ex.: EXPERIMENTACAO e EXPERIMENTAÇÃO, 17/11/2026): vira um só,
    # a grafia com acento (ou a mais comum).
    import unicodedata
    from collections import Counter
    sem_acento = lambda t: unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().upper().strip()
    vistos = Counter()
    regs0 = list(D.get("comportamento", {}).get("frotas", {}).values()) + D.get("motorOcioso", {}).get("veiculos", []) \
        + list(D.get("permanencia", {}).get("veiculos", {}).values()) + list(D.get("conectividade", {}).get("frotas", {}).values()) \
        + D.get("cameras", {}).get("lista", [])
    for x in regs0:
        if x.get("processo"):
            vistos[mapa.get(chave_proc(x["processo"]), x["processo"])] += 1
    for p in D.get("cameras", {}).get("proc", {}):
        vistos[mapa.get(chave_proc(p), p)] += 1
    grupos = {}
    for nome, n in vistos.items():
        grupos.setdefault(sem_acento(nome), []).append((nome != sem_acento(nome), n, nome))
    for lst in grupos.values():
        if len(lst) > 1:
            canon = max(lst)[2]
            for _, _, nome in lst:
                if nome != canon:
                    for k, v in list(mapa.items()):
                        if v == nome:
                            mapa[k] = canon
                    mapa[chave_proc(nome)] = canon
    def troca(x):
        if isinstance(x, dict) and "processo" in x:
            x["processo"] = mapa.get(chave_proc(x["processo"]), x["processo"])
    for v in D.get("comportamento", {}).get("frotas", {}).values(): troca(v)
    for v in D.get("motorOcioso", {}).get("veiculos", []): troca(v)
    for v in D.get("permanencia", {}).get("veiculos", {}).values(): troca(v)
    for v in D.get("conectividade", {}).get("frotas", {}).values(): troca(v)
    if "cameras" in D:
        M = D["cameras"]
        for v in M["lista"]: troca(v)
        tot = {}
        for p, r in M["proc"].items():
            p2 = mapa.get(chave_proc(p), p)
            t = tot.setdefault(p2, {"n": 0, "st": {}, "gps": {}, "tk": 0, "ev": 0})
            for k in ("n", "tk", "ev"):
                t[k] += r[k]
            for k in ("st", "gps"):
                for s2, n in r[k].items():
                    t[k][s2] = t[k].get(s2, 0) + n
        M["proc"] = tot


def processos_informados():
    caminho = os.path.join(os.path.dirname(os.path.abspath(__file__)), "processos_frotas.json")
    if not os.path.exists(caminho):
        return {}
    return {norm(k): norm(v) for k, v in json.load(open(caminho, encoding="utf-8")).items() if not k.startswith("_")}


def aplicar_processos_informados(D):
    """Processo informado pelo usuário (ferramentas/processos_frotas.json) vale em todas as abas."""
    pi = processos_informados()
    if not pi:
        return
    for f, v in D.get("comportamento", {}).get("frotas", {}).items():
        if f in pi: v["processo"] = pi[f]
    for f, v in D.get("permanencia", {}).get("veiculos", {}).items():
        if f in pi: v["processo"] = pi[f]
    for f, v in D.get("conectividade", {}).get("frotas", {}).items():
        if f in pi: v["processo"] = pi[f]
    for v in D.get("motorOcioso", {}).get("veiculos", []):
        if v["id"] in pi: v["processo"] = pi[v["id"]]
    for x in D.get("cameras", {}).get("lista", []):
        if x["f"] in pi: x["processo"] = pi[x["f"]]
    for f, v in D.get("paradoLigado", {}).get("veiculos", {}).items():
        if f in pi: v["processo"] = pi[f]


def aplicar_grupos_informados(D):
    """Grupo de veículos (e tipo de frota) informado pelo usuário (ferramentas/grupos_frotas.json, 10/12/2026): vale em
    todas as abas que trazem o grupo, corrigindo o cadastro do relatório (ex.: 30156 vinha como Caminhão Canavieiro)."""
    caminho = os.path.join(os.path.dirname(os.path.abspath(__file__)), "grupos_frotas.json")
    if not os.path.exists(caminho):
        return
    gi = {norm(k): v for k, v in json.load(open(caminho, encoding="utf-8")).items() if not k.startswith("_")}
    if not gi:
        return
    def ap(f, v):
        x = gi.get(f)
        if not x or not isinstance(v, dict):
            return
        if x.get("grupo") and "grupo" in v:
            v["grupo"] = x["grupo"].upper() if v["grupo"] and v["grupo"] == v["grupo"].upper() else x["grupo"]
        if x.get("frota") and "frota" in v:
            v["frota"] = x["frota"]
    for sec, k in (("comportamento", "frotas"), ("permanencia", "veiculos"), ("conectividade", "frotas"), ("paradoLigado", "veiculos")):
        for f, v in D.get(sec, {}).get(k, {}).items():
            ap(f, v)
    for v in D.get("motorOcioso", {}).get("veiculos", []):
        ap(v.get("id"), v)
    for x in D.get("cameras", {}).get("lista", []):
        ap(x.get("f"), x)


def responsaveis_por_processo():
    caminho = os.path.join(os.path.dirname(os.path.abspath(__file__)), "responsaveis_processo.json")
    if not os.path.exists(caminho):
        return {}
    return {chave_proc(k): norm(v) for k, v in json.load(open(caminho, encoding="utf-8")).items() if not k.startswith("_")}


def responsaveis_por_frota():
    caminho = os.path.join(os.path.dirname(os.path.abspath(__file__)), "responsaveis_frotas.json")
    if not os.path.exists(caminho):
        return {}
    return {norm(k): norm(v) for k, v in json.load(open(caminho, encoding="utf-8")).items() if not k.startswith("_")}


def responsavel_do_processo(processo, padrao="", frota=None):
    """Responsável informado para a frota (ferramentas/responsaveis_frotas.json) ou, sem ele, o fixo do processo
    (ferramentas/responsaveis_processo.json); sem regra, fica o do cadastro."""
    if frota is not None:
        rf = responsaveis_por_frota()
        if norm(frota) in rf:
            return rf[norm(frota)]
    return responsaveis_por_processo().get(chave_proc(processo), padrao)


def aplicar_responsaveis(D):
    """Responsável por processo informado pelo usuário vale em todas as abas que mostram responsável."""
    rp = responsaveis_por_processo()
    rf = responsaveis_por_frota()
    regs = list(D.get("conectividade", {}).get("frotas", {}).items()) + list(D.get("permanencia", {}).get("veiculos", {}).items()) \
        + [(v["id"], v) for v in D.get("motorOcioso", {}).get("veiculos", [])] + list(D.get("paradoLigado", {}).get("veiculos", {}).items())
    for f, v in regs:
        if "responsavel" not in v:
            continue
        if norm(f) in rf:  # responsável da frota tem prioridade (vazio = sem responsável)
            v["responsavel"] = rf[norm(f)]
            continue
        r = rp.get(chave_proc(v.get("processo")))
        if r:
            v["responsavel"] = r
    # Comportamental (filtro Responsável, desde 17/11/2026): responsável da frota > do processo > o que a frota tem nas outras abas.
    outras = {}
    for f, v in regs:
        if v.get("responsavel"):
            outras.setdefault(norm(f), v["responsavel"])
    for f, v in D.get("comportamento", {}).get("frotas", {}).items():
        if norm(f) in rf:
            v["responsavel"] = rf[norm(f)]
        else:
            v["responsavel"] = rp.get(chave_proc(v.get("processo"))) or outras.get(norm(f), "")


def completar_processos(D):
    """Frota sem processo numa aba e com processo em outra: usa o processo da outra aba.
    Com mais de um processo nas outras abas, vale o que aparece em mais abas; empate segue a ordem
    Conectividade, Comportamental, Motor ocioso, Permanência, Câmeras. Devolve {frota: processo} preenchidos."""
    vazio = lambda p: not norm(p) or chave_proc(p) == chave_proc("SEM PROCESSO")
    regs = []  # (aba, frota, registro)
    for f, v in D.get("conectividade", {}).get("frotas", {}).items(): regs.append((0, f, v))
    for f, v in D.get("comportamento", {}).get("frotas", {}).items(): regs.append((1, f, v))
    for v in D.get("motorOcioso", {}).get("veiculos", []): regs.append((2, v["id"], v))
    for f, v in D.get("permanencia", {}).get("veiculos", {}).items(): regs.append((3, f, v))
    for x in D.get("cameras", {}).get("lista", []): regs.append((4, x["f"], x))
    for f, v in D.get("paradoLigado", {}).get("veiculos", {}).items(): regs.append((5, f, v))
    cand = {}
    for aba, f, v in regs:
        if not vazio(v.get("processo")):
            c = cand.setdefault(norm(f), {}).setdefault(v["processo"], [0, 9])
            c[0] += 1; c[1] = min(c[1], aba)
    feitos = {}
    for aba, f, v in regs:
        if aba == 4 or not vazio(v.get("processo")) or norm(f) not in cand:
            continue  # Câmeras só servem de fonte (os totais por processo já vêm prontos)
        p = sorted(cand[norm(f)].items(), key=lambda kv: (-kv[1][0], kv[1][1]))[0][0]
        v["processo"] = p; feitos[norm(f)] = p
    return feitos


def remover_ocorrencias(D):
    """Tira do Comportamental as ocorrências de ferramentas/ocorrencias_excluidas.json."""
    caminho = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ocorrencias_excluidas.json")
    C = D.get("comportamento")
    if not os.path.exists(caminho) or not C:
        return 0
    import datetime
    ini = datetime.date.fromisoformat(C["inicio"])
    tipos = {t["id"]: i for i, t in enumerate(C["tipos"])}
    tirados = 0
    for o in json.load(open(caminho, encoding="utf-8")).get("ocorrencias", []):
        dia = (datetime.date.fromisoformat(o["data"]) - ini).days
        ti = tipos.get(o["tipo"])
        resta = o.get("qtd")
        for e in C["ev"]:
            if e[0] == dia and e[1] == ti and norm(e[2]) == norm(o["frota"]) and e[3] > 0:
                n = e[3] if resta is None else min(e[3], resta)
                e[3] -= n; tirados += n
                if resta is not None:
                    resta -= n
                    if resta <= 0: break
    C["ev"] = [e for e in C["ev"] if e[3] > 0]
    # mesmo pedido no mapa de calor
    for o in json.load(open(caminho, encoding="utf-8")).get("ocorrencias", []):
        dia = (datetime.date.fromisoformat(o["data"]) - ini).days
        ti, resta = tipos.get(o["tipo"]), o.get("qtd")
        for e in C.get("pts", []):
            if e[0] == dia and e[1] == ti and norm(e[2]) == norm(o["frota"]) and e[5] > 0:
                n = e[5] if resta is None else min(e[5], resta)
                e[5] -= n
                if resta is not None:
                    resta -= n
                    if resta <= 0: break
    if "pts" in C:
        C["pts"] = [e for e in C["pts"] if e[5] > 0]
    return tirados


def aplicar_de_para(D):
    """Junta na frota certa os registros que vieram pela placa (ferramentas/frotas_de_para.json)."""
    caminho = os.path.join(os.path.dirname(os.path.abspath(__file__)), "frotas_de_para.json")
    if not os.path.exists(caminho):
        return
    dp = {norm(k).upper(): norm(v) for k, v in json.load(open(caminho, encoding="utf-8")).items() if not k.startswith("_")}
    nf = lambda f: dp.get(norm(f).upper(), f)
    def juntar_dict(d):  # mantém o registro da frota certa; o da placa só entra se ela não existir
        out = {}
        for f, v in d.items():
            if norm(f).upper() not in dp:
                out[f] = v
        for f, v in d.items():
            if norm(f).upper() in dp:
                out.setdefault(nf(f), v)
        return out
    if "comportamento" in D:
        C = D["comportamento"]
        C["frotas"] = juntar_dict(C["frotas"])
        soma = {}
        for e in C["ev"]:
            k = (e[0], e[1], nf(e[2])) + tuple(e[4:]); soma[k] = soma.get(k, 0) + e[3]
        C["ev"] = sorted([list(k[:3]) + [n] + list(k[3:]) for k, n in soma.items()])
        for e in C.get("pts", []):
            e[2] = nf(e[2])
    if "permanencia" in D:
        P = D["permanencia"]
        P["veiculos"] = juntar_dict(P["veiculos"])
        for e in P["eventos"]:
            e[0] = nf(e[0])
    if "conectividade" in D:
        K = D["conectividade"]
        hist = {}
        for f, h in sorted(K["hist"].items(), key=lambda x: norm(x[0]).upper() in dp):  # frota certa primeiro
            g = nf(f)
            if g in hist:  # dia a dia, completa com o que só a placa tinha
                hist[g] = "".join(a if a != "." else b for a, b in zip(hist[g], h))
            else:
                hist[g] = h
        K["hist"] = hist
        K["frotas"] = juntar_dict(K["frotas"])
        K["atual"] = juntar_dict(K["atual"])
        for p in K.get("pendencias", []):
            p["f"] = nf(p["f"])
    if "motorOcioso" in D:
        M = D["motorOcioso"]
        por = {}
        for v in sorted(M["veiculos"], key=lambda v: norm(v["id"]).upper() in dp):
            g = nf(v["id"])
            if g in por:
                x = por[g]
                x["ligado"] = [round(a + b, 2) for a, b in zip(x["ligado"], v["ligado"])]
                x["ocioso"] = [round(a + b, 2) for a, b in zip(x["ocioso"], v["ocioso"])]
                for c in ("dl", "do"):  # últimos 14 dias (Resumo)
                    if c in x and c in v:
                        x[c] = [round(a + b, 2) for a, b in zip(x[c], v[c])]
                x["dias"] += v["dias"]
            else:
                por[g] = dict(v, id=g)
        M["veiculos"] = sorted(por.values(), key=lambda v: v["id"])
    if "cameras" in D:
        for x in D["cameras"]["lista"]:
            x["f"] = nf(x["f"])
    if "paradoLigado" in D:
        Q = D["paradoLigado"]
        Q["veiculos"] = juntar_dict(Q["veiculos"])
        for e in Q["ev"]:
            e[0] = nf(e[0])


def compactar_mapa(D):
    """Mapa de calor do Comportamental, compacto para o site: células de ~500 m, semana (dia // 7, a contar
    do início dos dados, para filtrar por período) e grupos [tipo de frota, processo, gerência] no lugar da
    frota. Fica em comportamento.mapa = {cel, grupos, locais, pts: [semana, tipo, grupo, lat, lon, local, n]}.
    Desde 17/11/2026 o 3º item do grupo é o responsável (antes, a gerência)."""
    C = D.get("comportamento")
    if not C or "pts" not in C:
        return
    N, F, CEL = C["ndias"], C["frotas"], 5  # célula em milésimos de grau
    grupos, gi, cont = [], {}, {}
    for d, t, f, la, lo, n, li in C.pop("pts"):
        v = F.get(f)
        if not v:
            continue
        # 7º item (10/12/2026): grupo de veículos (Veículos Leves, Caminhão Canavieiro...), para o filtro do Comportamental.
        g = (v.get("frota"), v.get("processo"), v.get("responsavel", ""), v.get("gerente", ""), v.get("gestor", ""), v.get("lider", ""), v.get("grupo", ""))
        if g not in gi:
            gi[g] = len(grupos); grupos.append(list(g))
        k = (d // 7, t, gi[g], int(round(la / CEL)), int(round(lo / CEL)), li)
        cont[k] = cont.get(k, 0) + n
    C["mapa"] = {"cel": CEL / 1000.0, "grupos": grupos, "locais": C.pop("locais", []),
                 "pts": sorted(list(k) + [n] for k, n in cont.items())}


def aplicar_hierarquia(D):
    """Gerente, gestor e líder de cada frota do Comportamental (ferramentas/hierarquia_frotas.json, 19/11/2026).
    O coordenador é o responsável. O gerente da planilha passa na frente da gerência que vem das ocorrências."""
    caminho = os.path.join(os.path.dirname(os.path.abspath(__file__)), "hierarquia_frotas.json")
    if not os.path.exists(caminho):
        return
    H = json.load(open(caminho, encoding="utf-8")).get("frotas", {})
    # Trocas de responsável (ex.: Cristiano Colucci passou a gestor; o coordenador é Jeanrrion Renan).
    ct = os.path.join(os.path.dirname(os.path.abspath(__file__)), "trocas_responsavel.json")
    trocas = json.load(open(ct, encoding="utf-8")).get("trocas", {}) if os.path.exists(ct) else {}
    gestor_troca = {}
    regs_t = list(D.get("comportamento", {}).get("frotas", {}).items()) + list(D.get("conectividade", {}).get("frotas", {}).items()) \
        + list(D.get("permanencia", {}).get("veiculos", {}).items()) + [(v.get("id"), v) for v in D.get("motorOcioso", {}).get("veiculos", [])] \
        + list(D.get("paradoLigado", {}).get("veiculos", {}).items())
    for f, v in regs_t:
        t = trocas.get(v.get("responsavel") or "")
        if t:
            v["responsavel"] = t["coordenador"]
            if t.get("gestor"):
                gestor_troca[norm(f)] = t["gestor"]
    H = {k: dict(v) for k, v in H.items()}
    for f, g in gestor_troca.items():
        H.setdefault(f, {}).setdefault("gestor", g)
    # Gerente de todas as frotas de um coordenador (ex.: Ednaldo -> Fábio Pozzi).
    gpc = json.load(open(caminho, encoding="utf-8")).get("gerente_por_coordenador", {})
    if gpc:
        for f, v in regs_t:
            gr = gpc.get(v.get("responsavel") or "")
            if gr:
                H.setdefault(norm(f), {})["gerente"] = gr
    # Gerente pelo processo (11/12/2026): Manutenção Automotiva = Otto; Transporte e CTT (Colheita) = Fábio Pozzi;
    # Facilities = Danilo; Tratos, Pulverizadores, Experimentação e Vinhaça = Marcos Rodrigues. Vale para toda frota do processo.
    gpp = {norm(k).upper(): v for k, v in json.load(open(caminho, encoding="utf-8")).get("gerente_por_processo", {}).items() if not k.startswith("_")}
    if gpp:
        for f, v in regs_t:
            gr = gpp.get(norm(v.get("processo") or "").upper())
            if gr:
                H.setdefault(norm(f), {})["gerente"] = gr
                if v in D.get("conectividade", {}).get("frotas", {}).values():
                    v["gerente"] = gr
    for f, v in D.get("comportamento", {}).get("frotas", {}).items():
        h = H.get(norm(f)) or H.get(str(f)) or {}
        for k in ("gerente", "gestor", "lider"):
            if h.get(k):
                v[k] = h[k]
            else:
                v.pop(k, None)
        if h.get("gerente"):
            v["gerencia"] = h["gerente"]
    # Mesma hierarquia no Motor ocioso e na Permanência (filtros desde 19/11/2026).
    regs = list(D.get("permanencia", {}).get("veiculos", {}).items()) + [(v.get("id"), v) for v in D.get("motorOcioso", {}).get("veiculos", [])] \
        + list(D.get("paradoLigado", {}).get("veiculos", {}).items())
    for f, v in regs:
        h = H.get(norm(f)) or H.get(str(f)) or {}
        for k in ("gerente", "gestor", "lider"):
            if h.get(k):
                v[k] = h[k]
            else:
                v.pop(k, None)


def remover_ocultas(D):
    """Esconde de todas as abas as frotas de ferramentas/frotas_ocultas.json (ativas, sem dono definido, 29/11/2026).
    Guarda em D["ativasOcultas"] quantas delas são ativas, para o total de veículos ativos sem filtro."""
    caminho = os.path.join(os.path.dirname(os.path.abspath(__file__)), "frotas_ocultas.json")
    if not os.path.exists(caminho):
        return
    oc = [norm(f).upper() for f in json.load(open(caminho, encoding="utf-8"))["frotas"]]
    try:
        A = {norm(f).upper(): v for f, v in json.load(open(os.path.join(os.path.dirname(caminho), "frotas_ativas.json"), encoding="utf-8"))["frotas"].items()}
    except (OSError, ValueError, KeyError):
        A = {}
    D["ativasOcultas"] = sum(1 for f in oc if A.get(f, True) is True)
    remover_excluidas(D, caminho)


def remover_excluidas(D, caminho=None):
    """Tira de todas as abas as frotas de ferramentas/frotas_excluidas.json (inativas)."""
    caminho = caminho or os.path.join(os.path.dirname(os.path.abspath(__file__)), "frotas_excluidas.json")
    if not os.path.exists(caminho):
        return
    fora = {norm(f).upper() for f in json.load(open(caminho, encoding="utf-8"))["frotas"]}
    sai = lambda f: norm(f).upper() in fora
    if "comportamento" in D:
        C = D["comportamento"]
        C["frotas"] = {f: v for f, v in C["frotas"].items() if not sai(f)}
        C["ev"] = [e for e in C["ev"] if not sai(e[2])]
        if "vlim" in C:
            C["vlim"]["ev"] = [e for e in C["vlim"]["ev"] if not sai(e[3])]
        if "pts" in C:
            C["pts"] = [e for e in C["pts"] if not sai(e[2])]
    if "motorOcioso" in D:
        D["motorOcioso"]["veiculos"] = [v for v in D["motorOcioso"]["veiculos"] if not sai(v.get("id", ""))]
    if "permanencia" in D:
        P = D["permanencia"]
        P["veiculos"] = {f: v for f, v in P["veiculos"].items() if not sai(f)}
        P["eventos"] = [e for e in P["eventos"] if not sai(e[0])]
    if "conectividade" in D:
        K = D["conectividade"]
        for k in ("frotas", "hist", "atual"):
            K[k] = {f: v for f, v in K[k].items() if not sai(f)}
        K["pendencias"] = [p for p in K.get("pendencias", []) if not sai(p["f"])]
    if "cameras" in D:
        D["cameras"]["lista"] = [x for x in D["cameras"]["lista"] if not sai(x["f"])]
    if "paradoLigado" in D:
        Q = D["paradoLigado"]
        Q["veiculos"] = {f: v for f, v in Q["veiculos"].items() if not sai(f)}
        Q["ev"] = [e for e in Q["ev"] if not sai(e[0])]
    if "kmFrotas" in D:
        D["kmFrotas"] = {f: v for f, v in D["kmFrotas"].items() if not sai(f)}


def remover_locais(D):
    """Tira das permanências os locais de ferramentas/locais_excluidos.json."""
    caminho = os.path.join(os.path.dirname(os.path.abspath(__file__)), "locais_excluidos.json")
    if not os.path.exists(caminho) or "permanencia" not in D:
        return
    fora = {norm(n).lower() for n in json.load(open(caminho, encoding="utf-8"))["locais"]}
    P = D["permanencia"]
    ix = {i for i, l in enumerate(P["locais"]) if norm(l["nome"]).lower() in fora}
    P["eventos"] = [e for e in P["eventos"] if e[4] not in ix]


def marcar_ativas(D):
    """Marca no Motor ocioso as frotas inativas (inativa: 1) pela ferramentas/frotas_ativas.json, para o painel
    mostrar quantos veículos ativos e inativos há em qualquer período (22/11/2026). Frota fora da lista conta como ativa."""
    caminho = os.path.join(os.path.dirname(os.path.abspath(__file__)), "frotas_ativas.json")
    if not os.path.exists(caminho) or "motorOcioso" not in D:
        return
    A = {norm(f).upper(): v for f, v in json.load(open(caminho, encoding="utf-8"))["frotas"].items()}
    # Lista das frotas ativas (28/11/2026): o painel conta quantas ativas há para os filtros escolhidos.
    try:
        ina = {norm(f).upper() for f in json.load(open(os.path.join(os.path.dirname(caminho), "frotas_inativas.json"), encoding="utf-8"))["frotas"]}
    except (OSError, ValueError, KeyError):
        ina = set()
    D["ativas"] = sorted(f for f, v in A.items() if v is True and f not in ina)
    for v in D["motorOcioso"].get("veiculos", []):
        if A.get(norm(v.get("id", "")).upper()) is False:
            v["inativa"] = 1
        else:
            v.pop("inativa", None)


def remover_inativas(D):
    """Tira da Conectividade (frota atual) as frotas de ferramentas/frotas_inativas.json; o histórico das outras abas fica."""
    caminho = os.path.join(os.path.dirname(os.path.abspath(__file__)), "frotas_inativas.json")
    if not os.path.exists(caminho) or "conectividade" not in D:
        return
    fora = {norm(f).upper() for f in json.load(open(caminho, encoding="utf-8"))["frotas"]}
    sai = lambda f: norm(f).upper() in fora
    K = D["conectividade"]
    for k in ("frotas", "hist", "atual"):
        K[k] = {f: v for f, v in K[k].items() if not sai(f)}
    K["pendencias"] = [p for p in K.get("pendencias", []) if not sai(p["f"])]


def km_frotas(D, fonte):
    """Km por frota e mês do Boletim do Veículo (base/km_veiculos.json, ao lado do dados-fonte), para a aba Indicadores (03/12/2026).
    D["kmFrotas"] = {frota: {"YYYY-MM": [km, horas ignição, horas parado ligado]}}."""
    cam = os.path.join(os.path.dirname(os.path.abspath(fonte)), "km_veiculos.json")
    if not os.path.exists(cam):
        return
    V = json.load(open(cam, encoding="utf-8"))["veiculos"]
    # O prefixo do boletim às vezes vem com sufixo ("40688 - NOVO", "30013 - Inativo"): junta tudo no número da frota.
    K = {}
    for f, v in V.items():
        m0 = re.match(r"\s*([^\s-]+)", str(f))
        if not m0:
            continue
        k = norm(m0.group(1)).upper()
        for m, z in v["meses"].items():
            a = K.setdefault(k, {}).setdefault(m, [0.0, 0.0, 0.0])
            a[0] = round(a[0] + z["km"], 1); a[1] = round(a[1] + z["ign"], 1); a[2] = round(a[2] + z["pl"], 1)
    D["kmFrotas"] = K


def preparar(fonte):
    D = json.load(open(fonte, encoding="utf-8"))
    km_frotas(D, fonte)
    unificar_processos(D)
    aplicar_de_para(D)
    aplicar_processos_informados(D)
    aplicar_grupos_informados(D)
    feitos = completar_processos(D)
    aplicar_responsaveis(D)
    aplicar_hierarquia(D)
    if feitos:
        print("%d frota(s) sem processo completadas pelo processo de outra aba" % len(feitos))
    remover_excluidas(D)
    remover_ocultas(D)
    remover_inativas(D)
    marcar_ativas(D)
    remover_locais(D)
    tiradas = remover_ocorrencias(D)
    if tiradas:
        print("%d ocorrência(s) do Comportamental desconsiderada(s)" % tiradas)
    compactar_mapa(D)
    return D


def escrever(saida, pacote):
    with open(saida, "w", encoding="utf-8") as f:
        f.write("// Gerado por ferramentas/gerar_acesso.py. Não edite à mão.\n")
        f.write("window.ACESSO = " + json.dumps(pacote, separators=(",", ":")) + ";\n")
    # Muda a versão dos scripts no index.html para o navegador baixar os dados novos.
    idx = os.path.join(os.path.dirname(os.path.abspath(saida)), "index.html")
    if os.path.exists(idx):
        import re
        h = open(idx, encoding="utf-8").read()
        open(idx, "w", encoding="utf-8").write(re.sub(r"\?v=\d{12}", "?v=" + datetime.now().strftime("%Y%m%d%H%M"), h))


def marcar_apresentacao(usuarios):
    """Marca (ap=1) os usuários que veem a aba Apresentação (ferramentas/apresentacao_usuarios.json). Devolve uma cópia."""
    try:
        logins = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "apresentacao_usuarios.json"), encoding="utf-8"))["usuarios"]
    except (OSError, ValueError, KeyError):
        logins = []
    ids = {id_usuario(l) for l in logins}
    # dv=1: vê o quadro de divergências ocorrências × tratativas (ferramentas/divergencias_usuarios.json, 23/11/2026)
    try:
        dvl = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "divergencias_usuarios.json"), encoding="utf-8"))["usuarios"]
    except (OSError, ValueError, KeyError):
        dvl = []
    dvs = {id_usuario(l) for l in dvl}
    # fp=1: vê as 3 frotas que mais ficaram em cada local de parada no Resumo (ferramentas/frotas_paradas_usuarios.json, 27/11/2026)
    try:
        fpl = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "frotas_paradas_usuarios.json"), encoding="utf-8"))["usuarios"]
    except (OSError, ValueError, KeyError):
        fpl = []
    fps = {id_usuario(l) for l in fpl}
    # in=1: vê a aba Indicadores (ferramentas/indicadores_usuarios.json, 02/12/2026)
    try:
        inl = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "indicadores_usuarios.json"), encoding="utf-8"))["usuarios"]
    except (OSError, ValueError, KeyError):
        inl = []
    ins = {id_usuario(l) for l in inl}
    out = {}
    for uid, u in usuarios.items():
        u = {k: v for k, v in u.items() if k not in ("ap", "dv", "fp", "in")}
        if uid in ids:
            u["ap"] = 1
        if uid in dvs:
            u["dv"] = 1
        if uid in fps:
            u["fp"] = 1
        if uid in ins:
            u["in"] = 1
        out[uid] = u
    return out


import datetime as _dt_colab, gzip, collections
def colab_privado(D, base_dir):
    """Indicadores por colaborador (03/12/2026). Os km vêm do Boletim do Motorista (base/boletim_motorista_2026.json.gz) e as ocorrências
    do Comportamental (sem fadiga e bocejo). Cada ocorrência vai para o motorista que estava no veículo na hora (frota + data + hora,
    maior sobreposição); sem motorista no boletim fica de fora (desconhecido). Tem NOMES: vai só no pacote "privado", que só
    quem tem o flag "in" (indicadores_usuarios.json) consegue abrir. Saída: {"colab": [{n, f (frota principal), p (processo), m: {mês: [km, ocorr]}}]}."""
    cam=os.path.join(base_dir,"boletim_motorista_2026.json.gz")
    if not os.path.exists(cam) or "comportamento" not in D: return None
    B=json.load(gzip.open(cam,"rt",encoding="utf-8")); c=B["colunas"]
    iN,iV,iI,iF,iD=c.index("MOTORISTA"),c.index("VEICULOS"),c.index("DATA/HORA INICIO"),c.index("DATA/HORA FIM"),c.index("DISTÂNCIA PERCORRIDA")
    # Ociosidade por colaborador (04/12/2026): só frota leve (as de D["motorOcioso"]["veiculos"]) e só veículos que já
    # informaram algum "PARADO LIGADO" no ano (os que nunca informam dariam 0% falso).
    iG,iPL=c.index("TEMPO IGNIÇÃO LIGADA"),c.index("PARADO LIGADO")
    def _h(v):
        try: a_=[int(x) for x in str(v).split(":")]; return a_[0]+a_[1]/60+a_[2]/3600
        except (ValueError,IndexError): return 0.0
    leve={str(v.get("id")) for v in D.get("motorOcioso",{}).get("veiculos",[])}
    com_pl=set()
    for l in B["linhas"]:
        if _h(l[iPL])>0:
            for x in l[iV].split(","):
                if x.strip(): com_pl.add(norm(x.split("-")[0]).upper())
    ocio=collections.defaultdict(lambda: collections.defaultdict(lambda: [0.0,0.0])); igf=collections.defaultdict(collections.Counter)
    P=lambda s: _dt_colab.datetime.strptime(s.strip(),"%d/%m/%y %H:%M:%S")
    ultv={}
    # Mesmo colaborador com cadastros diferentes (08/12/2026): base/colaboradores_aliases.json {nome errado: nome certo}, só na base privada.
    _al=os.path.join(base_dir,"colaboradores_aliases.json")
    _NA=lambda s: " ".join(unicodedata.normalize("NFKD",str(s)).encode("ascii","ignore").decode().upper().split())
    alias={_NA(k):v for k,v in (json.load(open(_al,encoding="utf-8")).get("nomes",{}) if os.path.exists(_al) else {}).items()}
    viag=collections.defaultdict(list); km=collections.defaultdict(lambda: collections.defaultdict(float)); kmf=collections.defaultdict(collections.Counter)
    for l in B["linhas"]:
        n=l[iN].strip(); n=alias.get(_NA(n),n)
        if not n or "DESCONHECID" in n.upper(): continue
        try: a,b=P(l[iI]),P(l[iF])
        except ValueError: continue
        try: d=float(l[iD].replace("Km","").strip() or 0)
        except ValueError: d=0.0
        fr=[norm(x.split("-")[0]).upper() for x in l[iV].split(",") if x.strip()]
        km[n][a.strftime("%Y-%m")]+=d
        if n not in ultv or a>ultv[n]: ultv[n]=a
        fl=[f for f in fr if f in leve and f in com_pl]
        if fl and fr:
            q=len(fl)/len(fr); z=ocio[n][a.strftime("%Y-%m")]; z[0]+=_h(l[iG])*q; z[1]+=_h(l[iPL])*q
            for f in fl: igf[n][f]+=_h(l[iG])/len(fl)
        for f in fr:
            viag[f].append((a,b,n)); kmf[n][f]+=d/len(fr)
    for f in viag: viag[f].sort()
    C=D["comportamento"]; T=C["tipos"]; ini=_dt_colab.datetime.fromisoformat(C["inicio"])
    oc=collections.defaultdict(lambda: collections.defaultdict(int)); sem=0; com=0
    # Ocorrências por tipo (08/12/2026), para o pódio por pontos: [celular, sem cinto, faixa contínua, excesso, distração, câmera]
    TPOS={"celular":0,"cinto":1,"faixa":2,"vel1":3,"vel2":3,"vel3":3,"excesso":3,"distracao":4,"camera":5}
    tp=collections.defaultdict(lambda: collections.defaultdict(lambda: [0]*6))
    for e in C["ev"]:
        t=T[e[1]]; g=t.get("grupo") or t["id"]
        if g=="fadiga": continue
        h=e[5] if len(e)>5 else 12
        w0=ini+_dt_colab.timedelta(days=e[0],hours=h); w1=w0+_dt_colab.timedelta(hours=1)
        best=None; bo=0
        for a,b,n in viag.get(e[2],[]):
            if a>=w1: break
            o=(min(b,w1)-max(a,w0)).total_seconds()
            if o>bo: bo,best=o,n
        if best:
            oc[best][w0.strftime("%Y-%m")]+=e[3]; com+=e[3]
            if t["id"] in TPOS: tp[best][w0.strftime("%Y-%m")][TPOS[t["id"]]]+=e[3]
        else: sem+=e[3]
    reg={}
    for x in [D.get("conectividade",{}).get("frotas",{}), D.get("permanencia",{}).get("veiculos",{})]: reg.update(x)
    for v in D.get("motorOcioso",{}).get("veiculos",[]): reg[v["id"]]=v
    reg.update(C["frotas"])
    # Processo informado do colaborador (ferramentas/colaboradores_processo.json, 04/12/2026): quando a frota dele mudou de
    # processo mas ele continua no processo antigo. "rf" = a frota daquele processo em que ele mais rodou, usada nos filtros
    # de hierarquia do painel (gestor, coordenador, gerente).
    _cp=os.path.join(os.path.dirname(os.path.abspath(__file__)),"colaboradores_processo.json")
    cproc={norm(k).upper():v for k,v in (json.load(open(_cp,encoding="utf-8")) if os.path.exists(_cp) else {}).items() if not k.startswith("_")}
    # Motoristas inativos (08/12/2026): base/motoristas_inativos.json (só na base privada, lista do vFleets). Recebem "x":1 e
    # ficam fora do pódio de colaboradores; os km e as ocorrências deles continuam nas frotas e nos processos.
    _mi=os.path.join(base_dir,"motoristas_inativos.json")
    _N=lambda s: " ".join(unicodedata.normalize("NFKD",str(s)).encode("ascii","ignore").decode().upper().split())
    inat=set(json.load(open(_mi,encoding="utf-8")).get("nomes",[])) if os.path.exists(_mi) else set()
    _me=os.path.join(base_dir,"podio_excecoes.json")
    exc={_N(x) for x in json.load(open(_me,encoding="utf-8")).get("nomes",[])} if os.path.exists(_me) else set()
    out=[]
    for n in km:
        f=kmf[n].most_common(1)[0][0] if kmf[n] else ""
        ms=sorted(set(km[n])|set(oc[n])|set(ocio[n]))
        fo=igf[n].most_common(1)[0][0] if igf[n] else ""
        ex={"fo":fo,"po":(reg.get(fo) or {}).get("processo","SEM PROCESSO")} if fo and fo!=f else {}
        pi=cproc.get(norm(n).upper())
        if pi:
            rf=next((x for x,_ in kmf[n].most_common() if norm((reg.get(x) or {}).get("processo","")).upper()==norm(pi).upper()),"")
            ex={**ex,"pi":1,**({"rf":rf} if rf and rf!=f else {})}
        # 08/12/2026: proteção extra para o pódio só ter ativos: quem não dirigiu nos últimos 30 dias da base também
        # recebe "x":1 (desligado que ainda não está na lista, afastado ou férias longas; volta sozinho quando dirigir).
        # Exceções à regra dos 30 dias (férias, afastamento): base/podio_excecoes.json, só na base privada.
        if _N(n) in inat or (_N(n) not in exc and ultv and n in ultv and (max(ultv.values())-ultv[n]).days>30): ex={**ex,"x":1}
        out.append({**ex,"n":n,"f":f,"p":pi or (reg.get(f) or {}).get("processo","SEM PROCESSO"),"m":{m:[round(km[n].get(m,0),1),oc[n].get(m,0)]+([round(ocio[n][m][0],2),round(ocio[n][m][1],2)] if m in ocio[n] else []) for m in ms},
                    **({"t":{m:v for m,v in tp[n].items()}} if tp[n] else {})})
    return {"colab":out,"atrib":[com,sem]}


def mapa_talhoes(fonte, saida, chave_b64):
    """Talhões e fazendas (Solinftec) para os mapas, 07/12/2026. A base PRIVADA tem talhoes.json.gz (ferramentas/talhoes.py);
    aqui ele é cifrado com a chave "mapa" em talhoes.js, ao lado do acesso.js, e a chave vai dentro do pacote de cada grupo
    (D["mapaChave"]): sem login não se abre. Só regrava o talhoes.js quando o arquivo ou a chave mudam (o mesmo conteúdo não
    gera commit novo). Devolve a chave (base64) ou None se não há talhões."""
    org = os.path.join(os.path.dirname(os.path.abspath(fonte)), "talhoes.json.gz")
    if not os.path.exists(org):
        return None
    chave_b64 = chave_b64 or b64(AESGCM.generate_key(256))
    bruto = open(org, "rb").read()
    h = hashlib.sha256(bruto + chave_b64.encode()).hexdigest()[:16]
    destino = os.path.join(os.path.dirname(os.path.abspath(saida)), "talhoes.js")
    if not (os.path.exists(destino) and open(destino, encoding="utf-8").read(40).startswith("/*h:" + h + "*/")):
        with open(destino, "w", encoding="utf-8") as f:
            f.write("/*h:" + h + "*/window.TALHOES=" + json.dumps(cifrar(base64.b64decode(chave_b64), bruto, "talhoes")) + ";\n")
    return chave_b64


def com_mapa(dados, chave_b64):
    if chave_b64:
        dados["mapaChave"] = chave_b64
    return dados


def nomes_pacote(D):
    """Tira de D os nomes abreviados do motor ligado parado (D["paradoLigado"]["mot"]) e devolve-os para o pacote
    "nomes" (07/12/2026): ficam fora do pacote do grupo e só abrem para quem tem o flag fp."""
    Q = D.get("paradoLigado") or {}
    mot = Q.pop("mot", None)
    return {"pl": mot} if mot else None


def so_dados(chaves_json, fonte, saida):
    """Modo --dados: regera só os dados dos grupos com as chaves guardadas (usuários e senhas iguais)."""
    C = json.load(open(chaves_json, encoding="utf-8"))
    D = preparar(fonte)
    nm = nomes_pacote(D)
    km = mapa_talhoes(fonte, saida, C.get("mapa"))
    if km and km != C.get("mapa"):  # primeira vez com talhões: guarda a chave do mapa junto das chaves dos grupos
        C["mapa"] = km
        json.dump(C, open(chaves_json, "w", encoding="utf-8"))
    pacote = {
        "v": 1, "iter": ITERACOES, "gerado": datetime.now().strftime("%d/%m/%Y %H:%M"),
        "usuarios": marcar_apresentacao(C["usuarios"]),
        "grupos": {gid: cifrar(base64.b64decode(g["chave"]),
                               json.dumps(com_mapa(recorte(D, None if g["procs"] is None else frozenset(g["procs"])), km), ensure_ascii=False).encode(), "dados:" + gid)
                   for gid, g in C["chaves"].items()},
    }
    if C.get("nomes") and nm:  # nomes abreviados do motor ligado parado, só de quem tem o flag fp (u["nk"])
        pacote["nomes"] = cifrar(base64.b64decode(C["nomes"]), json.dumps(nm, ensure_ascii=False).encode(), "nomes")
    if C.get("privado"):  # pacote só de quem tem o flag "in" (nomes de colaboradores)
        pv = colab_privado(D, os.path.dirname(os.path.abspath(fonte)))
        if pv:
            pacote["privado"] = cifrar(base64.b64decode(C["privado"]), json.dumps(pv, ensure_ascii=False).encode(), "privado")
    escrever(saida, pacote)
    print("só dados: %d usuário(s), %d grupo(s) -> %s" % (len(C["usuarios"]), len(C["chaves"]), saida))


def main(cad, fonte, saida):
    D = preparar(fonte)
    # Atualização feita fora do botão (na conversa ou na automática das 12h/13h): registra no topo do painel.
    D["atualizacao"] = {"quando": datetime.now().strftime("%d/%m/%Y %H:%M"),
                        "quem": os.environ.get("PAINEL_QUEM", "atualização pelo Claude"), "feito": []}
    conhecidos = {chave_proc(v["processo"]): v["processo"] for v in D.get("comportamento", {}).get("frotas", {}).values()}
    conhecidos.update({chave_proc(v["processo"]): v["processo"] for v in D.get("motorOcioso", {}).get("veiculos", [])})
    conhecidos.update({chave_proc(v["processo"]): v["processo"] for v in D.get("permanencia", {}).get("veiculos", {}).values()})
    conhecidos.update({chave_proc(v["processo"]): v["processo"] for v in D.get("conectividade", {}).get("frotas", {}).values()})
    conhecidos.update({chave_proc(p): p for p in D.get("cameras", {}).get("proc", {})})
    grupos, usuarios, avisos = {}, {}, []

    token = token_atualizar(fonte)
    autorizados = 0
    # Chaves anteriores (07/12/2026): refazer as senhas mantém as chaves dos grupos, do privado, do mapa e dos nomes,
    # então quem já está logado continua logado (a sessão guarda a chave do grupo).
    try:
        ANT = json.load(open(os.path.join(os.path.dirname(os.path.abspath(fonte)), "chaves_grupos.json"), encoding="utf-8"))
    except (OSError, ValueError):
        ANT = {}
    # Nomes de colaboradores abreviados (motor ligado parado) só para quem tem o flag fp (frotas_paradas_usuarios.json):
    # uma chave, embrulhada com a senha de cada um desses usuários (u["nk"]), igual ao pacote privado.
    try:
        npl = {id_usuario(l) for l in json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "frotas_paradas_usuarios.json"), encoding="utf-8"))["usuarios"]}
    except (OSError, ValueError, KeyError):
        npl = set()
    chave_nm = base64.b64decode(ANT["nomes"]) if ANT.get("nomes") else AESGCM.generate_key(256)
    # Chave do pacote privado (nomes de colaboradores, aba Indicadores): uma só, embrulhada com a senha de cada usuário com flag "in".
    try:
        inl = {id_usuario(l) for l in json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "indicadores_usuarios.json"), encoding="utf-8"))["usuarios"]}
    except (OSError, ValueError, KeyError):
        inl = set()
    chave_pv = base64.b64decode(ANT["privado"]) if ANT.get("privado") else AESGCM.generate_key(256)
    for n, u, p, s, atu in ler_cadastros(cad):
        if not u:
            continue
        if not s:
            avisos.append("linha %d (%s): sem senha, ignorado" % (n, u)); continue
        if len(s) < SENHA_MIN:
            avisos.append("linha %d (%s): senha com menos de %d caracteres, ignorado" % (n, u, SENHA_MIN)); continue
        if not p:
            avisos.append("linha %d (%s): sem processo, ignorado" % (n, u)); continue
        if chave_proc(p) == "todos":
            procs = None
        else:
            procs = frozenset(chave_proc(x) for x in p.split(";") if norm(x))
            fora = [x for x in procs if x not in conhecidos]
            if fora:
                avisos.append("linha %d (%s): processo não encontrado nos dados: %s" % (n, u, ", ".join(fora)))
            procs = frozenset(x for x in procs if x in conhecidos)
            if not procs:
                continue
        gid = "todos" if procs is None else hashlib.sha256("|".join(sorted(procs)).encode()).hexdigest()[:16]
        if gid not in grupos:
            velha = (ANT.get("chaves") or {}).get(gid)
            grupos[gid] = {"chave": base64.b64decode(velha["chave"]) if velha else AESGCM.generate_key(256), "procs": procs}
        uid = id_usuario(u)
        if uid in usuarios:
            avisos.append("linha %d (%s): usuário repetido, mantido o primeiro" % (n, u)); continue
        # Mesma senha de antes (08/12/2026): reaproveita o sal e o token do botão Atualizar já guardados, para refazer o
        # acesso sem o token_atualizar.txt (ele não fica no repositório).
        sal, velho = os.urandom(16), (ANT.get("usuarios") or {}).get(uid)
        if velho and velho.get("sal"):
            k0 = hashlib.pbkdf2_hmac("sha256", s.encode(), base64.b64decode(velho["sal"]), ITERACOES, 32)
            try:
                AESGCM(k0).decrypt(base64.b64decode(velho["iv"]), base64.b64decode(velho["ct"]), ("chave:" + uid).encode())
                sal = base64.b64decode(velho["sal"])
            except Exception:
                velho = None
        else:
            velho = None
        kek = hashlib.pbkdf2_hmac("sha256", s.encode(), sal, ITERACOES, 32)
        usuarios[uid] = {"g": gid, "sal": b64(sal), **cifrar(kek, grupos[gid]["chave"], "chave:" + uid)}
        if uid in inl:
            usuarios[uid]["pk"] = cifrar(kek, chave_pv, "pk:" + uid)
        if uid in npl:
            usuarios[uid]["nk"] = cifrar(kek, chave_nm, "nk:" + uid)
        if atu and token:
            usuarios[uid]["t"] = cifrar(kek, token.encode(), "token:" + uid)
            autorizados += 1
        elif atu and velho and velho.get("t"):  # sem token_atualizar.txt: mantém o token que já estava trancado com essa senha
            usuarios[uid]["t"] = velho["t"]
            autorizados += 1
        elif atu:
            avisos.append("linha %d (%s): ATUALIZA=SIM, mas não há token do GitHub (token_atualizar.txt); botão não aparece" % (n, u))

    try:  # a chave do mapa continua a mesma quando as senhas são refeitas
        km_ant = json.load(open(os.path.join(os.path.dirname(os.path.abspath(fonte)), "chaves_grupos.json"), encoding="utf-8")).get("mapa")
    except (OSError, ValueError):
        km_ant = None
    km = mapa_talhoes(fonte, saida, km_ant)
    nm = nomes_pacote(D)
    pacote = {
        "v": 1, "iter": ITERACOES, "gerado": datetime.now().strftime("%d/%m/%Y %H:%M"),
        "usuarios": marcar_apresentacao(usuarios),
        "grupos": {gid: cifrar(g["chave"], json.dumps(com_mapa(recorte(D, g["procs"]), km), ensure_ascii=False).encode(), "dados:" + gid)
                   for gid, g in grupos.items()},
    }
    # Chaves dos grupos para o modo --dados (atualização pelo botão, sem as senhas).
    # Ficam ao lado do dados-fonte.json e no repositório PRIVADO painel-frotas-dados; nunca no público.
    chaves = {gid: {"chave": b64(g["chave"]), "procs": None if g["procs"] is None else sorted(g["procs"])} for gid, g in grupos.items()}
    pv = colab_privado(D, os.path.dirname(os.path.abspath(fonte)))
    if pv and inl:
        pacote["privado"] = cifrar(chave_pv, json.dumps(pv, ensure_ascii=False).encode(), "privado")
    if nm and npl:
        pacote["nomes"] = cifrar(chave_nm, json.dumps(nm, ensure_ascii=False).encode(), "nomes")
    json.dump({"usuarios": usuarios, "chaves": chaves, "privado": b64(chave_pv) if inl else None, "mapa": km,
               "nomes": b64(chave_nm) if npl else None}, open(os.path.join(os.path.dirname(os.path.abspath(fonte)), "chaves_grupos.json"), "w", encoding="utf-8"))
    escrever(saida, pacote)
    print("%d usuário(s), %d grupo(s), %d com botão Atualizar -> %s" % (len(usuarios), len(grupos), autorizados, saida))
    for a in avisos:
        print("AVISO:", a)


if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == "--dados":
        so_dados(*sys.argv[2:])
    elif len(sys.argv) == 4:
        main(*sys.argv[1:])
    else:
        sys.exit(__doc__)
