"""Run KPI SQL -> pandas, export CSVs (Looker Studio / Power BI ready), build dashboard/index.html."""
import re, json, pathlib
from db import query

def load_kpis(path="sql/kpis.sql"):
    parts = re.split(r"^-- name:\s*(\w+)\s*$", pathlib.Path(path).read_text(), flags=re.M)
    return {parts[i]: parts[i + 1].strip() for i in range(1, len(parts), 2)}

HTML = """<!doctype html><html><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>E-commerce KPI Dashboard</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"></script>
<style>body{font-family:system-ui,sans-serif;margin:0;background:#f5f6f8;color:#1c1f26}h1{padding:16px 24px;margin:0;background:#1c1f26;color:#fff;font-size:20px}
.k{display:flex;gap:12px;padding:16px 24px;flex-wrap:wrap}.k div{background:#fff;padding:12px 18px;border-radius:10px;min-width:140px}.k b{display:block;font-size:22px}
.g{display:grid;grid-template-columns:repeat(auto-fit,minmax(380px,1fr));gap:16px;padding:0 24px 24px}.c{background:#fff;border-radius:10px;padding:14px}</style></head><body>
<h1>E-commerce KPI Dashboard</h1><div class=k id=k></div>
<div class=g><div class=c><canvas id=a></canvas></div><div class=c><canvas id=b></canvas></div>
<div class=c><select id=sel></select><canvas id=d></canvas></div><div class=c><canvas id=e></canvas></div><div class=c><canvas id=f></canvas></div></div>
<script>const D=__DATA__;const fmt=n=>n.toLocaleString(undefined,{maximumFractionDigits:0});
const last=D.monthly_revenue.at(-1);const rep=D.repeat_customers.find(x=>x.segment=='repeat');
document.getElementById('k').innerHTML=[['Latest month',last.month],['Revenue',fmt(last.revenue)],['MoM',(last.mom_pct??0)+'%'],['Orders',fmt(last.orders)],['Repeat customers',rep.pct+'%']].map(x=>`<div>${x[0]}<b>${x[1]}</b></div>`).join('');
const mk=(id,t,type,labels,sets)=>new Chart(document.getElementById(id),{type,data:{labels,datasets:sets},options:{plugins:{title:{display:true,text:t}},scales:{y:{beginAtZero:true}}}});
mk('a','Monthly revenue','line',D.monthly_revenue.map(r=>r.month),[{label:'Revenue',data:D.monthly_revenue.map(r=>r.revenue),borderColor:'#2563eb'}]);
mk('b','Revenue by category','bar',D.top_categories.map(r=>r.category),[{label:'Revenue',data:D.top_categories.map(r=>r.revenue),backgroundColor:'#10b981'}]);
const cm=D.category_monthly,ms=[...new Set(cm.map(r=>r.month))],cs=[...new Set(cm.map(r=>r.category))];
const ds=c=>({label:c,data:ms.map(m=>(cm.find(r=>r.month==m&&r.category==c)||{}).revenue||0)});
const dc=mk('d','Category drilldown (monthly)','line',ms,cs.map(ds));
const sel=document.getElementById('sel');sel.innerHTML='<option value="">All categories</option>'+cs.map(c=>`<option>${c}</option>`).join('');
sel.onchange=()=>{dc.data.datasets=(sel.value?[sel.value]:cs).map(ds);dc.update()};
mk('e','Avg review by delivery delay','bar',D.delay_vs_review.map(r=>r.bucket),[{label:'Avg review',data:D.delay_vs_review.map(r=>r.avg_review),backgroundColor:'#f59e0b'}]);
mk('f','Campaign ROI % by channel','bar',D.campaign_roi.map(r=>r.channel),[{label:'ROI %',data:D.campaign_roi.map(r=>r.roi_pct),backgroundColor:'#8b5cf6'}]);
</script></body></html>"""

if __name__ == "__main__":
    out = pathlib.Path("exports"); out.mkdir(exist_ok=True)
    data = {}
    for name, sql in load_kpis().items():
        df = query(sql); df.to_csv(out / f"{name}.csv", index=False)
        data[name] = json.loads(df.to_json(orient="records")); print(f"\n== {name} ==\n{df.tail(6).to_string(index=False)}")
    pathlib.Path("dashboard/index.html").write_text(HTML.replace("__DATA__", json.dumps(data)))
    print("\nWrote exports/*.csv and dashboard/index.html")
