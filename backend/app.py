"""
FastAPI backend for the sticker web app (local, single-user).

Wraps the existing Phase 0-4 pipeline behind HTTP so the React front end can
drive the wizard:

    upload CSV -> upload scene -> validate -> prompt -> sample 5 -> full run

State is kept per session (one wizard run = one session_id). Files live under
backend/work/<session_id>/. Generation runs as background jobs (jobs.py); the
UI polls /api/job/<job_id> for progress.
"""

import os
import shutil

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

# Pipeline modules now live alongside the backend (same package dir).
import jobs
import compose
import csv_validate
import photo_fetch
import schema
import scene_fit_core

WORK_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "work")
os.makedirs(WORK_DIR, exist_ok=True)

app = FastAPI(title="Scene-Fit Sticker Studio")

# React dev server runs on a different port -> allow it (local only).
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# session_id -> {csv, scene, validation}
_SESSIONS = {}


def _session_dir(session_id):
    return os.path.join(WORK_DIR, session_id)


def _require_session(session_id):
    sess = _SESSIONS.get(session_id)
    if not sess:
        raise HTTPException(404, f"Unknown session {session_id!r}")
    return sess


def _valid_rows(csv_path):
    """Rows (raw dicts) that have both asset_id and photo_url, in file order."""
    import csv as _csv
    out = []
    with open(csv_path, newline="", encoding="utf-8") as f:
        for raw in _csv.DictReader(f):
            r = schema.normalize_row(raw)
            if r.get("asset_id") and r.get("photo_url"):
                out.append(raw)
    return out


def _row_by_asset_id(csv_path, asset_id):
    for raw in _valid_rows(csv_path):
        if schema.normalize_row(raw).get("asset_id") == asset_id:
            return raw
    return None


@app.post("/api/upload/csv")
async def upload_csv(file: UploadFile = File(...)):
    """Create a session and store the uploaded CSV."""
    import uuid
    session_id = uuid.uuid4().hex[:12]
    sdir = _session_dir(session_id)
    os.makedirs(sdir, exist_ok=True)
    csv_path = os.path.join(sdir, "input.csv")
    with open(csv_path, "wb") as out:
        shutil.copyfileobj(file.file, out)
    _SESSIONS[session_id] = {
        "csv": csv_path, "scene": None, "textdecor": None, "reference": None,
        "validation": None,
    }
    return {"session_id": session_id, "filename": file.filename}


@app.post("/api/upload/scene")
async def upload_scene(session_id: str = Form(...), file: UploadFile = File(...)):
    """Store the scene image for a session."""
    sess = _require_session(session_id)
    ext = os.path.splitext(file.filename)[1].lower() or ".png"
    scene_path = os.path.join(_session_dir(session_id), f"scene{ext}")
    with open(scene_path, "wb") as out:
        shutil.copyfileobj(file.file, out)
    sess["scene"] = scene_path
    return {"session_id": session_id, "filename": file.filename}


@app.post("/api/upload/textdecor")
async def upload_textdecor(session_id: str = Form(...), file: UploadFile = File(...)):
    """Store an optional text-decor asset for a session. Stored only — not yet
    used by generation (its role is TBD)."""
    sess = _require_session(session_id)
    ext = os.path.splitext(file.filename)[1].lower() or ".png"
    path = os.path.join(_session_dir(session_id), f"textdecor{ext}")
    with open(path, "wb") as out:
        shutil.copyfileobj(file.file, out)
    sess["textdecor"] = path
    return {"session_id": session_id, "filename": file.filename}


@app.post("/api/upload/reference")
async def upload_reference(session_id: str = Form(...), file: UploadFile = File(...)):
    """Store an optional reference/exemplar sticker — the default style anchor
    used for samples + full + regenerate (a picked sample overrides it)."""
    sess = _require_session(session_id)
    ext = os.path.splitext(file.filename)[1].lower() or ".png"
    path = os.path.join(_session_dir(session_id), f"reference{ext}")
    with open(path, "wb") as out:
        shutil.copyfileobj(file.file, out)
    sess["reference"] = path
    return {"session_id": session_id, "filename": file.filename}


@app.post("/api/validate")
async def validate(session_id: str = Form(...)):
    """Run Phase 0 CSV validation and return the report."""
    sess = _require_session(session_id)
    report = csv_validate.validate_csv(sess["csv"])
    sess["validation"] = report
    report = dict(report)
    report["valid_row_count"] = len(_valid_rows(sess["csv"]))
    return report


