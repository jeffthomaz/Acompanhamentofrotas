# Soma o Boletim do Veículo (CSV) por frota e mês (km, ignição, parado ligado, em movimento) e guarda as linhas sem CPF/endereços.
# Uso: python3 -I km_veiculos.py <pasta com Boletim_do_Veiculo_*.csv> <km_veiculos.json> <boletim_veiculo.json.gz>
import csv, glob, json, gzip, re, sys, collections
EXC={"LOGRADOURO INICIAL","LOGRADOURO FINAL","UO"}
def hms(s):
    try: h,m,x=[int(v) for v in s.split(":")]; return h+m/60+x/3600
    except: return 0.0
def fl(s):
    s=(s or "").replace("Km","").strip()
    try: return float(s)
    except: return 0.0
sem_cpf=lambda s: re.sub(r"\s*-\s*\d{6,}", "", s or "")
lin=[]; cols=None; R=collections.defaultdict(lambda: collections.defaultdict(lambda: {"km":0.0,"ign":0.0,"pl":0.0,"mov":0.0,"dias":0}))
pl_={}
for f in sorted(glob.glob(sys.argv[1]+"/Boletim_do_Veiculo_*.csv")):
    with open(f,encoding="latin1",newline="") as fh:
        rd=csv.DictReader(fh,delimiter=";")
        if cols is None: cols=[c for c in rd.fieldnames if c not in EXC]
        for r in rd:
            fr=(r.get("PREFIXO") or "").strip() or (r.get("PLACA") or "").strip()
            if not fr: continue
            r["MOTORISTAS"]=sem_cpf(r.get("MOTORISTAS"))
            lin.append([r.get(c,"") for c in cols])
            d=r["DIA"]; m=d[6:10]+"-"+d[3:5]; x=R[fr][m]
            x["km"]+=fl(r["DISTÂNCIA PERCORRIDA"]); x["ign"]+=hms(r["TEMPO IGNIÇÃO LIGADA"]); x["pl"]+=hms(r["PARADO LIGADO"]); x["mov"]+=hms(r["TEMPO EM MOVIMENTO"]); x["dias"]+=1
            pl_[fr]=r.get("PLACA","").strip()
res={"_obs":"Km por veículo (Boletim do Veículo, jan a nov/2026), por mês: km, horas de ignição, parado ligado, em movimento e dias. Gerado em 03/12/2026.",
     "veiculos":{fr:{"placa":pl_.get(fr,""),"km":round(sum(z["km"] for z in ms.values()),1),"meses":{m:{k:round(v,1) for k,v in z.items()} for m,z in sorted(ms.items())}} for fr,ms in sorted(R.items())}}
json.dump(res,open(sys.argv[2],"w",encoding="utf-8"),ensure_ascii=False,indent=1)
with gzip.open(sys.argv[3],"wt",encoding="utf-8") as g:
    json.dump({"_obs":"Linhas diárias do Boletim do Veículo (jan a nov/2026), sem CPF dos motoristas e sem endereços.","colunas":cols,"linhas":lin},g,ensure_ascii=False)
print(len(lin), len(R), round(sum(v["km"] for v in res["veiculos"].values())))
