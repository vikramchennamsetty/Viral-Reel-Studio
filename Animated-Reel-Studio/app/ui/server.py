"""Lightweight FastAPI web control panel for Animated-Reel-Studio."""

from __future__ import annotations

import json
import threading
import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

from app.common import OUTPUT_DIR, STUDIO_ROOT, load_styles
from app.pipeline import run_animated_reel_project
from app.storyboard.schema import ALLOWED_CATEGORIES

app = FastAPI(title="Animated-Reel-Studio Control Panel")

_JOBS: dict[str, dict[str, Any]] = {}
_LOCK = threading.Lock()


class CreateReelRequest(BaseModel):
    topic: str
    custom_script: str | None = None
    category: str | None = None
    style: str = "CYBER_EXPLAINER"
    voice: str = "en_US-lessac-medium"
    music_mood: str = "futuristic_electronic"
    target_duration_sec: float = 70.0


def _worker_run(job_id: str, req: CreateReelRequest) -> None:
    def _on_stage(stage: str, extra: dict[str, Any]) -> None:
        with _LOCK:
            _JOBS[job_id]["status"] = stage
            _JOBS[job_id].update(extra)

    try:
        res = run_animated_reel_project(
            topic=req.topic,
            project_id=job_id,
            custom_script=req.custom_script,
            category=req.category or None,
            style=req.style,
            voice=req.voice,
            music_mood=req.music_mood,
            target_duration_sec=req.target_duration_sec,
            on_stage=_on_stage,
        )
        with _LOCK:
            _JOBS[job_id]["status"] = "completed" if res["ok"] else "failed"
            _JOBS[job_id]["manifest"] = res["manifest"]
            _JOBS[job_id]["qc_report"] = res["qc_report"]
    except Exception as exc:
        with _LOCK:
            _JOBS[job_id]["status"] = "failed"
            _JOBS[job_id]["error"] = str(exc)


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    styles = list(load_styles().get("styles", {}).keys())
    cats_opts = "".join(f'<option value="{c}">{c}</option>' for c in ALLOWED_CATEGORIES)
    style_opts = "".join(f'<option value="{s}">{s}</option>' for s in styles)
    voices = [p.stem for p in sorted((STUDIO_ROOT / "assets" / "voices").glob("*.onnx"))] or ["en_US-lessac-medium"]
    voice_opts = "".join(f'<option value="{v}">{v}</option>' for v in voices)
    moods = ["futuristic_electronic", "ambient_cinematic", "upbeat_minimal", "dark_suspense", "curious_pulse", "upbeat_ambient"]
    mood_opts = "".join(f'<option value="{m}">{m}</option>' for m in moods)

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Animated-Reel-Studio</title>
<style>
  body{{font-family:system-ui,sans-serif;background:#070B19;color:#F8FAFC;margin:0;padding:24px;}}
  .wrap{{max-width:960px;margin:0 auto;display:grid;gap:20px;}}
  .card{{background:#0F1B3D;border:1px solid #1E3A8A;border-radius:14px;padding:20px;}}
  label{{display:block;font-size:13px;color:#94A3B8;margin:10px 0 4px;}}
  input,select,textarea{{width:100%;box-sizing:border-box;padding:10px;border-radius:8px;border:1px solid #334155;background:#070B19;color:#F8FAFC;}}
  .row{{display:grid;grid-template-columns:1fr 1fr;gap:12px;}}
  button{{margin-top:16px;padding:12px 20px;border:0;border-radius:8px;background:#00E5FF;color:#070B19;font-weight:700;cursor:pointer;}}
  pre{{background:#050814;padding:12px;border-radius:8px;overflow:auto;max-height:260px;font-size:12px;}}
  .thumbs{{display:flex;gap:10px;flex-wrap:wrap;margin-top:10px;}}
  .thumbs img{{width:130px;border-radius:8px;border:1px solid #334155;}}
  a{{color:#00E5FF;}}
</style>
</head>
<body>
<div class="wrap">
  <div class="card">
    <h2>AI Animated Reel Studio — Control Panel</h2>
    <label>Topic</label>
    <input id="topic" placeholder="e.g. Why AI agents will change software development" />
    <label>Custom Script (optional — overrides topic generator)</label>
    <textarea id="script" rows="4" placeholder="Paste custom narration script..."></textarea>
    <div class="row">
      <div><label>Content Category</label><select id="cat"><option value="">Auto-detect</option>{cats_opts}</select></div>
      <div><label>Visual Style</label><select id="style">{style_opts}</select></div>
    </div>
    <div class="row">
      <div><label>Voice</label><select id="voice">{voice_opts}</select></div>
      <div><label>Music Mood</label><select id="mood">{mood_opts}</select></div>
    </div>
    <label>Target Duration (seconds, e.g. 15 smoke test or 60–90 full reel)</label>
    <input id="dur" type="number" value="70" min="12" max="90" />
    <button onclick="startJob()">Create New Reel</button>
  </div>
  <div class="card">
    <h3>Job Status & Outputs</h3>
    <div id="status">No job started yet.</div>
    <div id="links" style="margin-top:10px;"></div>
    <div id="thumbs" class="thumbs"></div>
    <pre id="details"></pre>
  </div>
</div>
<script>
let pollTimer=null;
async function startJob(){{
  const body={{
    topic:document.getElementById('topic').value,
    custom_script:document.getElementById('script').value||null,
    category:document.getElementById('cat').value||null,
    style:document.getElementById('style').value,
    voice:document.getElementById('voice').value,
    music_mood:document.getElementById('mood').value,
    target_duration_sec:Number(document.getElementById('dur').value||70)
  }};
  const r=await fetch('/api/jobs',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify(body)}});
  const d=await r.json();
  if(!r.ok){{alert(d.detail||'Failed');return;}}
  if(pollTimer)clearInterval(pollTimer);
  pollTimer=setInterval(()=>poll(d.job_id),1500);
  poll(d.job_id);
}}
async function poll(id){{
  const r=await fetch('/api/jobs/'+id);
  const d=await r.json();
  document.getElementById('status').innerText='Job '+id+' — Status: '+d.status;
  if(d.status==='completed'||d.status==='failed'){{
    clearInterval(pollTimer);
    document.getElementById('details').innerText=JSON.stringify(d,null,2);
    if(d.manifest){{
      document.getElementById('links').innerHTML=
        `<a href="/api/jobs/${{id}}/download">Download Final MP4</a> | `+
        `<a href="/api/jobs/${{id}}/storyboard" target="_blank">View Storyboard JSON</a> | `+
        `<a href="/api/jobs/${{id}}/qc" target="_blank">View QC Report</a>`;
      const frames=(d.manifest.preview_frames||[]).map((_,i)=>`<img src="/api/jobs/${{id}}/preview/${{i}}" />`).join('');
      document.getElementById('thumbs').innerHTML=frames;
    }}
  }}
}}
</script>
</body></html>"""


@app.post("/api/jobs")
def create_job(req: CreateReelRequest) -> dict[str, Any]:
    if not req.topic.strip():
        raise HTTPException(status_code=400, detail="Topic is required.")
    jid = f"ui_{uuid.uuid4().hex[:10]}"
    with _LOCK:
        _JOBS[jid] = {"job_id": jid, "status": "pending", "topic": req.topic}
    t = threading.Thread(target=_worker_run, args=(jid, req), daemon=True)
    t.start()
    return {"job_id": jid, "status": "pending"}


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str) -> dict[str, Any]:
    if job_id in _JOBS:
        return _JOBS[job_id]
    proj_file = OUTPUT_DIR / "Projects" / job_id / f"{job_id}_project.json"
    if proj_file.exists():
        return {"job_id": job_id, "status": "completed", "manifest": json.loads(proj_file.read_text(encoding="utf-8"))}
    raise HTTPException(status_code=404, detail="Job not found")


@app.get("/api/jobs/{job_id}/storyboard")
def get_storyboard(job_id: str) -> dict[str, Any]:
    sb = OUTPUT_DIR / "Projects" / job_id / f"{job_id}_storyboard.json"
    if not sb.exists():
        raise HTTPException(status_code=404, detail="Storyboard not found")
    return json.loads(sb.read_text(encoding="utf-8"))


@app.get("/api/jobs/{job_id}/qc")
def get_qc(job_id: str) -> dict[str, Any]:
    qc = OUTPUT_DIR / "Reports" / f"{job_id}_qc_report.json"
    if not qc.exists():
        raise HTTPException(status_code=404, detail="QC report not found")
    return json.loads(qc.read_text(encoding="utf-8"))


@app.get("/api/jobs/{job_id}/preview/{index}")
def get_preview_frame(job_id: str, index: int) -> FileResponse:
    frames = sorted((OUTPUT_DIR / "Preview" / f"{job_id}_qc_frames").glob("qc_frame_*.jpg"))
    if index < 0 or index >= len(frames):
        raise HTTPException(status_code=404, detail="Preview frame not found")
    return FileResponse(frames[index])


@app.get("/api/jobs/{job_id}/download")
def download_video(job_id: str) -> FileResponse:
    proj_file = OUTPUT_DIR / "Projects" / job_id / f"{job_id}_project.json"
    if proj_file.exists():
        mp4 = Path(json.loads(proj_file.read_text(encoding="utf-8"))["output_mp4"])
        if mp4.exists():
            return FileResponse(mp4, filename=mp4.name, media_type="video/mp4")
    raise HTTPException(status_code=404, detail="Final MP4 not found")