@app.post("/api/generate/sample")
async def generate_sample(
    session_id: str = Form(...),
    prompt: str = Form(""),
    framing: str = Form(scene_fit_core.DEFAULT_FRAMING),
    composition: str = Form(scene_fit_core.DEFAULT_COMPOSITION),
    theme: str = Form(scene_fit_core.DEFAULT_THEME),
    count: int = Form(5),
):
    """Kick off a background job for the first `count` valid rows."""
    sess = _require_session(session_id)
    if not sess.get("scene"):
        raise HTTPException(400, "No scene uploaded for this session.")
    rows = _valid_rows(sess["csv"])[:count]
    if not rows:
        raise HTTPException(400, "No valid rows to generate.")
    # Samples always generate fresh, styled by the uploaded reference (if any).
    job_id = _start(sess, session_id, rows, prompt, framing, composition,
                    skip_existing=False, theme=theme,
                    style_ref_path=_anchor_ref(session_id, ""))
    return {"job_id": job_id, "count": len(rows)}


def _anchor_ref(session_id, style_asset_id, exclude_asset_id=None):
    """Resolve the style anchor image path by precedence:
    picked sample (output/{id}.png) > uploaded reference > None. A picked
    sample equal to `exclude_asset_id` is skipped (don't anchor a row to
    itself), falling back to the reference."""
    if style_asset_id and style_asset_id != exclude_asset_id:
        picked = os.path.join(_session_dir(session_id), "output", f"{style_asset_id}.png")
        if os.path.exists(picked):
            return picked
    sess = _SESSIONS.get(session_id) or {}
    ref = sess.get("reference")
    return ref if ref and os.path.exists(ref) else None


@app.post("/api/generate/full")
async def generate_full(
    session_id: str = Form(...),
    prompt: str = Form(""),
    framing: str = Form(scene_fit_core.DEFAULT_FRAMING),
    composition: str = Form(scene_fit_core.DEFAULT_COMPOSITION),
    theme: str = Form(scene_fit_core.DEFAULT_THEME),
    style_asset_id: str = Form(""),
):
    """Kick off a background job for ALL valid rows."""
    sess = _require_session(session_id)
    if not sess.get("scene"):
        raise HTTPException(400, "No scene uploaded for this session.")
    rows = _valid_rows(sess["csv"])
    if not rows:
        raise HTTPException(400, "No valid rows to generate.")
    # Full run reuses already-generated stickers (the samples), generating
    # only the rest — each matched to the style anchor (picked > reference).
    job_id = _start(sess, session_id, rows, prompt, framing, composition,
                    skip_existing=True, theme=theme,
                    style_ref_path=_anchor_ref(session_id, style_asset_id))
    return {"job_id": job_id, "count": len(rows)}


@app.post("/api/regenerate")
async def regenerate(
    session_id: str = Form(...),
    asset_id: str = Form(...),
    prompt: str = Form(""),
    framing: str = Form(scene_fit_core.DEFAULT_FRAMING),
    composition: str = Form(scene_fit_core.DEFAULT_COMPOSITION),
    theme: str = Form(scene_fit_core.DEFAULT_THEME),
    feedback: str = Form(""),
    style_asset_id: str = Form(""),
):
    """Regenerate ONE sticker, feeding the model its previous attempt + a
    correction note. Reuses the batch's original prompt/framing/composition,
    and the style anchor (never anchoring the row to itself)."""
    sess = _require_session(session_id)
    if not sess.get("scene"):
        raise HTTPException(400, "No scene uploaded for this session.")
    row = _row_by_asset_id(sess["csv"], asset_id)
    if row is None:
        raise HTTPException(404, f"asset_id {asset_id!r} not found.")
    if framing not in scene_fit_core.FRAMING_PRESETS:
        raise HTTPException(400, f"Bad framing {framing!r}")
    if composition not in scene_fit_core.COMPOSITION_PRESETS:
        raise HTTPException(400, f"Bad composition {composition!r}")

    sdir = _session_dir(session_id)
    prev = os.path.join(sdir, "output", f"{asset_id}.png")
    prev = prev if os.path.exists(prev) else None
    job_id = jobs.start_generation(
        rows=[row],
        scene_path=sess["scene"],
        output_dir=os.path.join(sdir, "output"),
        staging_dir=os.path.join(sdir, "staging"),
        framing=framing,
        composition=composition,
        prompt_extra=prompt,
        prev_image_path=prev,
        correction_note=feedback,
        style_ref_path=_anchor_ref(session_id, style_asset_id, exclude_asset_id=asset_id),
        theme=theme,
    )
    return {"job_id": job_id}


