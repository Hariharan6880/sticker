"""
Scene-fit sticker pipeline — Phase 4: Single-Person Orchestration.

Wires Phases 1–3 together for exactly one person, end to end:

    fetch photo (Phase 1) -> generate sticker (Phase 2)
        -> finalize to 450x450 + asset_id metadata (Phase 3) -> save PNG

Errors at any stage propagate as a PipelineStageError that names *which
stage* failed and *why* (per SPEC.md Phase 4), so a caller — and the
Phase 5 batch runner — can log the stage + asset_id without guessing.

This module reuses the validated building blocks directly; it adds no new
image logic of its own:
    - photo_fetch.fetch_one          (Phase 1)
    - scene_fit_core.generate_sticker_single_call  (Phase 2)
    - scene_fit_core.finalize_output (Phase 3)
"""

import argparse
import csv
import os
import sys

import photo_fetch
import scene_fit_core
import schema

# Sensible defaults rooted at the project (one level up from files/).
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_SCENE = os.path.join(_ROOT, "scene.png")
DEFAULT_OUTPUT_DIR = os.path.join(_ROOT, "output")
DEFAULT_STAGING_DIR = os.path.join(_ROOT, "staging")


class PipelineStageError(RuntimeError):
    """A failure in one pipeline stage for one person. Carries the stage
    name and asset_id so callers can report both without string-parsing."""

    def __init__(self, stage, asset_id, message):
        self.stage = stage
        self.asset_id = asset_id
        super().__init__(f"[{stage}] asset_id={asset_id!r}: {message}")


def run_single(row, scene_path=DEFAULT_SCENE, output_dir=DEFAULT_OUTPUT_DIR,
               staging_dir=DEFAULT_STAGING_DIR,
               framing=scene_fit_core.DEFAULT_FRAMING,
               composition=scene_fit_core.DEFAULT_COMPOSITION,
               prompt_extra="", prev_image_path=None, correction_note="",
               style_ref_path=None, theme=scene_fit_core.DEFAULT_THEME):
    """
    Run the full pipeline for one CSV row.

    Args:
        row: one CSV row. May be keyed by the real headers (Asset Code,
             Profile Photo, ...) — it's normalized through schema.py — or
             already-canonical keys.
        scene_path: path to the pre-made scene image.
        output_dir: where the final {asset_id}.png is written.
        staging_dir: where the fetched source photo is stored.
        framing: portrait | half | full (Phase 2 preset).
        composition: popout | contained (Phase 2 preset; default popout).
        prompt_extra: free-text styling instructions appended to the prompt
                      (e.g. the user's prompt from the front end).
        prev_image_path: optional previous attempt to fix (feedback re-roll).
        correction_note: what was wrong with the previous attempt.
        style_ref_path: optional approved sticker to match for batch style
                      consistency (see generate_sticker_single_call).

    Returns:
        Absolute path to the saved final PNG.

    Raises:
        PipelineStageError: names the failing stage ("input", "fetch",
        "generate", or "finalize") and the asset_id.
    """
    r = schema.normalize_row(row)
    asset_id = r.get("asset_id", "")
    url = r.get("photo_url", "")

    # --- input guard ---
    if not asset_id:
        raise PipelineStageError("input", asset_id or "?", "missing asset_id")
    if not url:
        raise PipelineStageError("input", asset_id, "missing photo_url")

    # --- Phase 1: fetch ---
    os.makedirs(staging_dir, exist_ok=True)
    dest_base = os.path.join(staging_dir, asset_id)
    ok, info = photo_fetch.fetch_one(url, dest_base)
    if not ok:
        raise PipelineStageError("fetch", asset_id, info["reason"])
    photo_path = info["path"]

    # --- Phase 2: generate ---
    try:
        img = scene_fit_core.generate_sticker_single_call(
            scene_path, photo_path, framing=framing, composition=composition,
            prompt_extra=prompt_extra, prev_image_path=prev_image_path,
            correction_note=correction_note, style_ref_path=style_ref_path,
            theme=theme)
    except Exception as e:
        raise PipelineStageError("generate", asset_id, f"{type(e).__name__}: {e}") from e

    # --- Phase 3: finalize + save ---
    try:
        os.makedirs(output_dir, exist_ok=True)
        out, meta = scene_fit_core.finalize_output(img, asset_id)
        out_path = os.path.join(output_dir, f"{asset_id}.png")
        out.save(out_path, pnginfo=meta)
    except Exception as e:
        raise PipelineStageError("finalize", asset_id, f"{type(e).__name__}: {e}") from e

    return os.path.abspath(out_path)


def find_row_by_asset_id(csv_path, asset_id):
    """Return the normalized CSV row whose asset_id matches, or None."""
    with open(csv_path, newline="", encoding="utf-8") as f:
        for raw in csv.DictReader(f):
            r = schema.normalize_row(raw)
            if r.get("asset_id") == asset_id:
                return raw  # return raw; run_single normalizes it again
    return None


def main():
    ap = argparse.ArgumentParser(description="Generate one sticker for one CSV row")
    ap.add_argument("csv_path", help="path to the pipeline CSV")
    ap.add_argument("asset_id", help="asset_id of the row to process")
    ap.add_argument("--scene", default=DEFAULT_SCENE)
    ap.add_argument("--out", default=DEFAULT_OUTPUT_DIR)
    ap.add_argument("--staging", default=DEFAULT_STAGING_DIR)
    ap.add_argument("--framing", default=scene_fit_core.DEFAULT_FRAMING,
                    choices=sorted(scene_fit_core.FRAMING_PRESETS))
    ap.add_argument("--composition", default=scene_fit_core.DEFAULT_COMPOSITION,
                    choices=sorted(scene_fit_core.COMPOSITION_PRESETS))
    ap.add_argument("--prompt", default="", help="extra styling instructions")
    args = ap.parse_args()

    row = find_row_by_asset_id(args.csv_path, args.asset_id)
    if row is None:
        print(f"asset_id {args.asset_id!r} not found in {args.csv_path}")
        sys.exit(1)

    try:
        out_path = run_single(row, scene_path=args.scene, output_dir=args.out,
                              staging_dir=args.staging, framing=args.framing,
                              composition=args.composition, prompt_extra=args.prompt)
    except PipelineStageError as e:
        print(f"FAILED at stage '{e.stage}': {e}")
        sys.exit(1)

    print(f"OK: {out_path}")


if __name__ == "__main__":
    main()
