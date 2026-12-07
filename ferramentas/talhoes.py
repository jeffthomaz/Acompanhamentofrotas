"""Talhões e fazendas (shapefile da Solinftec) para os mapas do painel (07/12/2026).

Uso: python3 talhoes.py <SOLINFTEC.zip ou pasta com .shp/.dbf> <base privada>/talhoes.json.gz

Lê o shapefile sem bibliotecas externas (polígonos, WGS 84), simplifica o contorno (Douglas-Peucker, ~4 m) e grava um
JSON compacto e comprimido na base PRIVADA: o mapa de fazendas é da empresa e não vai aberto para o GitHub Pages.
O gerar_acesso.py cifra esse arquivo em talhoes.js com a chave "mapa" (chaves_grupos.json), que vai dentro do pacote
de cada grupo; o painel só consegue abrir os talhões depois do login.

Formato: {"fonte", "campos": ["zona", "cod", "fazenda", "talhao", "area_ha"],
          "t": [[zona, cod, fazenda, talhao, area, anel1, anel2, ...]]}
cada anel é uma lista de inteiros: lon e lat × 100.000 do 1º ponto e depois as diferenças para o ponto anterior.
"""
import gzip
import io
import json
import os
import struct
import sys
import zipfile

TOL = 0.00004  # graus (~4 m)


def _dbf(b):
    n, hl, rl = struct.unpack("<xxxxIHH", b[:12])
    fs, p = [], 32
    while b[p] != 0x0D:
        fs.append((b[p:p + 11].split(b"\0")[0].decode("utf-8", "replace"), chr(b[p + 11]), b[p + 16]))
        p += 32
    rows, p = [], hl
    for _ in range(n):
        rec, o, r = b[p:p + rl], 1, []
        p += rl
        for _, t, ln in fs:
            v = rec[o:o + ln].decode("utf-8", "replace").strip()
            o += ln
            if t in "NF" and v:
                try:
                    v = float(v)
                except ValueError:
                    pass
            r.append(v)
        rows.append(r)
    return [f[0] for f in fs], rows


def _shp(b):
    p, out = 100, []
    while p + 8 <= len(b):
        _, cl = struct.unpack(">ii", b[p:p + 8])
        p += 8
        c = b[p:p + cl * 2]
        p += cl * 2
        if struct.unpack("<i", c[:4])[0] == 0:
            out.append([])
            continue
        np_, npt = struct.unpack("<ii", c[36:44])
        parts = list(struct.unpack("<%di" % np_, c[44:44 + 4 * np_])) + [npt]
        q = 44 + 4 * np_
        pts = [struct.unpack("<2d", c[q + 16 * i:q + 16 * i + 16]) for i in range(npt)]
        out.append([pts[parts[i]:parts[i + 1]] for i in range(np_)])
    return out


def _dp(pts, tol):
    if len(pts) < 5:
        return pts
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    st = [(0, len(pts) - 1)]
    while st:
        a, b = st.pop()
        (ax, ay), (bx, by) = pts[a], pts[b]
        dx, dy = bx - ax, by - ay
        L = dx * dx + dy * dy
        mi, md = -1, 0.0
        for i in range(a + 1, b):
            px, py = pts[i]
            t = 0 if L == 0 else max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / L))
            d = (px - ax - t * dx) ** 2 + (py - ay - t * dy) ** 2
            if d > md:
                md, mi = d, i
        if md > tol * tol:
            keep[mi] = True
            st += [(a, mi), (mi, b)]
    return [p for p, k in zip(pts, keep) if k]


def _arquivos(origem):
    if zipfile.is_zipfile(origem):
        z = zipfile.ZipFile(origem)
        nomes = z.namelist()
        pega = lambda ext: z.read(next(n for n in nomes if n.lower().endswith(ext)))
    else:
        nomes = os.listdir(origem)
        pega = lambda ext: open(os.path.join(origem, next(n for n in nomes if n.lower().endswith(ext))), "rb").read()
    return pega(".shp"), pega(".dbf"), (pega(".prj") if any(n.lower().endswith(".prj") for n in nomes) else b"").decode("latin-1")


def main(origem, destino):
    shp, dbf, prj = _arquivos(origem)
    if prj and "WGS" not in prj.upper():
        sys.exit("O shapefile precisa estar em WGS 84 (graus). Projeção encontrada: " + prj[:80])
    campos, rows = _dbf(dbf)
    geo = _shp(shp)
    up = [c.upper() for c in campos]
    pos = lambda *ks: next((i for i, c in enumerate(up) if any(k in c for k in ks)), None)
    iz, ic, inm, it, ia = pos("ZONA"), pos("COD"), pos("NOME"), pos("TALH"), pos("AREA", "ÁREA")
    t, npt = [], 0
    for r, g in zip(rows, geo):
        aneis = []
        for anel in g:
            q = _dp(anel, TOL)
            if len(q) < 4:
                continue
            ints = [(round(x * 1e5), round(y * 1e5)) for x, y in q]
            flat = [ints[0][0], ints[0][1]]
            for (x0, y0), (x1, y1) in zip(ints, ints[1:]):
                flat += [x1 - x0, y1 - y0]
            aneis.append(flat)
            npt += len(q)
        if aneis:
            v = lambda i: r[i] if i is not None else ""
            t.append([str(v(iz)), str(v(ic)), v(inm), str(v(it)), v(ia)] + aneis)
    out = {"fonte": "Shapefile Solinftec (" + os.path.basename(origem) + ")", "campos": ["zona", "cod", "fazenda", "talhao", "area_ha"], "t": t}
    b = json.dumps(out, ensure_ascii=False, separators=(",", ":")).encode()
    with gzip.GzipFile(destino, "wb", mtime=0) as f:
        f.write(b)
    print("%d talhões, %d fazendas, %d pontos depois de simplificar; %d KB comprimido -> %s" % (
        len(t), len({x[1] for x in t}), npt, os.path.getsize(destino) // 1024, destino))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
