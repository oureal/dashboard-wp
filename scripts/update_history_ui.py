#!/usr/bin/env python3
"""Render unified long-term history for Depot 1 + Depot 2.

This renderer is intentionally idempotent: running it repeatedly replaces one
complete, explicitly marked JavaScript block instead of matching a partial
renderHistoryChart() call inside an event handler.
"""
from __future__ import annotations
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INDEX = ROOT / 'index.html'

SCRIPT_START = '/* history-ui-script-' + 'v3:start */'
SCRIPT_END = '/* history-ui-script-' + 'v3:end */'

BLOCK = r'''/* history-ui-script-v3:start */
const chartHistory=DATA.history;
const wealthParts=[['Wertpapiere',Math.max(0,Number(DATA.meta.total||0)-Number(DATA.meta.cash||0)-Number(DATA.meta.gold||0)-Number(DATA.meta.bitcoin||0))],['Bitcoin',Number(DATA.meta.bitcoin||0)],['Gold',Number(DATA.meta.gold||0)],['Cash',Number(DATA.meta.cash||0)]];
const wealthTotal=wealthParts.reduce((s,x)=>s+x[1],0);
const wealthKpisEl=document.getElementById('wealthKpis');if(wealthKpisEl)wealthKpisEl.innerHTML=wealthParts.map(x=>`<div class="card kpi"><div class="label">${x[0]}</div><div class="value">${eur.format(x[1])}</div><div class="note">${wealthTotal?pct.format(x[1]/wealthTotal):'–'} vom Gesamtvermögen</div></div>`).join('');
const wealthStops=['#60a5fa','#a78bfa','#fbbf24','#94a3b8'];
let wealthPos=0;
const wealthSegments=wealthParts.map((x,i)=>{const a=wealthTotal?100*wealthPos/wealthTotal:0;wealthPos+=x[1];const b=wealthTotal?100*wealthPos/wealthTotal:0;return {a,b,mid:(a+b)/2,color:wealthStops[i]};});
const wealthGradient=wealthSegments.map(s=>`${s.color} ${s.a}% ${s.b}%`).join(',');
const wealthDonutEl=document.getElementById('wealthDonut');
if(wealthDonutEl){
 const W=700,H=260,cx=150,cy=130,r=88;
 const connectors=wealthSegments.map((s,i)=>{const ang=(s.mid*3.6-90)*Math.PI/180;const x1=cx+Math.cos(ang)*r,y1=cy+Math.sin(ang)*r;const y2=58+i*48;return `<path d="M ${x1.toFixed(1)} ${y1.toFixed(1)} L 275 ${y2} L 320 ${y2}" fill="none" stroke="${s.color}" stroke-width="1.8" opacity=".9"/>`;}).join('');
 const legend=wealthParts.map((x,i)=>`<g transform="translate(330 ${43+i*48})"><rect width="11" height="11" rx="3" fill="${wealthStops[i]}"/><text x="20" y="10" fill="currentColor" font-size="14">${x[0]}</text><text x="330" y="10" text-anchor="end" fill="currentColor" font-size="14" font-weight="700">${eur.format(x[1])} · ${wealthTotal?pct.format(x[1]/wealthTotal):'–'}</text></g>`).join('');
 wealthDonutEl.innerHTML=`<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Vermögensstruktur mit Legende" style="width:100%;max-width:760px;height:auto;overflow:visible"><foreignObject x="62" y="42" width="176" height="176"><div xmlns="http://www.w3.org/1999/xhtml" style="width:176px;height:176px;border-radius:50%;background:conic-gradient(${wealthGradient});position:relative"><div style="position:absolute;inset:30px;border-radius:50%;background:#fff;color:#000;display:flex;align-items:center;justify-content:center;text-align:center;font-weight:800;font-size:15px">${eur.format(wealthTotal)}</div></div></foreignObject>${connectors}${legend}</svg>`;
}
const parseHistoryDate=s=>{{const [d,m,y]=s.split('.').map(Number);return new Date(Date.UTC(y,m-1,d));}};
const firstHistory=chartHistory[0],lastHistory=chartHistory[chartHistory.length-1];
const firstTs=parseHistoryDate(firstHistory.date).getTime(),lastTs=parseHistoryDate(lastHistory.date).getTime();
const startYear=parseHistoryDate(firstHistory.date).getUTCFullYear(),endYear=parseHistoryDate(lastHistory.date).getUTCFullYear();
const netContrib=Number(lastHistory.net_contributions||0),historyGain=Number(lastHistory.gain??(lastHistory.value-netContrib)),historyPct=lastHistory.simple_return==null?null:Number(lastHistory.simple_return);
let activeHistoryRange='y3',activeCheckpointMode='year';
const historyKpis=[
 ['Gesamtdepot · '+endYear,eur.format(lastHistory.value),'Depot 1 + Depot 2'],
 ['Wertzuwachs',eur.format(historyGain),historyPct==null?'nicht berechenbar':(historyGain>=0?'+':'')+pct.format(historyPct)],
 ['Kumulierter Geldfluss',eur.format(netContrib),'Einzahlungen abzüglich Auszahlungen'],
 ['Dargestellter Zeitraum',startYear+' → '+endYear,'Jahre · Quartale']
];
document.getElementById('historyKpis').innerHTML=historyKpis.map(x=>`<div class="card kpi"><div class="label">${{x[0]}}</div><div class="value">${{x[1]}}</div><div class="note">${{x[2]}}</div></div>`).join('');
document.getElementById('historyPeriodBadge').textContent=startYear+' → '+endYear;

function rowAtOrBefore(ts){{
 let found=null;
 for(const row of chartHistory){{const t=parseHistoryDate(row.date).getTime();if(t<=ts)found=row;else break;}}
 return found;
}}
function checkpointRows(mode='half'){{
 const out=[];
 for(let year=startYear;year<=endYear;year++){{
  if(mode==='year'){{
   const cutoff=Date.UTC(year,11,31);if(cutoff<firstTs)continue;
   const row=rowAtOrBefore(Math.min(cutoff,lastTs));if(row)out.push({{...row,period:`${{year}}`}});
  }}else{{
   for(let half=1;half<=2;half++){{
    const periodStart=Date.UTC(year,half===1?0:6,1);if(periodStart>lastTs)continue;
    const cutoff=half===1?Date.UTC(year,5,30):Date.UTC(year,11,31);if(cutoff<firstTs)continue;
    const row=rowAtOrBefore(Math.min(cutoff,lastTs));if(row)out.push({{...row,period:`${{year}} · H${{half}}`}});
   }}
  }}
 }}
 return out;
}}
function renderHistoryBars(){{
 const sample=checkpointRows(activeCheckpointMode),maxValue=Math.max(...sample.map(x=>Number(x.value)||0),1);
 document.getElementById('historyBars').innerHTML=sample.map(x=>`<div class="bar-row"><span>${{x.period}}</span><div class="bar-track"><div class="bar-fill" style="width:${{Math.max(0,Math.min(100,100*Number(x.value||0)/maxValue))}}%"></div></div><div class="bar-value">${{eur.format(Number(x.value||0))}}</div></div>`).join('');
}}
function visibleHistory(){{
 if(activeHistoryRange==='max')return chartHistory;
 const months={{m1:1,m6:6,y1:12,y3:36,y5:60}}[activeHistoryRange]||0;
 const cutoff=new Date(lastTs);cutoff.setUTCMonth(cutoff.getUTCMonth()-months);
 const rows=chartHistory.filter(x=>parseHistoryDate(x.date).getTime()>=cutoff.getTime());
 const before=rowAtOrBefore(cutoff.getTime());
 if(before&&(!rows.length||rows[0]!==before))rows.unshift(before);
 return rows.length>1?rows:chartHistory.slice(-2);
}}
function renderHistoryChart(){{
 const visible=visibleHistory(),visibleFirstTs=parseHistoryDate(visible[0].date).getTime(),visibleLastTs=parseHistoryDate(visible[visible.length-1].date).getTime();
 const visibleStartYear=parseHistoryDate(visible[0].date).getUTCFullYear(),visibleEndYear=parseHistoryDate(visible[visible.length-1].date).getUTCFullYear();
 const el=document.getElementById('historyChart'),W=Math.max(520,el.clientWidth||700),H=360,pad={{l:70,r:30,t:28,b:72}};
 const vals=visible.flatMap(x=>[Number(x.value),Number(x.net_contributions||0)]),rawMin=Math.min(...vals),rawMax=Math.max(...vals),margin=Math.max(1,(rawMax-rawMin)*.04),min=Math.max(0,rawMin-margin),max=rawMax+margin,span=Math.max(1,max-min);
 const xForTs=ts=>pad.l+(ts-visibleFirstTs)*(W-pad.l-pad.r)/Math.max(1,visibleLastTs-visibleFirstTs);
 const mk=key=>visible.map(x=>({{x:xForTs(parseHistoryDate(x.date).getTime()),y:pad.t+(max-Number(x[key]||0))/span*(H-pad.t-pad.b),...x}}));
 const pts=mk('value'),cpts=mk('net_contributions'),path=a=>a.map((p,i)=>(i?'L':'M')+p.x+' '+p.y).join(' ');
 const grid=[0,.25,.5,.75,1].map(f=>{{const v=min+(max-min)*(1-f),y=pad.t+f*(H-pad.t-pad.b);return `<line x1="${{pad.l}}" y1="${{y}}" x2="${{W-pad.r}}" y2="${{y}}" stroke="#2a3656"/><text x="${{pad.l-10}}" y="${{y+4}}" text-anchor="end" fill="#9aa7c2" font-size="11">${{eur.format(v)}}</text>`}}).join('');
 const quarterTicks=[],yearLabels=[];
 for(let year=visibleStartYear;year<=visibleEndYear;year++){{
  const rangeStart=Math.max(visibleFirstTs,Date.UTC(year,0,1)),rangeEnd=Math.min(visibleLastTs,Date.UTC(year,11,31));
  if(rangeStart<=rangeEnd)yearLabels.push(`<text class="history-year-label" x="${{xForTs((rangeStart+rangeEnd)/2)}}" y="${{H-27}}" text-anchor="middle" fill="#eef2ff" font-size="11" font-weight="700">${{year}}</text>`);
  for(let q=1;q<=4;q++){{
   const qStart=Date.UTC(year,(q-1)*3,1),qEnd=Date.UTC(year,q*3,0);if(qEnd<visibleFirstTs||qStart>visibleLastTs)continue;
   const mid=(Math.max(qStart,visibleFirstTs)+Math.min(qEnd,visibleLastTs))/2,boundary=xForTs(Math.max(qStart,visibleFirstTs));
   quarterTicks.push(`<line x1="${{boundary}}" y1="${{pad.t}}" x2="${{boundary}}" y2="${{H-pad.b}}" stroke="#23304c" stroke-dasharray="3 5"/><text class="history-quarter-label" x="${{xForTs(mid)}}" y="${{H-10}}" text-anchor="middle" fill="#9aa7c2" font-size="9">Q${{q}}</text>`);
  }}
 }}
 const legend=`<g transform="translate(${{pad.l+8}},12)"><line x1="0" y1="0" x2="24" y2="0" stroke="#60a5fa" stroke-width="3"/><text x="30" y="4" fill="#eef2ff" font-size="11">Gesamtdepot</text><line x1="120" y1="0" x2="144" y2="0" stroke="#fbbf24" stroke-width="3" stroke-dasharray="6 5"/><text x="150" y="4" fill="#eef2ff" font-size="11">Kumulierter Geldfluss</text></g>`;
 el.innerHTML=`<svg viewBox="0 0 ${{W}} ${{H}}" width="100%" height="100%" role="img" aria-label="Gesamtdepotentwicklung ${{visibleStartYear}} bis ${{visibleEndYear}} mit Quartalsmarken und kumuliertem Geldfluss">${{grid}}${{quarterTicks.join('')}}<path d="${{path(cpts)}}" fill="none" stroke="#fbbf24" stroke-width="2.5" stroke-dasharray="6 5"/><path d="${{path(pts)}}" fill="none" stroke="#60a5fa" stroke-width="3" stroke-linecap="round"/>${{yearLabels.join('')}}${{legend}}</svg>`;
}}
function bindHistoryControls(){{
 document.querySelectorAll('#historyRangeControls button').forEach(btn=>btn.addEventListener('click',()=>{{activeHistoryRange=btn.dataset.range;document.querySelectorAll('#historyRangeControls button').forEach(b=>b.classList.toggle('active',b===btn));renderHistoryChart();}}));
 document.querySelectorAll('#checkpointControls button').forEach(btn=>btn.addEventListener('click',()=>{{activeCheckpointMode=btn.dataset.mode;document.querySelectorAll('#checkpointControls button').forEach(b=>b.classList.toggle('active',b===btn));renderHistoryBars();}}));
}}
renderHistoryBars();renderHistoryChart();bindHistoryControls();
/* history-ui-script-v3:end */'''
# BLOCK is a raw template; normalize legacy f-string escapes once at definition time.
BLOCK = BLOCK.replace('{{', '{').replace('}}', '}')