def _restyle_rows(csv_path, scope, anchor_asset_id, sample_count=5):
    """Rows to regenerate for a restyle: the sample set (first N) or all valid
    rows, EXCLUDING the anchor's own row."""
    rows = _valid_rows(csv_path)
    if scope == "samples":
        rows = rows[:sample_count]
    return [r for r in rows
            if schema.normalize_row(r).get("asset_id") != anchor_asset_id]


@app.post("/api/restyle")
async def restyle(
    session_id: str = Form(...),
    style_asset_id: str = Form(...),
    scope: str = Form("samples"),   # "samples" | "all"
    prompt: str = Form(""),
    framing: str = Form(scene_fit_core.DEFAULT_FRAMING),
    composition: str = Form(scene_fit_core.DEFAULT_COMPOSITION),
    theme: str = Form(scene_fit_core.DEFAULT_THEME),
):
    """Regenerate a set of rows to MATCH the chosen anchor (force, no reuse).
    scope='samples' restyles the first 5; 'all' restyles the whole batch. The
    anchor's own row is never touched."""
    sess = _require_session(session_id)
    if scope not in ("samples", "all"):
        raise HTTPException(400, f"Bad scope {scope!r}")
    style_ref = _anchor_ref(session_id, style_asset_id)
    if not style_ref:
        raise HTTPException(400, "Style anchor not found / not generated yet.")
    rows = _restyle_rows(sess["csv"], scope, style_asset_id)
    if not rows:
        return {"job_id": None, "asset_ids": []}
    job_id = _start(sess, session_id, rows, prompt, framing, composition,
                    skip_existing=False, theme=theme, style_ref_path=style_ref)
    asset_ids = [schema.normalize_row(r)["asset_id"] for r in rows]
    return {"job_id": job_id, "asset_ids": asset_ids}


def _start(sess, session_id, rows, prompt, framing, composition,
           skip_existing=False, style_ref_path=None,
           theme=scene_fit_core.DEFAULT_THEME):
    if framing not in scene_fit_core.FRAMING_PRESETS:
        raise HTTPException(400, f"Bad framing {framing!r}")
    if composition not in scene_fit_core.COMPOSITION_PRESETS:
        raise HTTPException(400, f"Bad composition {composition!r}")
    sdir = _session_dir(session_id)
    return jobs.start_generation(
        rows=rows,
        scene_path=sess["scene"],
        output_dir=os.path.join(sdir, "output"),
        staging_dir=os.path.join(sdir, "staging"),
        framing=framing,
        composition=composition,
        prompt_extra=prompt,
        skip_existing=skip_existing,
        theme=theme,
        style_ref_path=style_ref_path,
    )


@app.post("/api/preview/matrix")
async def preview_matrix(
    session_id: str = Form(...),
    prompt: str = Form(""),
    framing: str = Form(scene_fit_core.DEFAULT_FRAMING),
    themes: str = Form(""),         # comma-separated
    compositions: str = Form(""),   # comma-separated
):
    """Style explorer: generate the theme x composition matrix in-scene for the
    FIRST valid person, so the user can pick a look before committing."""
    sess = _require_session(session_id)
    if not sess.get("scene"):
        raise HTTPException(400, "No scene uploaded for this session.")
    rows = _valid_rows(sess["csv"])
    if not rows:
        raise HTTPException(400, "No valid rows.")

    theme_list = [t for t in (themes.split(",") if themes else []) if t] \
        or [scene_fit_core.DEFAULT_THEME]
    comp_list = [c for c in (compositions.split(",") if compositions else []) if c] \
        or [scene_fit_core.DEFAULT_COMPOSITION]
    for t in theme_list:
        if t not in scene_fit_core.THEME_PRESETS:
            raise HTTPException(400, f"Bad theme {t!r}")
    for c in comp_list:
        if c not in scene_fit_core.COMPOSITION_PRESETS:
            raise HTTPException(400, f"Bad composition {c!r}")
    combos = [(t, c) for t in theme_list for c in comp_list]

    # Stage the first valid person's photo locally for the previews.
    first = schema.normalize_row(rows[0])
    sdir = _session_dir(session_id)
    staging_dir = os.path.join(sdir, "staging")
    os.makedirs(staging_dir, exist_ok=True)
    ok, info = photo_fetch.fetch_one(
        first["photo_url"], os.path.join(staging_dir, first["asset_id"]))
    if not ok:
        raise HTTPException(400, f"Could not fetch preview photo: {info.get('reason')}")

    job_id = jobs.start_matrix_preview(
        photo_path=info["path"],
        scene_path=sess["scene"],
        output_dir=os.path.join(sdir, "previews"),
        framing=framing,
        prompt_extra=prompt,
        combos=combos,
    )
    return {"job_id": job_id, "count": len(combos),
            "person": first.get("name") or first.get("asset_id")}


