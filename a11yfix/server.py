"""Local review page: a person approves or rejects each verified fix, then exports."""
import html
import json
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

from .export import export, load, save


class Decision(BaseModel):
    decision: str  # "approved" | "rejected" | "" (undecided)


def create_app(run_dir: Path) -> FastAPI:
    run_dir = run_dir.resolve()
    app = FastAPI(title="a11yfix review")

    @app.get("/", response_class=HTMLResponse)
    def index():
        return PAGE.replace("__RUN__", html.escape(run_dir.name))

    @app.get("/api/run")
    def get_run():
        return load(run_dir)

    @app.post("/api/fixes/{fix_id}")
    def decide(fix_id: str, body: Decision):
        if body.decision not in ("approved", "rejected", ""):
            raise HTTPException(400, "decision must be approved, rejected or empty")
        record = load(run_dir)
        for page in record["pages"]:
            for fix in page["fixes"]:
                if fix["id"] == fix_id:
                    if fix["status"] != "verified" and body.decision == "approved":
                        raise HTTPException(409, "only verified fixes can be approved")
                    fix["decision"] = body.decision or None
                    save(run_dir, record)
                    return {"ok": True}
        raise HTTPException(404, f"no fix {fix_id}")

    @app.post("/api/export")
    def do_export():
        return {"files": [p.name for p in export(run_dir)]}

    @app.get("/files/{sub}/{name}")
    def files(sub: str, name: str):
        if sub not in ("shots", "export"):
            raise HTTPException(404)
        path = (run_dir / sub / name).resolve()
        if path.parent != (run_dir / sub).resolve() or not path.is_file():
            raise HTTPException(404)
        return FileResponse(path)

    return app