CONTROLS_CSS = '''
/* history-period-controls-v1 */
.history-switch{display:flex;gap:0;flex-wrap:wrap;margin:0 0 14px}.history-switch button{border:1px solid var(--line);border-right:0;background:#0e1729;color:#eef2ff;padding:9px 16px;cursor:pointer;min-width:58px}.history-switch button:first-child{border-radius:9px 0 0 9px}.history-switch button:last-child{border-right:1px solid var(--line);border-radius:0 9px 9px 0}.history-switch button.active{background:#24599a;color:white}.history-card-head{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;margin-bottom:4px}.history-card-head h3{margin:0}.history-card-head .history-switch{margin:0 0 8px}
'''

LEFT_CONTROLS = '''<div class="history-card-head"><h3>Depotwert im Zeitverlauf</h3><div id="historyRangeControls" class="history-switch" aria-label="Chartzeitraum"><button data-range="m1">1M</button><button data-range="m6">6M</button><button data-range="y1">1J</button><button data-range="y3" class="active">3J</button><button data-range="y5">5J</button><button data-range="max">Max</button></div></div>'''
RIGHT_CONTROLS = '''<div class="history-card-head"><h3>Stichtagsvergleich</h3><div id="checkpointControls" class="history-switch" aria-label="Stichtagsintervall"><button data-mode="year" class="active">Jährlich</button><button data-mode="half">Halbjährlich</button></div></div>'''


