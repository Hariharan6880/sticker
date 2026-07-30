"""
Background generation jobs for the sticker web app.

Generation is slow (~20-40s/image), so the API never blocks on it: an
endpoint starts a job here (a background thread), returns a job_id, and the
front end polls get_job() for progress. One thread per job is fine for this
local, single-user tool.

Each job runs the existing Phase 4 pipeline (run_single.run_single) once per
row, isolating per-row failures so one bad photo/generation doesn't stop the
rest — same contract the CLI batch runner will use.
"""

import os
import threading
import uuid

# Pipeline modules live alongside the backend now.
import run_single
import scene_fit_core

# job_id -> job dict. In-memory only; fine for a local single-user app.
_JOBS = {}
_LOCK = threading.Lock()


def _new_job(total):
    job_id = uuid.uuid4().hex[:12]
    with _LOCK:
        _JOBS[job_id] = {
            "id": job_id,
            "state": "running",          # running | done
            "total": total,
            "completed": 0,
            "items": [],                 # per-row result records
        }
    return job_id


def get_job(job_id):
    with _LOCK:
        job = _JOBS.get(job_id)
        return dict(job) if job else None


def _append_item(job_id, item):
    with _LOCK:
        job = _JOBS[job_id]
        job["items"].append(item)
        job["completed"] += 1


def _finish(job_id):
    with _LOCK:
        _JOBS[job_id]["state"] = "done"


def start_generation(rows, scene_path, output_dir, staging_dir,
                     framing, composition, prompt_extra,
                     prev_image_path=None, correction_note="",
                     skip_existing=False, style_ref_path=None,
                     theme=scene_fit_core.DEFAULT_THEME):
    """
    Start a background job that runs run_single for each row.

    `rows` is a list of dicts (raw CSV rows keyed by real headers); each
    already known to be valid (has asset_id + photo_url). Returns job_id.

    prev_image_path / correction_note are used by the single-row regenerate
    job to feed the model its previous attempt + what to fix; they are
    None/"" for normal sample/full jobs.

    skip_existing: when True, a row whose output PNG already exists is REUSED
    (recorded as an "ok" item with reused=True) instead of regenerated. Used
    by the full run so the already-generated samples aren't re-rolled.
    """
    job_id = _new_job(total=len(rows))

    def worker():
        for row in rows:
            # Pull asset_id/name for the result record even if generation fails.
            import schema
            r = schema.normalize_row(row)
            asset_id = r.get("asset_id", "?")
            name = r.get("name", "")

            # Reuse an already-generated sticker rather than regenerating it.
            existing = os.path.join(output_dir, f"{asset_id}.png")
            if skip_existing and asset_id != "?" and os.path.exists(existing):
                _append_item(job_id, {
                    "asset_id": asset_id,
                    "name": name,
                    "status": "ok",
                    "file": f"{asset_id}.png",
                    "reused": True,
                })
                continue

            try:
                out_path = run_single.run_single(
                    row, scene_path=scene_path, output_dir=output_dir,
                    staging_dir=staging_dir, framing=framing,
                    composition=composition, prompt_extra=prompt_extra,
                    prev_image_path=prev_image_path,
                    correction_note=correction_note,
                    style_ref_path=style_ref_path, theme=theme)
                _append_item(job_id, {
                    "asset_id": asset_id,
                    "name": name,
                    "status": "ok",
                    "file": os.path.basename(out_path),
                })
            except Exception as e:  # noqa: BLE001 — isolate per-row failures
                stage = getattr(e, "stage", "generate")
                _append_item(job_id, {
                    "asset_id": asset_id,
                    "name": name,
                    "status": "failed",
                    "stage": stage,
                    "error": str(e),
                })
        _finish(job_id)

    threading.Thread(target=worker, daemon=True).start()
    return job_id


def start_matrix_preview(photo_path, scene_path, output_dir, framing,
                         prompt_extra, combos):
    """Style explorer: generate ONE person across (theme, composition) combos,
    in-scene, saving previews/{theme}__{composition}.png. No style anchor —
    this is pure theme exploration. `combos` is a list of (theme, composition)
    tuples. Returns job_id; items are labelled by theme+composition."""
    os.makedirs(output_dir, exist_ok=True)
    job_id = _new_job(total=len(combos))

    def worker():
        for theme, composition in combos:
            fname = f"{theme}__{composition}.png"
            rec = {"theme": theme, "composition": composition,
                   "label": f"{theme} / {composition}"}
            try:
                img = scene_fit_core.generate_sticker_single_call(
                    scene_path, photo_path, framing=framing,
                    composition=composition, prompt_extra=prompt_extra,
                    theme=theme)
                out, meta = scene_fit_core.finalize_output(img, f"{theme}-{composition}")
                out.save(os.path.join(output_dir, fname), pnginfo=meta)
                _append_item(job_id, {**rec, "status": "ok", "file": fname})
            except Exception as e:  # noqa: BLE001 — isolate per-combo failures
                _append_item(job_id, {**rec, "status": "failed", "error": str(e)})
        _finish(job_id)

    threading.Thread(target=worker, daemon=True).start()
    return job_id