def serve(run_dir: Path, port: int) -> None:
    if not (run_dir / "run.json").exists():
        raise SystemExit(f"{run_dir} has no run.json")
    print(f"Review page: http://127.0.0.1:{port}/")
    uvicorn.run(create_app(run_dir), host="127.0.0.1", port=port, log_level="warning")


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Review fixes - __RUN__</title>
<style>
  :root { --ink:#1b1f24; --muted:#57606a; --line:#d0d7de; --ok:#1a7f37; --warn:#9a6700; --bad:#cf222e; --accent:#0969da; }
  * { box-sizing: border-box; }
  body { margin:0; font:15px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif; color:var(--ink); background:#f6f8fa; }
  header { position:sticky; top:0; z-index:1; background:#fff; border-bottom:1px solid var(--line); padding:12px 24px;
           display:flex; gap:16px; align-items:center; flex-wrap:wrap; }
  header h1 { font-size:17px; margin:0; flex:1; }
  main { max-width:1100px; margin:0 auto; padding:16px 24px 64px; }
  .stats { display:flex; gap:24px; flex-wrap:wrap; margin:8px 0 16px; color:var(--muted); }
  .stats b { color:var(--ink); font-size:20px; display:block; }
  .fix { background:#fff; border:1px solid var(--line); border-radius:8px; padding:16px; margin:12px 0;
         display:grid; grid-template-columns:1fr 260px; gap:16px; }
  .fix.approved { border-left:4px solid var(--ok); } .fix.rejected { border-left:4px solid var(--bad); opacity:.75; }
  .fix h3 { margin:0 0 4px; font-size:16px; }
  .tag { display:inline-block; font-size:12px; padding:1px 8px; border-radius:10px; border:1px solid var(--line); margin-right:6px; }
  .tag.verified { color:var(--ok); border-color:var(--ok); } .tag.needs_human, .tag.error { color:var(--warn); border-color:var(--warn); }
  code, pre { font:13px/1.4 ui-monospace, Consolas, monospace; }
  pre { background:#f6f8fa; padding:8px; border-radius:6px; overflow:auto; max-height:120px; margin:6px 0; white-space:pre-wrap; word-break:break-all; }
  .change { font-weight:600; margin:8px 0; }
  .muted { color:var(--muted); font-size:13px; }
  .shots img { max-width:100%; min-width:96px; border:1px solid var(--line); border-radius:4px; display:block; margin-bottom:6px; background:#fff; }
  .actions { margin-top:10px; display:flex; gap:8px; }
  button { font:inherit; padding:6px 14px; border-radius:6px; border:1px solid var(--line); background:#fff; cursor:pointer; }
  button:focus-visible { outline:3px solid var(--accent); outline-offset:2px; }
  button.approve[aria-pressed=true] { background:var(--ok); color:#fff; border-color:var(--ok); }
  button.reject[aria-pressed=true] { background:var(--bad); color:#fff; border-color:var(--bad); }
  button.primary { background:var(--accent); color:#fff; border-color:var(--accent); }
  details { margin-top:6px; } summary { cursor:pointer; color:var(--muted); font-size:13px; }
  table { border-collapse:collapse; width:100%; background:#fff; } td, th { border:1px solid var(--line); padding:4px 8px; text-align:left; font-size:13px; }
  #status { color:var(--ok); }
  @media (max-width:760px) { .fix { grid-template-columns:1fr; } }
</style></head>
<body>
<header><h1>Review fixes <span class="muted" id="target"></span></h1>
  <button id="approveAll">Approve all verified</button>
  <button id="export" class="primary">Export approved</button>
  <span id="status" role="status" aria-live="polite"></span></header>
<main id="main"><p>Loading...</p></main>
<script>
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
let run;
function changeText(c) {
  if (!c) return '';
  if (c.kind === 'css') {
    const src = (c.sources || []).map(s => `${esc(s.selector)} (${esc(s.url.split('/').pop())}:${s.line})`).join(', ');
    return `color <code>${esc(c.old)}</code> &rarr; <code>${esc(c.value)}</code>, contrast ${c.ratio_before}:1 &rarr; ${c.ratio_after}:1`
         + (src ? `<div class="muted">rule edited: ${src}</div>` : '')
         + (c.override_selectors?.length ? `<div class="muted">override for ${c.override_selectors.length} element(s)</div>` : '');
  }
  if (c.kind === 'title') return `<code>&lt;title&gt;${esc(c.value)}&lt;/title&gt;</code>`;
  if (c.decorative) return '<code>alt=""</code> (decorative)';
  return `<code>${esc(c.attr)}="${esc(c.value)}"</code>`;
}
function fixCard(f) {
  const last = f.attempts.length ? f.attempts[f.attempts.length - 1].result : '';
  const shots = ['before', 'after'].filter(k => f.shots[k]).map(k =>
      `<figure style="margin:0"><img src="/files/shots/${esc(f.shots[k].split('/').pop())}" alt="${k} the fix: ${esc(f.nodes[0].selector)}"><figcaption class="muted">${k}</figcaption></figure>`).join('');
  const attempts = f.attempts.map(a => `<li>${a.change ? changeText(a.change) + ': ' : ''}${esc(a.result)}</li>`).join('');
  return `<article class="fix ${f.decision || ''}" id="${f.id}">
    <div>
      <h3>${esc(f.help)}</h3>
      <span class="tag ${f.status}">${f.status.replace('_', ' ')}</span><span class="tag">${esc(f.rule)}</span><span class="tag">${esc(f.impact)}</span><span class="tag">${f.nodes.length} element(s)</span>
      <div class="change">${f.change ? changeText(f.change) : 'No verified fix. Last attempt: ' + esc(last)}</div>
      ${f.change?.reason ? `<div class="muted">Reasoning: ${esc(f.change.reason)}</div>` : ''}
      <div class="muted">${esc(f.why)}</div>
      <pre>${esc(f.nodes[0].html)}</pre>
      <details><summary>${f.attempts.length} attempt(s), ${f.nodes.length} element(s)</summary>
        <ol>${attempts}</ol><ul>${f.nodes.map(n => `<li><code>${esc(n.selector)}</code></li>`).join('')}</ul></details>
      ${f.status === 'verified' ? `<div class="actions">
        <button class="approve" aria-pressed="${f.decision === 'approved'}" data-id="${f.id}" data-d="approved">Approve</button>
        <button class="reject" aria-pressed="${f.decision === 'rejected'}" data-id="${f.id}" data-d="rejected">Reject</button></div>` : ''}
    </div>
    <div class="shots">${shots || '<span class="muted">no screenshot (element not visible)</span>'}</div>
  </article>`;
}
function render() {
  document.getElementById('target').textContent = run.target + ' - LLM: ' + run.provider;
  document.getElementById('main').innerHTML = run.pages.map(p => {
    if (p.error) return `<h2>${esc(p.url)}</h2><p>Could not process: ${esc(p.error)}</p>`;
    const sum = o => Object.values(o).reduce((a, b) => a + b, 0);
    const v = p.fixes.filter(f => f.status === 'verified').length;
    const skipped = p.not_attempted.length ? `<details><summary>${p.not_attempted.length} violation group(s) not attempted</summary><table><tr><th>Rule</th><th>Impact</th><th>Elements</th><th>Why</th></tr>${
      p.not_attempted.map(s => `<tr><td>${esc(s.rule)}</td><td>${esc(s.impact)}</td><td>${s.count}</td><td>${esc(s.why)}</td></tr>`).join('')}</table></details>` : '';
    return `<h2>${esc(p.url)}</h2>
      <div class="stats"><div><b>${sum(p.before)}</b>violations before</div><div><b>${sum(p.after)}</b>after verified fixes</div>
      <div><b>${v}</b>fixes verified</div><div><b>${p.fixes.length - v}</b>need a person</div></div>${skipped}
      ${p.fixes.map(fixCard).join('')}`;
  }).join('');
}
async function decide(id, d) {
  const r = await fetch('/api/fixes/' + id, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({decision: d})});
  if (!r.ok) { document.getElementById('status').textContent = (await r.json()).detail; return; }
  for (const p of run.pages) for (const f of p.fixes) if (f.id === id) f.decision = d || null;
  render(); document.querySelector(`#${id} [data-d="${d}"]`)?.focus();
}
document.addEventListener('click', async e => {
  const b = e.target.closest('button[data-id]');
  if (b) { const cur = b.getAttribute('aria-pressed') === 'true'; decide(b.dataset.id, cur ? '' : b.dataset.d); }
});
document.getElementById('approveAll').onclick = async () => {
  for (const p of run.pages) for (const f of p.fixes) if (f.status === 'verified' && f.decision !== 'rejected') await decide(f.id, 'approved');
  document.getElementById('status').textContent = 'All verified fixes approved';
};
document.getElementById('export').onclick = async () => {
  const r = await (await fetch('/api/export', {method: 'POST'})).json();
  document.getElementById('status').innerHTML = 'Exported: ' + r.files.map(n => `<a href="/files/export/${n}">${n}</a>`).join(', ');
};
fetch('/api/run').then(r => r.json()).then(d => { run = d; render(); });
</script></body></html>
"""