def replace_script_block(text: str) -> str:
    """Replace exactly one complete history JS block, safely on repeated runs."""
    marked = re.compile(re.escape(SCRIPT_START) + r'.*?' + re.escape(SCRIPT_END), flags=re.S)
    if marked.search(text): return marked.sub(BLOCK, text, count=1)
    interactive = re.compile(r"const chartHistory=DATA\.history;.*?renderHistoryBars\(\);renderHistoryChart\(\);bindHistoryControls\(\);", flags=re.S)
    if interactive.search(text): return interactive.sub(BLOCK, text, count=1)
    legacy = re.compile(r"(?:const fullHistory=DATA\.history;.*?|const firstHistory=DATA\.history\[0\], lastHistory=DATA\.history\[DATA\.history\.length-1\];.*?)renderHistoryChart\(\);", flags=re.S)
    if legacy.search(text): return legacy.sub(BLOCK, text, count=1)
    raise ValueError('Could not locate a complete history chart block')


def main():
    text = INDEX.read_text(encoding='utf-8')
    text = re.sub(r'/\* dynamic-history-labels-v2 \*/\s*\(function\(\)\{.*?\}\)\(\);\s*', '', text, flags=re.S)
    text = replace_script_block(text)
    # The wealth card ends on its own line. The analysis runs to the end of the history page.
    wealth_before_analysis = re.compile(
        r'(?P<wealth>^ <div[^\n]*Ebene 1 · Vermögensstruktur[^\n]*id="wealthDonut"[^\n]*\n)'
        r'(?P<analysis>^ <div[^\n]*Ebene 2 · Entwicklung & Detailanalyse[^\n]*\n.*?)(?=^</section>)',
        flags=re.M | re.S,
    )
    text = wealth_before_analysis.sub(
        lambda match: (
            match['analysis'].replace('Ebene 2 ·', 'Ebene 1 ·', 1)
            + match['wealth'].replace('Ebene 1 ·', 'Ebene 2 ·', 1)
        ),
        text,
        count=1,
    )
    text = re.sub(r'\s*<div class="notice small" style="margin-top:18px">.*?</div>', '', text, count=1, flags=re.S)
    text = re.sub(r'/\* history-period-controls-v1 \*/.*?(?=</style>)', '', text, flags=re.S)
    text = text.replace('</style>', CONTROLS_CSS + '</style>', 1)
    text = re.sub(r'<div class="history-card-head"><h3>Depotwert im Zeitverlauf</h3>.*?</div></div>|<h3>Depotwert im Zeitverlauf</h3>', LEFT_CONTROLS, text, count=1, flags=re.S)
    text = re.sub(r'<div class="history-card-head"><h3>Stichtagsvergleich</h3>.*?</div></div>|<h3>Stichtagsvergleich</h3>', RIGHT_CONTROLS, text, count=1, flags=re.S)

    old_note = "<p><b>Gesamtwert:</b> von ${eur.format(oldTotal)} auf ${eur.format(newTotal)} – eine Veränderung von <b>${eur.format(historyGain)} (${historyGain>=0?'+':''}${pct.format(historyPct)})</b>.</p>"
    legacy_note = "<p><b>Änderung zum letzten Tag:</b> von ${eur.format(oldTotal)} auf ${eur.format(newTotal)} – <b>${eur.format(newTotal-oldTotal)} (${oldTotal?((newTotal-oldTotal)>=0?'+':'')+pct.format((newTotal-oldTotal)/oldTotal):'–'})</b>. &nbsp; <b>Gesamte Änderung seit Beginn:</b> <b>${eur.format(historyGain)} (${historyPct==null?'–':(historyGain>=0?'+':'')+pct.format(historyPct)})</b>.</p>"
    styled_note = "<p><b>Änderung zum letzten Tag:</b> von ${eur.format(oldTotal)} auf ${eur.format(newTotal)} – <b style=\"color:${dailyTone};font-weight:800\">${eur.format(dailyChange)} (${dailyPct==null?'–':(dailyChange>=0?'+':'')+pct.format(dailyPct)})</b>. &nbsp; <b>Gesamte Änderung seit Beginn:</b> <b>${eur.format(historyGain)} (${historyPct==null?'–':(historyGain>=0?'+':'')+pct.format(historyPct)})</b>.</p>"
    if old_note in text:
        text = text.replace(old_note, styled_note, 1)
    elif legacy_note in text:
        text = text.replace(legacy_note, styled_note, 1)
    elif styled_note not in text:
        raise ValueError('Could not locate portfolio change summary')

    if text.count("const chartHistory=DATA.history;") != 1: raise ValueError('History UI JavaScript block duplicated or missing')
    if 'Die Historie umfasst <b>Depot 1 und Depot 2</b>' in text: raise ValueError('Legacy history notice was not removed')

    INDEX.write_text(text, encoding='utf-8')
    print('Updated history UI idempotently and preserved styled daily change.')


if __name__ == '__main__':
    main()
