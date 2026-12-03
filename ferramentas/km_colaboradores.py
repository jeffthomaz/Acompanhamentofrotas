# Soma o Boletim do Motorista (CSV) por colaborador e por mês: km, horas de ignição e parado ligado. Não guarda CPF.
# Uso: python3 -I km_colaboradores.py <pasta com Boletim_do_Motorista_*.csv> <saida.json>
import csv, glob, json, re, collections, sys
def hms(s):
    try: h,m,x=[int(v) for v in s.split(":")]; return h+m/60+x/3600
    except: return 0.0
def km(s):
    s=(s or "").replace("Km","").replace("km","").strip().replace(",",".")
    try: return float(s)
    except: return 0.0
R=collections.defaultdict(lambda: {"km":0.0,"ign":0.0,"pl":0.0,"dias":set(),"dep":collections.Counter(),"mes":collections.defaultdict(lambda:{"km":0.0,"ign":0.0,"pl":0.0})})
linhas=0
for f in sorted(glob.glob(sys.argv[1]+"/Boletim_do_Motorista_*.csv")):
    if "(1)" in f: continue
    with open(f,encoding="latin1",newline="") as fh:
        for r in csv.DictReader(fh,delimiter=";"):
            n=(r.get("MOTORISTA") or "").strip()
            if not n or n in ("-",): continue
            linhas+=1
            d=r["DIA"]; mes=d[6:10]+"-"+d[3:5]
            x=R[n]; k=km(r["DISTÂNCIA PERCORRIDA"]); i=hms(r["TEMPO IGNIÇÃO LIGADA"]); p=hms(r["PARADO LIGADO"])
            x["km"]+=k; x["ign"]+=i; x["pl"]+=p; x["dias"].add(d); x["dep"][r["DEPARTAMENTO"].strip()]+=1
            m=x["mes"][mes]; m["km"]+=k; m["ign"]+=i; m["pl"]+=p
out={"_obs":"Km rodados por colaborador (Boletim do Motorista, fev a set/2026), somados por mês. Sem CPF. Gerado em 03/12/2026 a partir da pasta 2026 - ATIVOS\\base.",
     "colaboradores":{n:{"km":round(v["km"],1),"horas_ignicao":round(v["ign"],1),"horas_parado_ligado":round(v["pl"],1),"dias":len(v["dias"]),"departamento":v["dep"].most_common(1)[0][0],
        "meses":{m:{"km":round(z["km"],1),"horas_ignicao":round(z["ign"],1),"horas_parado_ligado":round(z["pl"],1)} for m,z in sorted(v["mes"].items())}} for n,v in sorted(R.items())}}
json.dump(out,open(sys.argv[2],"w",encoding="utf-8"),ensure_ascii=False,indent=1)
print(linhas, len(R))
