# Guarda as linhas do Boletim do Motorista (CSV) sem CPF, documento e endereços, para cruzar ocorrências por frota/data/hora.
# Uso: python3 -I boletim_viagens.py <pasta com Boletim_do_Motorista_*.csv> <saida.json.gz>
import csv, glob, json, gzip, sys
EXC={"CPF","DOCUMENTO IDENTIFICADOR","LOGRADOURO INICIAL","LOGRADOURO FINAL","FUSO HORARIO","DIA"}
out=[]; cols=None
for f in sorted(glob.glob(sys.argv[1]+"/Boletim_do_Motorista_*.csv")):
    if "(1)" in f: continue
    with open(f,encoding="latin1",newline="") as fh:
        rd=csv.DictReader(fh,delimiter=";")
        if cols is None: cols=[c for c in rd.fieldnames if c not in EXC]
        for r in rd:
            if not (r.get("MOTORISTA") or "").strip(): continue
            out.append([r.get(c,"") for c in cols])
with gzip.open(sys.argv[2],"wt",encoding="utf-8") as g:
    json.dump({"_obs":"Linhas do Boletim do Motorista (jan a nov/2026), sem CPF, documento e endereços. Cada linha = um período de direção de um colaborador; VEICULOS = frotas usadas. Guardado em 03/12/2026 para cruzar ocorrências por frota, data e hora.","colunas":cols,"linhas":out},g,ensure_ascii=False)
print(len(out), len(cols))
