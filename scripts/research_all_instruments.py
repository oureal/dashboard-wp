#!/usr/bin/env python3
"""Free-source ranking refresh. Missing data is explicitly reported, never fabricated."""
import datetime as dt
import json
import math
import re
import time
from pathlib import Path
import yfinance as yf

ROOT = Path(__file__).resolve().parents[1]
HTML = ROOT / "index.html"
CHECKPOINT = ROOT / "data/generated/research-checkpoint.json"
SYMBOLS = {"Ecolab":"ECL","L’Oréal":"OR.PA","Linde":"LIN","O’Reilly Automotive":"ORLY","Danaher":"DHR","iShares Edge MSCI World Value Factor UCITS ETF":"IS3S.DE","Roche":"ROG.SW","Sanofi":"SAN.PA","Intuitive Surgical":"ISRG","iShares Core MSCI World UCITS ETF":"EUNL.DE","Ametek":"AME","Constellation Software":"CSU.TO","Eli Lilly":"LLY","Henkel Vz.":"HEN3.DE","iShares STOXX Europe 600 UCITS ETF":"EXIE.DE","MTU Aero Engines":"MTX.DE","TotalEnergies":"TTE.PA","Xetra-Gold":"4GLD.DE","ASML":"ASML.AS","Microsoft":"MSFT","TSMC ADR":"TSM","Allianz":"ALV.DE","Alphabet (Klasse C)":"GOOG","Amazon":"AMZN","BlackRock":"BLK","Caterpillar":"CAT","Hannover Rück":"HNR1.DE","Quanta Services":"PWR","Schneider Electric":"SU.PA","Siemens":"SIE.DE","Siemens Healthineers":"SHL.DE","Texas Instruments":"TXN","Thales":"HO.PA","3M":"MMM","Drägerwerk Vz.":"DRW3.DE","EQT AB":"EQT.ST","HSBC":"HSBA.L","Imperial Brands":"IMB.L","INDUS Holding":"INH.DE","Siemens Energy":"ENR.DE","Apple":"AAPL","NVIDIA":"NVDA","AMD":"AMD","BAE Systems":"BA.L","Broadcom":"AVGO","3i Group":"III.L","Friedrich Vorwerk":"VH2.DE","Marvell Technology":"MRVL","Micron Technology":"MU","Rheinmetall":"RHM.DE","Berkshire Hathaway B":"BRK-B","thyssenkrupp":"TKA.DE","WisdomTree Physical Bitcoin":"WBIT.DE","iShares Dow Jones Global Titans 50 UCITS ETF":"EXI2.DE","Markel Group":"MKL","VanEck World Equal Weight Screened UCITS ETF":"TSWE.AS"}
FIELDS = {"totalRevenue":"Umsatz","revenueGrowth":"Umsatzwachstum","profitMargins":"Nettomarge","freeCashflow":"Free Cashflow","totalDebt":"Schulden","totalCash":"Liquidität","trailingPE":"KGV","forwardPE":"Forward-KGV","returnOnEquity":"Eigenkapitalrendite","priceToBook":"KBV","earningsGrowth":"Gewinnwachstum","totalAssets":"Fondsvermögen","annualReportExpenseRatio":"Kostenquote"}
def number(v):
    return v if isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v) else None
def save(p, data):
    p.parent.mkdir(parents=True,exist_ok=True)
    t=p.with_suffix(".tmp")
    t.write_text(json.dumps(data,ensure_ascii=False,allow_nan=False),encoding="utf-8")
    t.replace(p)
