#!/usr/bin/env python3
"""Free-source ranking refresh. Missing data is explicitly reported, never fabricated."""
import datetime as dt
from http.client import HTTPException
import json
import math
import re
import time
import urllib.request
import urllib.parse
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
def check_primary_source_link(analysis, today):
    """Update link metadata only. Content verification is supplied by reviewed evidence."""
    filing = analysis.get("filingSource")
    reachable = None
    if isinstance(filing, str):
        try:
            parsed = urllib.parse.urlsplit(filing)
            if parsed.scheme == "https":
                if not parsed.hostname or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in filing):
                    raise ValueError("Invalid source URL")
                request = urllib.request.Request(filing, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(request, timeout=8) as response:
                    reachable = 200 <= response.status < 300
        except (OSError, ValueError, HTTPException):
            reachable = False
    analysis["primarySourceReachable"] = reachable
    analysis["primarySourceCheckAsOf"] = today
    analysis["primarySourceCheckNote"] = "Erreichbarkeit ist keine inhaltliche Prüfung; der Prüfstatus des Inhalts bleibt unverändert."

WISDOMTREE_ID = "wisdomtree-physical-bitcoin"
WISDOMTREE_ISIN = "GB00BJYDH287"
WISDOMTREE_SYMBOL = "WBIT.DE"
WISDOMTREE_QUOTE_MAX_AGE = dt.timedelta(days=4)  # Allow a regular weekend, not an old fallback.


def wisdomtree_current_quote(entry, info, symbol, mapping, now):
    """Only show a timestamped EUR trade from the mapped Xetra listing."""
    listing = mapping.get("officially_verified_mapping") or {}
    if (
        entry.get("isin") != WISDOMTREE_ISIN
        or symbol != WISDOMTREE_SYMBOL
        or listing.get("isin") != WISDOMTREE_ISIN
        or listing.get("yahoo_symbol") != symbol
        or listing.get("trading_currency") != "EUR"
        or str(info.get("symbol", "")).upper() != symbol
        or str(info.get("exchange", "")).upper() != "GER"
        or info.get("currency") != "EUR"
        or info.get("isin") not in (None, WISDOMTREE_ISIN)
    ):
        return None
    provider_name = f"{info.get('longName', '')} {info.get('shortName', '')}".casefold()
    if not all(token in provider_name for token in ("wisdomtree", "physical", "bitcoin")):
        return None
    price = number(info.get("regularMarketPrice"))
    stamp = number(info.get("regularMarketTime"))
    if price is None or price <= 0 or stamp is None:
        return None
    try:
        traded_at = dt.datetime.fromtimestamp(stamp, dt.timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None
    if not dt.timedelta(0) <= now - traded_at <= WISDOMTREE_QUOTE_MAX_AGE:
        return None
    return {
        "price": price, "currency": "EUR", "date": traded_at.isoformat(),
        "source": f"https://finance.yahoo.com/quote/{symbol}/", "venue": "Xetra",
    }



def merge_watchlist_1(entries, additions):
    """Add personal watchlist membership without changing holdings or Champions."""
    codes = [item["wkn"] for item in additions]
    if len(codes) != len(set(codes)) or any(not re.fullmatch(r"[A-Z0-9]{6}", code) for code in codes):
        raise ValueError("Invalid or duplicate Watchlist 1 WKN")

    for item in additions:
        wkn, name, isin = item["wkn"], item["name"], item.get("isin")
        matches = [
            entry for entry in entries
            if (wkn in (entry.get("watchlistWkn"), entry.get("championWkn"))
                or (isin and isin == entry.get("isin"))
                or name == entry.get("name"))
        ]
        if len(matches) > 1:
            raise ValueError(f"Ambiguous Watchlist 1 identity: {wkn}")
        if matches:
            entry = matches[0]
            known_wkns = {entry.get("watchlistWkn"), entry.get("championWkn")} - {None}
            if known_wkns - {wkn} or (isin and entry.get("isin") not in (None, isin)):
                raise ValueError(f"Conflicting Watchlist 1 identity: {wkn}")
        else:
            entry = {
                "name": name, "country": "", "sector": "",
                "source": "1", "status": "Watchlist", "rank": len(entries) + 1,
                "valuationType": "EPS", "baseGrowth": None, "fit": None, "quality": None,
                "rankingScore": None, "priority": "Noch nicht bewertet",
                "deepAnalysis": {"filing": "Noch nicht recherchiert"},
            }
            if isin:
                entry["isin"] = isin
            entries.append(entry)
        entry["watchlist1"] = True
        entry["watchlistWkn"] = wkn

def main():
    html=HTML.read_text(encoding="utf-8")
    anchor=html.index("<!-- investment-ranking-v2:start -->")
    m=re.search(r"const entries=(\[.*?\]);",html[anchor:],re.S)
    entries=json.loads(m.group(1))
    now=dt.datetime.now(dt.timezone.utc)
    today=now.date().isoformat()
    state={"date":today,"completed":{}}
    if CHECKPOINT.exists():
        old=json.loads(CHECKPOINT.read_text())
        if old.get("date")==today and old.get("provider")=="yfinance-v3": state=old
    state["provider"]="yfinance-v3"
    if not any(e["name"]=="Markel Group" for e in entries):
        entries.append(dict(name="Markel Group",country="US",sector="Versicherungen / Beteiligungen",source="1",status="Watchlist",fit=3,quality=3,rankingScore=0,priority="Prüfen",rank=len(entries)+1,valuationType="EPS",baseGrowth=5,thesis="Spezialversicherung und Beteiligungen",risk="Schadeninflation und Kapitalmarktrisiko",instrumentId=None,assetKey=None))
    portfolio=json.loads((ROOT/"data/generated/dry-run-portfolio.json").read_text())
    instruments=json.loads((ROOT/"data/portfolio/instruments.yml").read_text())["instruments"]
    mappings={x["instrument_id"]:x for x in json.loads((ROOT/"data/market-data/yahoo-mappings.yml").read_text())["mappings"]}
    held={p["instrument_id"] for p in portfolio["positions"] if p["quantity"]>0}
    aliases_by_id={"eli-lilly":"Eli Lilly","nvidia":"NVIDIA","alphabet-c":"Alphabet (Klasse C)","tsmc-adr":"TSMC ADR","siemens-energy":"Siemens Energy","amazon":"Amazon","schneider-electric":"Schneider Electric","ishares-stoxx-europe-600-acc":"iShares STOXX Europe 600 UCITS ETF","ishares-core-msci-world":"iShares Core MSCI World UCITS ETF","ishares-msci-world-value-factor":"iShares Edge MSCI World Value Factor UCITS ETF","ishares-global-titans-50":"iShares Dow Jones Global Titans 50 UCITS ETF","boerse-de-aktienfonds":"boerse.de-Aktienfonds V EUR","asml":"ASML","intuitive-surgical":"Intuitive Surgical","thales":"Thales"}
    for inst in instruments:
        iid=inst["id"]
        if iid not in held: continue
        name=aliases_by_id.get(iid,inst["name"])
        e=next((x for x in entries if x["name"]==name or x.get("instrumentId")==iid),None)
        if e is None:
            e=dict(name=name,country="",sector="Nicht zugeordnet",source="Depot",status="Depot",rank=len(entries)+1,thesis="Bestandsposition",risk="Produktspezifische Risiken prüfen",valuationType="NAV",baseGrowth=0)
            entries.append(e)
        e["instrumentId"]=iid
        e["assetType"]=inst["asset_type"]
        e["isin"]=inst.get("isin")
        if name not in SYMBOLS and mappings.get(iid,{}).get("primary_provider","yfinance")=="yfinance":
            SYMBOLS[name]=mappings.get(iid,{}).get("symbol")
    # Only discard the legacy unclassified duplicate, not the Champions share class.
    has_alphabet_c = any(e["name"] == "Alphabet (Klasse C)" for e in entries)
    if has_alphabet_c:
        entries = [
            e for e in entries
            if e["name"] != "Alphabet" or e.get("championWkn") == "A14Y6F"
        ]
    request=json.loads((ROOT/"data/market-data/research-request.json").read_text())
    for item in request["entries"]:
        if item["name"]=="Alphabet" and any(e["name"]=="Alphabet (Klasse C)" for e in entries): continue
        if not any(e["name"]==item["name"] for e in entries):
            entries.append(dict(name=item["name"],country=item.get("country",""),sector=item.get("sector",""),source="Watchlist",status="Watchlist",rank=len(entries)+1,thesis="Nicht neu recherchiert",risk="Nicht neu recherchiert",valuationType="EPS",baseGrowth=0))
    champions=json.loads((ROOT/"data/market-data/watchlist-champions-641.json").read_text())
    champion_symbols=json.loads('{"510440":"AOF.DE","547030":"EVD.DE","552484":"NFLX","567710":"ELG.DE","581005":"DB1.DE","645290":"NEM.DE","703712":"RWE.DE","716460":"SAP.DE","723610":"SIE.DE","778237":"SLHN.SW","813516":"NDAQ","840221":"HNR1.DE","840400":"ALV.DE","843002":"MUV2.DE","850103":"ABT","850598":"CAT","852654":"TXN","853292":"MC.PA","853656":"8031.T","853888":"OR.PA","854545":"ECL","854854":"TJX","855471":"8001.T","855950":"PH","856050":"SHW","856958":"MCD","857209":"TMO","858144":"UNP","858560":"LLY","859357":"GGG","860853":"WMT","861219":"ITW","863186":"AMD","864952":"SYK","865496":"PGR","865884":"KLAC","865985":"AAPL","866197":"DHR","866953":"HD","869761":"AJG","870503":"LISN.SW","870747":"MSFT","873369":"FICO","873567":"CDNS","880205":"CTAS","881531":"AZO","882749":"APH","883703":"SNPS","884113":"BSX","886423":"JBL","886670":"RMS.PA","887891":"FAST","888024":"ISRG","888210":"IDXX","888351":"COST","893579":"WM","898814":"EME","900512":"GAW.L","905650":"BCPC","906866":"AMZN","907784":"FIX","908668":"AME","909190":"YUM","909800":"TSM","910249":"CWST","910553":"MTD","912294":"PWR","915201":"RSG","915246":"MCO","918422":"NVDA","923655":"ODFL","928619":"LONN.SW","936853":"EW","A0MU9Q":"III.L","A14Y6F":"GOOGL","A40V33":"ANET","A1J4U4":"ASML.AS","A2DPZU":"AXON","A0YJQ2":"BRK-B","A40PW4":"BLK","A2JEXP":"BKNG","A2JG9Z":"AVGO","A0JM27":"CSU.TO","A2PZ2D":"HWM","A40L1V":"LRCX","A0JEJF":"LSEG.L","A0F602":"MA","A0MYNP":"MELI","A0DLC4":"MPWR","A0YHMA":"MSI","A0M63R":"MSCI","A0D9PT":"MTX.DE","A1CZ4H":"NEE","A1H5JY":"ORLY","A2AHZ7":"SPGI","A1JX4P":"NOW","A1T7LU":"TMUS","TLX100":"TLX.DE","A2P09K":"TT","A0NC7B":"V"}')
    champion_symbols.update({"885039":"CASY","A0YEFE":"FTNT","869020":"MU","850133":"AI.PA","A0M46B":"IBE.MC","A1JZ0Q":"PANW"})
    current_wkns={x["wkn"] for x in champions["entries"]}
    for e in list(entries):
        if e.get("championWkn") and e["championWkn"] not in current_wkns:
            e.pop("championWkn",None); e.pop("watchlist2",None); e.pop("championMetrics",None)
            if e.get("source")=="2" and e.get("status")=="Watchlist":
                entries.remove(e)
            elif e.get("source")=="2": e["source"]="Depot"
            elif e.get("source")=="1,2": e["source"]="1"
    champion_aliases={"Advanced Micro Devices":"AMD","ASML Holding":"ASML","Nvidia":"NVIDIA","L´Oréal":"L’Oréal","O'Reilly Automotive":"O’Reilly Automotive","TSMC":"TSMC ADR"}
    if len(champions["entries"])!=100 or len({x["wkn"] for x in champions["entries"]})!=100:
        raise ValueError("Champions reference incomplete")
    for item in champions["entries"]:
        name=champion_aliases.get(item["name"],item["name"])
        e=next((x for x in entries if x["name"]==name),None)
        if e is None:
            e=dict(name=name,country="",sector="",source="2",status="Watchlist",valuationType="EPS",baseGrowth=0,thesis="Champions-Referenz",risk="Unternehmensrisiken prüfen")
            entries.append(e)
        e["championWkn"]=item["wkn"]
        e["championSourceAsOf"]=champions["asOf"]
        e["watchlist2"]=True
        e["championMetrics"]=item
        e["championSource"]=champions["source"]
        SYMBOLS[name]=champion_symbols[item["wkn"]]
    if len({e.get("championWkn") for e in entries if e.get("watchlist2")})!=100:
        raise ValueError("Champions integration incomplete")
    watchlist_1 = json.loads((ROOT / "data/market-data/watchlist-1-additions.json").read_text())
    merge_watchlist_1(entries, watchlist_1["entries"])
    for e in entries:
        name=e["name"]; symbol=SYMBOLS.get(name)
        if name=="Roche": symbol="ROG.SW"
        info=state["completed"].get(name)
        if info is None and symbol:
            for attempt in range(3):
                try:
                    raw=yf.Ticker(symbol).get_info()
                    if not raw.get("symbol") or raw["symbol"].upper()!=symbol.upper(): raise ValueError("Symbol nicht bestätigt")
                    keys=set(FIELDS)|{"symbol","exchange","isin","currentPrice","regularMarketPrice","currency","financialCurrency","numberOfAnalystOpinions","targetMeanPrice","recommendationKey","quoteType","trailingEps","regularMarketTime","sector","industry","longName","shortName","beta3Year","yield","threeYearAverageReturn","fiveYearAverageReturn","morningStarRiskRating","morningStarOverallRating","fundFamily","category"}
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
        if e.get("instrumentId") == WISDOMTREE_ID:
            quote = wisdomtree_current_quote(e, info, symbol, mappings.get(WISDOMTREE_ID, {}), now)
            if quote is None:
                e.pop("quote", None)
            else:
                e["quote"] = quote
        elif price and info.get("currency"):
            stamp=number(info.get("regularMarketTime"))
            e["quote"]={"price":price,"currency":info["currency"],"date":dt.datetime.fromtimestamp(stamp,dt.timezone.utc).isoformat() if stamp else "Kurszeit unbekannt","source":url}
        e.update(analystCount=count,analystTarget=target,analystRating=info.get("recommendationKey") or "Nicht verfügbar",analystCurrency=info.get("currency"),analystUpside=round((target/price-1)*100,2) if target and price else None,analystSource=url,analystAsOf=today if count and target else None,analystEvidence="Yahoo Finance; Abrufdatum, kein garantierter Konsensstichtag")
        a=e.setdefault("deepAnalysis",{})
        metrics={k:number(info.get(k)) for k in FIELDS if number(info.get(k)) is not None}
        a["automaticMetrics"]=metrics
        check_primary_source_link(a, today)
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
    portfolio=json.loads((ROOT/"data/generated/dry-run-portfolio.json").read_text())
    total=float(portfolio["total"])
    if total<=0: raise ValueError("Invalid portfolio total")
    def norm(s):
        return re.sub(r"[^a-z0-9]","",s.lower().replace("’","").replace("é","e"))
    aliases={"Berkshire Hathaway B":"Berkshire Hathaway","Alphabet (Klasse C)":"Alphabet","TSMC ADR":"Taiwan Semiconductor Manufacturing","Markel Group":"Markel Group Inc","Henkel Vz.":"Henkel","Drägerwerk Vz.":"Drägerwerk"}
    sector_alias={"Technology":"Information Technology","Financial Services":"Financials","Healthcare":"Health Care","Consumer Cyclical":"Consumer Discretionary","Consumer Defensive":"Consumer Staples","Basic Materials":"Materials","Communication Services":"Communication Services","Industrials":"Industrials","Energy":"Energy","Utilities":"Utilities","Real Estate":"Real Estate"}
    sectors={norm(x["name"]):float(x["value"])/total for x in portfolio["sectors"]}
    for e in entries:
        name=e["name"]; info=state["completed"].get(name,{})
        a=e.setdefault("deepAnalysis",{})
        key=norm(aliases.get(name,name))
        matches=[c for c in portfolio["companies"] if norm(c["name"])==key or (len(key)>=5 and norm(c["name"]).startswith(key))]
        exposure=sum(float(c["total"]) for c in matches)/total
        sector=sector_alias.get(info.get("sector"),info.get("sector"))
        sector_weight=sectors.get(norm(sector or ""))
        if sector_weight is None and sector in sector_alias.values(): sector_weight=0.0
        kind=info.get("quoteType")
        if kind=="EQUITY" and sector_weight is not None:
            fit=5 if sector_weight<.08 else 4 if sector_weight<.15 else 3 if sector_weight<.25 else 2
            fit=max(1,fit-(2 if exposure>=.08 else 1 if exposure>=.03 else 0))
            fit_note=f"Sektoranteil {sector_weight:.1%}; identifizierte direkte und indirekte Unternehmensposition {exposure:.1%}."
        else:
            fit=None
            fit_note="Nicht vollständig berechenbar: Sektorzuordnung oder produktspezifische Look-through-Daten fehlen."
        checks=[]
        for field,threshold in [("profitMargins",.10),("returnOnEquity",.12),("revenueGrowth",.03),("earningsGrowth",.03),("freeCashflow",0)]:
            v=number(info.get(field))
            if v is not None: checks.append(v>threshold)
        quality=round(1+4*sum(checks)/len(checks)) if kind=="EQUITY" and len(checks)>=3 else None
        if kind in ("ETF","MUTUALFUND") or e.get("assetType") in ("etf","fund","etc","etp"):
            iid=e.get("instrumentId")
            weight=sum(float(p["market_value_eur"]) for p in portfolio["positions"] if p["instrument_id"]==iid)/total if iid else None
            fee=number(info.get("annualReportExpenseRatio"))
            assets=number(info.get("totalAssets"))
            rating=number(info.get("morningStarOverallRating"))
            if rating is not None and 1<=rating<=5: quality=round(rating)
            elif fee is not None and assets is not None:
                quality=1+int(fee<=.01)+int(fee<=.005)+int(assets>=100e6)+int(assets>=1e9)
            fit_note="Produktanteil am Depot: "+(f"{weight:.1%}" if weight is not None else "unbekannt")+". Vollständige Überschneidungsanalyse erfordert aktuelle Fondsbestände."
            if iid:
                contributions=[(c["name"],float(c.get("sources",{}).get(iid,0)),float(c["total"])) for c in portfolio["companies"] if float(c.get("sources",{}).get(iid,0))>0]
                covered=sum(x[1] for x in contributions)
                overlapping=sum(x[1] for x in contributions if x[2]-x[1]>0.01)
                position_value=(weight or 0)*total
                if position_value>0 and covered>0:
                    coverage=min(1,covered/position_value)
                    overlap=overlapping/covered
                    a["fundOverlap"]={"coverage":coverage,"overlap":overlap,"asOf":today,"source":"Persistierte Portfolio-Look-through-Daten; kein Nachweis aktueller Fondsbestände"}
                    fit_note+=f" Erfasster Look-through {coverage:.1%}; Überschneidung innerhalb erfasster Bestände {overlap:.1%}."
                    if coverage>=.8:
                        fit=max(1,min(5,round(5-3*overlap-2*min(1,(weight or 0)/.2))))
            a["productMetrics"]={k:info[k] for k in ("annualReportExpenseRatio","totalAssets","beta3Year","threeYearAverageReturn","fiveYearAverageReturn","morningStarOverallRating","category") if k in info}
            a["analystContext"]="Einzelaktien-Konsens für Fonds/ETPs nicht anwendbar."
        e["fit"]=fit
        e["quality"]=quality
        upside=number(e.get("analystUpside"))
        pe=number(info.get("forwardPE"))
        valuation=0 if pe is None or pe<=0 else 2 if pe<=15 else 1 if pe<=25 else -1 if pe>40 else 0
        score=fit+quality+valuation+max(-3,min(3,upside/10)) if fit is not None and quality is not None and upside is not None else None
        if kind in ("ETF","MUTUALFUND") and fit is not None and quality is not None: score=fit+quality
        e["rankingScore"]=score
        e["priority"]="Nicht vollständig bewertbar" if score is None else "A · zuerst prüfen" if score>=10 else "B · beobachten" if score>=7 else "C · nachrangig"
        e["reviewAsOf"]=today
        a["portfolioOverlap"]=fit_note
        a["automaticQualityMethod"]=f"{len(checks)} verfügbare Kennzahlen; {sum(checks)} über Modellschwelle. Sektorübergreifendes vereinfachtes Modell."
        a["automaticRankingMethod"]="Fit + Qualität + Forward-KGV-Komponente + begrenztes Analystenpotenzial; fehlende Pflichtdaten führen zu keiner Bewertung."

    entries.sort(key=lambda e:(e["rankingScore"] is not None,e["rankingScore"] or 0),reverse=True)
    for i,e in enumerate(entries,1): e["rank"]=i
    replacement="const entries="+json.dumps(entries,ensure_ascii=False,allow_nan=False,separators=(",",":"))+";"
    tmp=HTML.with_suffix(".tmp")
    tmp.write_text(html[:anchor+m.start()]+replacement+html[anchor+m.end():],encoding="utf-8")
    tmp.replace(HTML)
    save(ROOT/"data/generated/free-research-status.json",{"date":today,"total":len(entries),"retrieved":len(state["completed"]),"missing":[e["name"] for e in entries if e["name"] not in state["completed"]]})
if __name__=="__main__": main()
