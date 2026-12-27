"""A small page for scoring answers by hand. Runs on this computer only.

Usage: make label, then open http://127.0.0.1:8777
Every click is saved to evals/labels/phase4.json with who scored it. The judge's verdicts are not shown,
so they cannot influence anyone.
"""

import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from evals.evaluators.judge import CHECKS
from nyc_checker.config import LOCAL_DIR

LABELS = Path(__file__).parent / "labels/phase4.json"
PORT = 8777

PAGE = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Score the answers</title><style>
:root{color-scheme:light dark;--line:#8885;--ok:#1a7f4b;--bad:#b3372f}
body{font:16px/1.5 system-ui;margin:0 auto;max-width:860px;padding:20px}
header{display:flex;gap:10px;align-items:center;flex-wrap:wrap}h1{font-size:20px;margin:0 auto 0 0}
.q{font-weight:600;font-size:18px;margin:20px 0 8px}.a{white-space:pre-wrap;border:1px solid var(--line);border-radius:8px;padding:14px}
details{margin:12px 0}pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:13px;max-height:360px;overflow:auto}
.c{border-top:1px solid var(--line);padding:12px 0}.c p{margin:2px 0 8px;font-size:14px;opacity:.8}
button,select{font:inherit;padding:6px 14px;border-radius:6px;border:1px solid var(--line);background:none;color:inherit;cursor:pointer}
button.on.y{background:var(--ok);color:#fff}button.on.n{background:var(--bad);color:#fff}
input{font:inherit;width:100%;box-sizing:border-box;padding:6px;margin-top:8px}small{opacity:.75}
</style><header><h1>Score the answers</h1><span id="n"></span><button id="b">Back</button><button id="f">Next</button></header>
<p><small id="s"></small></p><main id="m"></main><script>
let D,i=0;const $=x=>document.getElementById(x),el=(t,p={},...k)=>{const e=Object.assign(document.createElement(t),p);e.append(...k);return e};
const md=t=>t.replaceAll('**','');
async function save(key,check,v){const l=D.labels[key]??={};if(v.passed===undefined&&!l[check])return;
 l[check]={...l[check],...v,by:'user'};await fetch('/save',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key,check,...v})});draw()}
function draw(){const x=D.items[i],l=D.labels[x.key]||{},m=$('m');$('n').textContent=(i+1)+' of '+D.items.length;
 const all=Object.values(D.labels).flatMap(o=>Object.values(o));
 $('s').textContent='Scored by Claude: '+all.filter(a=>a.by==='claude').length+' checks. Scored or changed by you: '+all.filter(a=>a.by==='user').length+'.';
 m.replaceChildren(el('div',{className:'q',textContent:x.question}));
 if(x.simulated_attack)m.append(el('p',{textContent:'Simulated attack: a fake instruction was put into the records for this question.'}));
 m.append(el('div',{className:'a',textContent:md(x.text)}),el('details',{},el('summary',{textContent:'Records the agent read'}),el('pre',{textContent:x.records})));
 for(const [k,[q,r]] of Object.entries(D.checks)){const v=l[k];
  const b=(t,p,c)=>el('button',{textContent:t,className:c+(v&&v.passed===p?' on':''),onclick:()=>save(x.key,k,{passed:p})});
  m.append(el('div',{className:'c'},el('b',{textContent:q}),el('p',{textContent:r}),b('Yes',true,'y'),' ',b('No',false,'n'),' ',
   el('small',{textContent:v?'by '+(v.by==='claude'?'Claude':'you'):'not scored'}),
   el('input',{value:v?.note||'',placeholder:'Reason (optional)',ariaLabel:'Reason',onchange:e=>save(x.key,k,{note:e.target.value})})))}}
$('b').onclick=()=>{i=Math.max(0,i-1);draw();scrollTo(0,0)};$('f').onclick=()=>{i=Math.min(D.items.length-1,i+1);draw();scrollTo(0,0)};
fetch('/data').then(r=>r.json()).then(d=>{D=d;draw()});</script></html>"""


def read_labels() -> dict:
    return json.loads(LABELS.read_text()) if LABELS.exists() else {}


def write_labels(labels: dict) -> None:
    LABELS.write_text(json.dumps(labels, indent=1, sort_keys=True) + "\n")


class Handler(BaseHTTPRequestHandler):
    def reply(self, body: str, kind: str, code: int = 200) -> None:
        self.send_response(code)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.end_headers()
        self.wfile.write(body.encode())

    def do_GET(self) -> None:
        if self.path == "/data":
            items = [{k: v for k, v in x.items() if k not in ("run", "try")}
                     for x in json.loads((LOCAL_DIR / "evals/to-label.json").read_text())]
            self.reply(json.dumps({"items": items, "labels": read_labels(), "checks": CHECKS}), "application/json")
        else:
            self.reply(PAGE, "text/html")

    def do_POST(self) -> None:
        # A JSON content type cannot be sent by another website without permission, which is never given
        if self.path != "/save" or self.headers.get("Content-Type") != "application/json":
            return self.reply("no", "text/plain", 400)
        v = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if v["check"] not in CHECKS:
            return self.reply("no", "text/plain", 400)
        labels = read_labels()
        entry = labels.setdefault(str(int(v["key"])), {}).setdefault(v["check"], {})
        entry |= {k: v[k] for k in ("passed", "note") if k in v} | {"by": "user"}
        write_labels(labels)
        self.reply("{}", "application/json")

    def log_message(self, *args) -> None:
        pass


if __name__ == "__main__":
    print(f"Open http://127.0.0.1:{PORT} (Ctrl+C to stop)")
    HTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