def main():
    html=HTML.read_text(encoding="utf-8")
    anchor=html.index("<!-- investment-ranking-v2:start -->")
    m=re.search(r"const entries=(\[.*?\]);",html[anchor:],re.S)
    entries=json.loads(m.group(1))
    today=dt.datetime.now(dt.timezone.utc).date().isoformat()
    state={"date":today,"completed":{}}
    if CHECKPOINT.exists():
        old=json.loads(CHECKPOINT.read_text())
        if old.get("date")==today and old.get("provider")=="yfinance-v1": state=old
    state["provider"]="yfinance-v1"
    if not any(e["name"]=="Markel Group" for e in entries):
        entries.append(dict(name="Markel Group",country="US",sector="Versicherungen / Beteiligungen",source="1",status="Watchlist",fit=3,quality=3,rankingScore=0,priority="Prüfen",rank=len(entries)+1,valuationType="EPS",baseGrowth=5,thesis="Spezialversicherung und Beteiligungen",risk="Schadeninflation und Kapitalmarktrisiko",instrumentId=None,assetKey=None))
    for e in entries:
        name=e["name"]; symbol=SYMBOLS.get(name)
        info=state["completed"].get(name)
        if info is None and symbol:
            for attempt in range(3):
                try:
                    raw=yf.Ticker(symbol).get_info()
                    if not raw.get("symbol") or raw["symbol"].upper()!=symbol.upper(): raise ValueError("Symbol nicht bestätigt")
                    keys=set(FIELDS)|{"currentPrice","regularMarketPrice","currency","financialCurrency","numberOfAnalystOpinions","targetMeanPrice","recommendationKey","quoteType","trailingEps","regularMarketTime"}
                    info={k:v for k,v in raw.items() if k in keys and (isinstance(v,str) or number(v) is not None)}
                    if not (number(info.get("currentPrice")) or number(info.get("regularMarketPrice"))): raise ValueError("Kein Kurs")
                    state["completed"][name]=info; save(CHECKPOINT,state); break
                except Exception as exc:
                    print(name,attempt+1,type(exc).__name__,flush=True)
                    time.sleep(2**attempt)
        info=info or {}
        price=number(info.get("currentPrice")) or number(info.get("regularMarketPrice"))
        target=number(info.get("targetMeanPrice")); count=number(info.get("numberOfAnalystOpinions"))
        url="https://finance.yahoo.com/quote/"+symbol+"/" if symbol else ""
        if price and info.get("currency"):
            stamp=number(info.get("regularMarketTime"))
            e["quote"]={"price":price,"currency":info["currency"],"date":dt.datetime.fromtimestamp(stamp,dt.timezone.utc).isoformat() if stamp else "Kurszeit unbekannt","source":url}
        e.update(analystCount=count,analystTarget=target,analystRating=info.get("recommendationKey") or "Nicht verfügbar",analystCurrency=info.get("currency"),analystUpside=round((target/price-1)*100,2) if target and price else None,analystSource=url,analystAsOf=today if count and target else None,analystEvidence="Yahoo Finance; Abrufdatum, kein garantierter Konsensstichtag")
        a=e.setdefault("deepAnalysis",{})
        metrics={k:number(info.get(k)) for k in FIELDS if number(info.get(k)) is not None}
        a["automaticMetrics"]=metrics
        a["automaticSource"]=url
        a["automaticAsOf"]=today
        a["automaticStatus"]="Daten erhoben" if metrics else "Keine Fundamentaldaten verfügbar"
        a["fundamentalConclusion"]="; ".join(FIELDS[k]+": "+str(v) for k,v in metrics.items()) or "Keine aktuellen Kennzahlen verfügbar."
        a["analystContext"]="Öffentlicher aggregierter Konsens; individuelle Analystenberichte nicht erhoben."
        eps=number(info.get("trailingEps")); pe=number(info.get("trailingPE"))
        if eps and eps>0 and pe and pe>0:
            years=(dt.date(2033,12,31)-dt.date.fromisoformat(today)).days/365.25
            for key,growth,multiple in [("bear",0,min(pe,15)),("base",.05,min(pe,25)),("bull",.10,min(pe,35))]:
                a[key]=f"Modellannahme: {growth:.0%} Gewinnwachstum p.a., KGV {multiple:.1f}, Endkurs {eps*(1+growth)**years*multiple:.2f} {info.get('currency','')}; keine Prognose."
            a["valuationModel"]="Historisches EPS, illustrative Wachstums- und KGV-Szenarien bis 2033-12-31"
        print(name,a["automaticStatus"],flush=True)
    for e in entries:
        e["rankingScore"]=float(e.get("fit") or 0)+float(e.get("quality") or 0)+max(-3,min(3,(e.get("analystUpside") or 0)/10))
    entries.sort(key=lambda e:e["rankingScore"],reverse=True)
    for i,e in enumerate(entries,1): e["rank"]=i
    replacement="const entries="+json.dumps(entries,ensure_ascii=False,allow_nan=False,separators=(",",":"))+";"
    tmp=HTML.with_suffix(".tmp")
    tmp.write_text(html[:anchor+m.start()]+replacement+html[anchor+m.end():],encoding="utf-8")
    tmp.replace(HTML)
    save(ROOT/"data/generated/free-research-status.json",{"date":today,"total":len(entries),"retrieved":len(state["completed"]),"missing":[e["name"] for e in entries if e["name"] not in state["completed"]]})
if __name__=="__main__": main()
