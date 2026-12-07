"""Motor ligado parado com local: alerta PARADO_LIGADO da base bruta de alertas (Historico_Alertas), desde 02/12/2026.

Monta o bloco D["paradoLigado"] que a aba Motor ocioso mostra no mapa e no quadro de ocorrências (07/12/2026).
Chamado por permanencia_dos_csv.py, que lê os mesmos CSVs e guarda as linhas em permanencia_base.json (chave "parado").

Regras:
- todos os alertas contam, inclusive os marcados como ALARME FALSO ou desconsiderados (pedido em 07/12/2026: no
  motor ligado parado todos são considerados verdadeiros); só as cercas excluídas (casas) ficam de fora;
- cerca com nome de pessoa vira "Colaborador X. Y." (mesma regra da Permanência);
- alertas seguidos do mesmo colaborador, na mesma frota, com até GAP_MIN minutos entre o fim de um e o
  início do outro, viram uma ocorrência só: começa no primeiro, o tempo é a soma das durações e conta
  quantos alertas foram juntados. "Sem identificação" só junta com "Sem identificação".
- local (07/12/2026): se o ponto cai dentro de um talhão do shape da Solinftec (base/talhoes.json.gz, ferramentas/talhoes.py),
  o local é "Fazenda (código) · talhão N"; fora dos talhões, fica a cerca, o ponto de referência ou a rua/cidade da base;
- o motorista aparece no painel só como primeiro nome + iniciais (ex.: "Jose F. S."), pedido em 07/12/2026;
  o nome completo fica só na base privada (permanencia_base.json), para juntar os alertas.

D["paradoLigado"] = {fonte, inicio, fim, gapMin, locais: [nome], veiculos: {frota: {placa, grupo, processo, responsavel}},
                     mot: [nome abreviado], ev: [[frota, "AAAA-MM-DD", "HH:MM", segundos, lat, lon, i_local, n_alertas,
                     segundos_do_inicio_ao_fim, i_mot]]}
"""
import datetime as dt
import gzip
import json
import os
import re
import unicodedata

from permanencia_do_powerbi import classifica, excluida, limpo

GAP_MIN = 10
TIPO = "PARADO_LIGADO"


def _num(s):
    try:
        return float(str(s).replace(",", "."))
    except (TypeError, ValueError):
        return None


def _seg(s):
    p = [int(x) for x in re.findall(r"\d+", s or "")]
    return p[0] * 3600 + p[1] * 60 + p[2] if len(p) >= 3 else 0