@app.get("/api/preview/{session_id}/{filename}")
async def get_preview(session_id: str, filename: str):
    """Serve a style-explorer preview PNG."""
    _require_session(session_id)
    path = os.path.join(_session_dir(session_id), "previews", os.path.basename(filename))
    if not os.path.exists(path):
        raise HTTPException(404, "Preview not found")
    return FileResponse(path, media_type="image/png")


@app.get("/api/job/{job_id}")
async def job_status(job_id: str):
    job = jobs.get_job(job_id)
    if not job:
        raise HTTPException(404, f"Unknown job {job_id!r}")
    return job


@app.get("/api/image/{session_id}/{filename}")
async def get_image(session_id: str, filename: str):
    """Serve a generated PNG (transparent die-cut sticker)."""
    _require_session(session_id)
    # basename guard against path traversal
    path = os.path.join(_session_dir(session_id), "output", os.path.basename(filename))
    if not os.path.exists(path):
        raise HTTPException(404, "Image not found")
    return FileResponse(path, media_type="image/png")


@app.get("/api/download/{session_id}")
async def download_all(session_id: str):
    """Zip the session's generated PNGs and return the archive."""
    _require_session(session_id)
    out_dir = os.path.join(_session_dir(session_id), "output")
    pngs = [f for f in os.listdir(out_dir) if f.endswith(".png")] if os.path.isdir(out_dir) else []
    if not pngs:
        raise HTTPException(404, "No generated stickers to download yet.")

    import io
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in pngs:
            zf.write(os.path.join(out_dir, name), arcname=name)
    buf.seek(0)
    from fastapi.responses import StreamingResponse
    return StreamingResponse(
        buf, media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="stickers_{session_id}.zip"'},
    )


@app.get("/api/textdecor/{session_id}")
async def get_textdecor(session_id: str):
    """Serve the session's uploaded text-decor image (for the canvas layer)."""
    sess = _require_session(session_id)
    path = sess.get("textdecor")
    if not path or not os.path.exists(path):
        raise HTTPException(404, "No text decor uploaded.")
    return FileResponse(path)


@app.post("/api/batch/save")
async def batch_save(
    session_id: str = Form(...),
    batch_name: str = Form(...),
    x: float = Form(0.0),
    y: float = Form(0.0),
    w: float = Form(0.0),
):
    """Composite the decor onto every ready sticker at the shared bottom-left
    layout and save them under work/<session>/batches/<batch_name>/.

    If no decor was uploaded (or w<=0), the stickers are copied unchanged.
    """
    sess = _require_session(session_id)
    out_dir = os.path.join(_session_dir(session_id), "output")
    pngs = [f for f in os.listdir(out_dir) if f.endswith(".png")] if os.path.isdir(out_dir) else []
    if not pngs:
        raise HTTPException(400, "No generated stickers to save yet.")

    safe_batch = "".join(c for c in batch_name if c.isalnum() or c in ("-", "_", " ")).strip()
    if not safe_batch:
        raise HTTPException(400, "Invalid batch name.")
    batch_dir = os.path.join(_session_dir(session_id), "batches", safe_batch)
    os.makedirs(batch_dir, exist_ok=True)

    decor = sess.get("textdecor")
    use_decor = bool(decor and os.path.exists(decor) and w > 0)
    for name in pngs:
        src = os.path.join(out_dir, name)
        dst = os.path.join(batch_dir, name)
        if use_decor:
            composed = compose.overlay_decor(src, decor, x, y, w)
            composed.save(dst)
        else:
            shutil.copyfile(src, dst)

    return {"batch": safe_batch, "count": len(pngs), "decor": use_decor}


@app.get("/api/batch/{session_id}/{batch_name}/download")
async def batch_download(session_id: str, batch_name: str):
    """Zip a saved batch's composited PNGs."""
    _require_session(session_id)
    batch_dir = os.path.join(_session_dir(session_id), "batches", os.path.basename(batch_name))
    pngs = [f for f in os.listdir(batch_dir) if f.endswith(".png")] if os.path.isdir(batch_dir) else []
    if not pngs:
        raise HTTPException(404, "Batch not found or empty.")

    import io
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in pngs:
            zf.write(os.path.join(batch_dir, name), arcname=name)
    buf.seek(0)
    from fastapi.responses import StreamingResponse
    return StreamingResponse(
        buf, media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{os.path.basename(batch_name)}.zip"'},
    )


@app.get("/api/health")
async def health():
    return {"ok": True}
