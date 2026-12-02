"""Website: live KPI dashboard + 'Ask a business question' box. Zero extra dependencies.
Run:  python src/web/server.py   ->  http://127.0.0.1:8000   (set HOST/PORT env to change)"""
import sys, os, json, pathlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "src" / "agent")]
os.chdir(ROOT)
from db import query
from analytics import load_kpis, HTML
from graph import ask

CHAT = """<div id=chat style="margin:16px 24px;padding:16px;background:#fff;border-radius:10px;font-size:14px">
<b>Ask a business question</b>
<div style="display:flex;gap:8px;margin:10px 0"><input style="flex:1;padding:10px;border:1px solid #ccc;border-radius:8px" maxlength=300
 placeholder="Which product category dropped in sales last month, and why?"><button style="padding:10px 18px;border:0;border-radius:8px;background:#2563eb;color:#fff;cursor:pointer">Ask</button></div>
<div class=out></div></div>
<script>(function(){const box=document.getElementById('chat'),inp=box.querySelector('input'),btn=box.querySelector('button'),out=box.querySelector('.out');
const el=(t,txt,css)=>{const e=document.createElement(t);if(txt!==undefined)e.textContent=txt;if(css)e.style.cssText=css;return e};
function table(t){const e=el('table',undefined,'border-collapse:collapse;margin:6px 0;font-size:13px');const h=el('tr');
 t.columns.forEach(c=>h.append(el('th',c,'text-align:left;padding:3px 10px;border-bottom:1px solid #ddd')));e.append(h);
 t.data.forEach(r=>{const tr=el('tr');r.forEach(v=>tr.append(el('td',v,'padding:3px 10px')));e.append(tr)});return e}
async function go(){const q=inp.value.trim();if(!q)return;out.replaceChildren(el('p','Thinking...'));btn.disabled=true;
 try{const r=await (await fetch('/api/ask',{method:'POST',body:JSON.stringify({question:q})})).json();out.replaceChildren();
  if(r.error){out.append(el('p',r.error,'color:#b91c1c'));return}
  if(r.alert)out.append(el('p','ALERT triggered: '+r.email_status,'background:#fee2e2;padding:8px;border-radius:6px'));
  out.append(el('p',r.summary,'white-space:pre-wrap'));
  if(r.result)out.append(table(r.result));(r.followups||[]).forEach(f=>out.append(el('small','Follow-up analysis'),table(f)));
  const d=el('details');d.append(el('summary','SQL used'),el('pre',r.sql,'white-space:pre-wrap;background:#f5f6f8;padding:8px'));out.append(d);
 }catch(e){out.replaceChildren(el('p','Request failed: '+e,'color:#b91c1c'))}finally{btn.disabled=false}}
btn.onclick=go;inp.onkeydown=e=>{if(e.key==='Enter')go()}})();</script>"""

def page():
    data = {n: json.loads(query(s).to_json(orient="records")) for n, s in load_kpis().items()}
    return HTML.replace("__DATA__", json.dumps(data)).replace("</h1>", "</h1>" + CHAT, 1)

def tbl(df): return json.loads(df.head(20).to_json(orient="split", index=False))

class H(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json"):
        b = body.encode(); self.send_response(code); self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        if self.path in ("/", "/index.html"): self._send(200, page(), "text/html; charset=utf-8")
        else: self._send(404, "{}")
    def do_POST(self):
        if self.path != "/api/ask": return self._send(404, "{}")
        n = int(self.headers.get("Content-Length", 0))
        if n > 2000: return self._send(413, json.dumps({"error": "Question too long"}))
        try: q = json.loads(self.rfile.read(n)).get("question", "").strip()[:300]
        except Exception: q = ""
        if not q: return self._send(400, json.dumps({"error": "Empty question"}))
        try:
            r = ask(q)
            self._send(200, json.dumps({"summary": r["summary"], "sql": r.get("sql", ""), "alert": r.get("alert", False),
                "email_status": r.get("email_status", ""), "result": tbl(r["df"]) if "df" in r else None,
                "followups": [tbl(f["df"]) for f in r.get("followups", [])]}))
        except Exception as e: self._send(500, json.dumps({"error": f"Agent error: {e}"}))
    def log_message(self, *a): pass

if __name__ == "__main__":
    host, port = os.getenv("HOST", "127.0.0.1"), int(os.getenv("PORT", 8000))
    print(f"Serving on http://{host}:{port}"); ThreadingHTTPServer((host, port), H).serve_forever()