def _mot(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().upper()
    s = " ".join(s.split())
    return "" if not s or s.startswith("SEM IDENT") or s in ("-", "DESCONHECIDO") else s


PARTICULAS = {"DA", "DE", "DO", "DAS", "DOS", "E", "D"}


def abreviar(nome):
    """'JOSÉ FELIPE DOS SANTOS' -> 'José F. S.'; vazio -> 'Sem identificação'."""
    p = [x for x in str(nome or "").replace(".", " ").split() if x]
    if not p or _mot(nome) == "":
        return "Sem identificação"
    resto = [x[0].upper() + "." for x in p[1:] if x.upper() not in PARTICULAS]
    return " ".join([p[0][:1].upper() + p[0][1:].lower()] + resto)


def linha(r):
    """Linha do CSV (dict) -> registro guardado na base, ou None se não serve."""
    if (r.get("TIPO") or "").strip().upper() != TIPO:
        return None
    f = (r.get("PREFIXO") or "").strip()
    lat, lon = _num(r.get("LATITUDE")), _num(r.get("LONGITUDE"))
    try:
        dd, mm, aa = (r.get("DATA") or "").strip().split("/")
    except ValueError:
        return None
    if not f or not lat or not lon:
        return None
    cerca, ponto = limpo(r.get("CERCA ELETRÔNICA")), limpo(r.get("PONTO_REFERENCIA"))
    if cerca and excluida(cerca):
        return None
    local = classifica(cerca)[0] if cerca else (classifica(ponto)[0] if ponto else "")
    if not local:
        local = ", ".join(x for x in (limpo(r.get("LOGRADOURO")), limpo(r.get("CIDADE"))) if x) or "Sem referência"
    return {"f": f, "placa": (r.get("PLACA") or "").strip(), "grupo": (r.get("GRUPO") or "").strip(), "mot": _mot(r.get("MOTORISTA")), "mo": abreviar(r.get("MOTORISTA")),
            "d": "%s-%s-%s" % (aa, mm, dd), "h": (r.get("HORA") or "").strip()[:8], "dur": _seg(r.get("DURACAO")),
            "lat": round(lat, 6), "lon": round(lon, 6), "local": local}


def unificar(rows, gap_min=GAP_MIN):
    """Junta alertas seguidos (mesma frota e mesmo colaborador, até gap_min minutos entre um e outro)."""
    def ini(r):
        return dt.datetime.fromisoformat(r["d"] + "T" + (r["h"] + ":00")[:8])
    vistos, unicos = set(), []
    for r in rows:  # o mesmo alerta pode vir em dois arquivos do mesmo dia
        k = (r["f"], r["d"], r["h"])
        if k not in vistos:
            vistos.add(k); unicos.append(r)
    out = []
    for r in sorted(unicos, key=lambda r: (r["f"], ini(r))):
        a = ini(r)
        u = out[-1] if out else None
        if u and u["f"] == r["f"] and u["mot"] == r["mot"] and (a - u["fim"]).total_seconds() <= gap_min * 60:
            u["fim"] = max(u["fim"], a + dt.timedelta(seconds=r["dur"]))
            u["dur"] += r["dur"]; u["n"] += 1
            if r["dur"] > u["maior"]:  # o local é o do trecho mais longo
                u["maior"], u["lat"], u["lon"], u["local"] = r["dur"], r["lat"], r["lon"], r["local"]
            continue
        out.append(dict(r, ini=a, fim=a + dt.timedelta(seconds=r["dur"]), n=1, maior=r["dur"]))
    return out


class Talhoes:
    """Acha o talhão de um ponto (lat, lon) no shape da Solinftec. Índice por grade de 0,02° para não testar todos."""
    def __init__(self, caminho):
        self.ok, self.g = False, {}
        if not caminho or not os.path.exists(caminho):
            return
        J = json.load(gzip.open(caminho, "rt", encoding="utf-8"))
        for r in J["t"]:
            aneis = []
            for f in r[5:]:
                x, y, pts = f[0], f[1], [(f[0], f[1])]
                for j in range(2, len(f), 2):
                    x += f[j]; y += f[j + 1]; pts.append((x, y))
                aneis.append([(a / 1e5, b / 1e5) for a, b in pts])
            xs = [p[0] for a in aneis for p in a]; ys = [p[1] for a in aneis for p in a]
            caixa = (min(xs), min(ys), max(xs), max(ys))
            nome = (str(r[2]).strip().title() + (" (" + str(r[1]) + ")" if r[1] else "") + " · talhão " + str(r[3])).strip()
            for gx in range(int(caixa[0] // .02), int(caixa[2] // .02) + 1):
                for gy in range(int(caixa[1] // .02), int(caixa[3] // .02) + 1):
                    self.g.setdefault((gx, gy), []).append((caixa, aneis, nome))
        self.ok = True

    @staticmethod
    def _dentro(x, y, anel):
        d = False
        for (x1, y1), (x2, y2) in zip(anel, anel[1:] + anel[:1]):
            if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
                d = not d
        return d

    def achar(self, lat, lon):
        if not self.ok:
            return None
        for caixa, aneis, nome in self.g.get((int(lon // .02), int(lat // .02)), []):
            if caixa[0] <= lon <= caixa[2] and caixa[1] <= lat <= caixa[3]:
                if sum(self._dentro(lon, lat, a) for a in aneis) % 2:  # anéis internos (buracos) cancelam
                    return nome
        return None


def montar(rows, D, proc=None, resp=None, talhoes=None):
    proc, resp = proc or {}, resp or {}
    T = Talhoes(talhoes)
    U = unificar(rows)
    for u in U:
        t = T.achar(u["lat"], u["lon"])
        if t:
            u["local"] = t
    if not U:
        D.pop("paradoLigado", None)
        return 0
    locais, li, veic, mots, mi = [], {}, {}, [], {}
    ev = []
    for u in sorted(U, key=lambda u: u["ini"]):
        if u["local"] not in li:
            li[u["local"]] = len(locais); locais.append(u["local"])
        v = veic.setdefault(u["f"], {"placa": u["placa"], "grupo": u["grupo"], "processo": proc.get(u["f"]) or "SEM PROCESSO",
                                    "responsavel": resp.get(u["f"], "")})
        if not v["placa"] and u["placa"]:
            v["placa"] = u["placa"]
        mo = u.get("mo") or (abreviar(u["mot"]) if u["mot"] else "Sem identificação")
        if mo not in mi:
            mi[mo] = len(mots); mots.append(mo)
        ev.append([u["f"], u["d"], u["h"][:5], u["dur"], u["lat"], u["lon"], li[u["local"]], u["n"],
                   int((u["fim"] - u["ini"]).total_seconds()), mi[mo]])
    D["paradoLigado"] = {"fonte": "Base bruta de alertas (Historico_Alertas), alerta PARADO_LIGADO", "inicio": ev[0][1], "fim": ev[-1][1],
                         "gapMin": GAP_MIN, "locais": locais, "veiculos": veic, "mot": mots, "ev": ev}
    return len(ev)
