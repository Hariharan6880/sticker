# Progress

Read this before writing any code. It reflects the phase plan in
`SPEC.md`. Don't start a phase marked "not started" until the phase
before it is marked "validated."

> **Deferred issues:** quality/fidelity/feature items intentionally parked
> until the pipeline is complete are tracked in `DEFERRED_ISSUES.md`. We
> finish Phases 0–5 first, then sweep that list. Architecture stays
> all-LLM by deliberate choice (hybrid composite was tried before and
> rejected) — don't "fix" quality by switching to compositing.

| Phase | File(s)              | Status               | Notes |
|-------|-----------------------|-----------------------|-------|
| 0 — CSV Validation         | `csv_validate.py`  | **Done — validated** | Tested against synthetic CSVs covering: missing asset_id, duplicate asset_id, malformed URL, missing URL, empty text, and a clean pass case. All planted issues caught correctly, clean case passes. Now maps real CSV headers via `schema.py` (see note below). |
| 1 — Photo Staging          | `photo_fetch.py`   | **Done — validated** | Validated against real `test_sample.csv` (14/15 staged, PIL-verified valid images; row RECP-DELIRTVJ00005 correctly failed as "missing photo_url"). Failure modes proven via local mock server: non-image content-type, real 404, oversize (mid-stream cap). One bad row never halts the batch. Writes `manifest.json`. |
| 2 — Single-Call Generation | `scene_fit_core.py` (generation half) | **Done — validated** | Ran against real Vertex AI `gemini-3-pro-image` (project `sam-babu-gemini-21141`). Manual review pass over 6 people spanning skin tones (Harsha, Tushar, Milan, Angela, Meghan, Klaus) via `phase2_review.py` → `phase2_out/`. 6/6 usable: identity + outfit preserved, glasses preserved, style match good. Skin tone preserved across the tonal range (only Tushar a minor lift — no systemic drift; the flagged risk did not materialize). Now uses explicit 2K/1:1 image config, `person_generation=ALLOW_ADULT`, framing presets (portrait/half/full), and loud no-image error handling. |
| 3 — Finalize/Post-process  | `scene_fit_core.py` (finalize half)   | **Done — validated** | Smoke-tested: pads/resizes to 450×450, `asset_id` metadata read back correctly. |
| 4 — Single-Person Orchestration | `run_single.py` | **Done — validated** | Wires fetch→generate→finalize→save for one row. Validated on 2 real rows (Paul, Rebecca): both output exactly 450×450, square, RGBA, with `asset_id` read back correctly from PNG metadata. Per-stage errors propagate as `PipelineStageError` naming the stage — confirmed on RECP-DELIRTVJ00005 (fails at 'input': missing photo_url, no API call). |
| 5 — Batch Runner           | `run_batch.py`      | Not started | Blocked on Phase 4. |

## Schema note (added during Phase 1)

Real exported CSVs (e.g. `test_sample.csv`) use human-friendly headers
`Asset Code, Name, Profile Photo` — NOT the canonical `asset_id,
photo_url, text` from SPEC.md. A shared `schema.py` now maps real headers
to canonical field names; `csv_validate.py` and `photo_fetch.py` both go
through it. Consequences:
- The `text`/address column is not present in current CSVs — deferred,
  to be added later (add its real header to `schema.py:HEADER_MAP`).
- A new `Name` column (not in SPEC.md) is carried through to the manifest
  for traceability. It never enters image generation.

## Composition / pop-out note (added after Phase 4)

Per product requirement, generation now defaults to **`composition="popout"`**
— the person is enlarged and bursts out of the card in a 3D break-the-frame
effect. `"contained"` (the original inside-the-card behavior) is still
available. `composition` is a preset like `framing`, exposed on
`generate_sticker_single_call`, `run_single`, and both CLIs
(`--composition`). Validated visually on Harsha (deep tone) + Meghan (fair):
pop-out effect, facial identity, and skin tone all hold.

**Die-cut / transparency — RESOLVED (chroma-key + post-process).** Goal is a
transparent die-cut sticker with a white border tracing the whole silhouette
(card + popped-out person as one shape), per `sample.png`. Approach:
- Generation now tells the model to paint everything OUTSIDE the sticker a
  flat green, RGB (0,177,64) — `CHROMA_RGB` / `_CHROMA_INSTRUCTION` in
  `scene_fit_core.py`. Green is absent from the scene; the scene's own green
  "+42%" arrows are interior and survive.
- `scene_fit_core.make_die_cut()` keys out ONLY border-connected green
  (protects interior green), keeps the largest silhouette, erodes a hair to
  defringe, then dilates + fills white for the die-cut border.
- `finalize_output(..., die_cut=True)` runs it before pad/resize/metadata.
Validated end-to-end on Harsha + Angela: 450×450, square, transparent
corners, clean unified white border, `asset_id` metadata intact.

**Color-lock + stronger pop-out — addressed via prompt.** Two issues showed
up on the first die-cut run and were fixed by tuning the prompt in
`scene_fit_core.py`:
- *Color drift* (Angela's brown hair came out purple): unacceptable by
  default. `_BASE_PROMPT` now says to match only the scene's illustration
  TECHNIQUE, never its colors, and to reproduce the person's real hair/eye/
  skin colors exactly with no recolor/tint toward the scene palette. Palette
  changes only happen if explicitly requested via `prompt_extra`.
- *Timid pop-out* (only the head cleared the card, body stayed inside):
  `COMPOSITION_PRESETS["popout"]` now makes the person the dominant
  foreground — bigger than the card, in front of it, spilling past its left/
  right/bottom edges. `_CHROMA_INSTRUCTION` keeps a small green margin so the
  enlarged sticker still has a keyable border.
Re-validated on Angela + Harsha: natural colors preserved, person bursts out
prominently, clean die-cut. Still non-deterministic per SPEC — an occasional
bad roll is a "regenerate that one" case.

## Auth / config note (added during Phase 2)

Generation runs on **Vertex AI** (not the direct Gemini API key path).
`config.py` loads `.env`, decodes the base64 service-account credential
**in memory** (never written to disk), and builds a Vertex `genai.Client`.
Relevant `.env` keys: `GOOGLE_GENAI_USE_VERTEXAI=1`,
`STICKER_IMAGE_MODEL=gemini-3-pro-image`, `STICKER_IMAGE_LOCATION=global`,
`GOOGLE_APPLICATION_CREDENTIALS_B64=<b64 service account>`.
(`phase2_review.py`, the throwaway Phase 2 validation harness, has since
been deleted; Phase 4/5 are the real runners.)

## Current focus

**Phase 5 — Batch Runner.** Build `run_batch.py`: iterate every row of the
validated CSV through `run_single.run_single()`, with per-row try/except so
one failure (bad photo, generation error, safety block) never stops the
batch. Produce a run report — success/failure counts, and for each failure
the `asset_id` + reason (the `PipelineStageError` from Phase 4 already
carries stage + reason). Regeneration of a flagged bad result is a manual
re-run of that one asset_id, not an automatic retry loop. See SPEC.md
Phase 5 for the Definition of Done and validation gate. This is the last
phase.
