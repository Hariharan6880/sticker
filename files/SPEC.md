# Scene-Fit Sticker Pipeline — Spec

Standalone project. This document is self-contained — it does not assume
knowledge of, or compatibility with, any other pipeline or codebase.

## Goal

Given:
1. A CSV of people: `asset_id, photo_url, text`
2. A pre-made "scene" image (background/design, created once, reused
   across the whole batch)

Produce one finished sticker PNG per person: the person composited into
the scene, in the scene's art style, saved at spec size with `asset_id`
embedded as metadata.

## Architecture

**One LLM call per person.** The scene image and the person's photo are
passed together into a single multimodal call that generates the finished,
composed sticker directly — no separate background/person/text generation
stages, and no programmatic compositing step. The model produces the
final flattened image itself.

## Confirmed decisions

- **Model:** Gemini 3 Pro Image (`gemini-3-pro-image`, "Nano Banana Pro"),
  via the multimodal re-edit pattern — scene image + person's photo + text
  instructions passed together in one `generate_content` call. No masks,
  no dedicated edit endpoint.
- **Cost is not a constraint.** Current pricing is roughly $0.134/image at
  2K resolution, ~$0.24/image at 4K. Batch API pricing (~50% discount) may
  apply since this is a batch CSV workload — worth checking against actual
  usage pattern, but not a blocker.
- **Identity anchor mechanism:** the person's photo is passed as a real
  reference image (not just described in text) — this is the primary
  mechanism relied on for facial identity preservation.
- **Skin-tone preservation is an open risk to test for, not an assumed
  solved problem.** Ambient scene color/lighting can bias how a model
  renders a person's skin tone. The generation prompt explicitly instructs
  the model to preserve the reference photo's exact skin tone as
  reinforcement, but this is prompt-level insurance, not a verified fix —
  check for it specifically during Phase 2 testing (see below), not just
  overall sticker quality.
- **No text/name/address in the generated image.** The CSV's `text` field
  is an address. It never enters the image-generation prompt or output.
  What eventually happens with the address (labeling, packaging, etc.) is
  a separate, undesigned concern — out of scope for this pipeline.
- **No cross-person consistency requirement.** Each sticker goes to one
  individual recipient and is never viewed alongside anyone else's. Minor
  variation in incidental scene details between different people's
  stickers (background text, decorative elements, etc.) is acceptable —
  not a defect.
- **No correction/editing path after generation.** There is no separable
  "person layer" once the model produces the flattened image, so there's
  nothing to programmatically fix (no re-crop, no re-composite). The only
  remedy for a bad individual result is a full regeneration, which is
  non-deterministic — a re-roll might trade one problem for another. This
  is accepted: given no cross-person consistency requirement, an
  occasional bad result is a per-person "regenerate this one" cost, not a
  batch-wide problem.
- **Photo handling:** the generation step needs a local file path for the
  person's photo, not a URL. `photo_url` from the CSV must be downloaded
  to local storage first.
- **Output spec:** 1:1 square, 450px (1.5in @ 300 DPI). `asset_id`
  embedded as PNG metadata (`tEXt` chunk), never rendered visibly in the
  artwork. Output is padded to square, never cropped or distorted.

## CSV schema

```
asset_id, photo_url, text
```
- `asset_id`: external, opaque identifier. Must be present and unique.
- `photo_url`: source photo URL for the person.
- `text`: the person's address. Never enters generation; stored/handled
  separately, downstream use TBD.

## Working method

Build and validate in phases, in order. Each phase has its own file(s),
its own Definition of Done, and a validation gate that must pass before
moving to the next phase. Don't start a phase until the previous one is
validated. `PROGRESS.md` tracks which phase is currently active/done —
check it first in any new session before writing code.

---

## Phase 0 — CSV Validation

**Goal:** catch a broken input file before anything touches the network
or the model.

**Checks:**
- `asset_id`: present on every row, unique across the file (hard error).
- `photo_url`: present, syntactically valid `http(s)` URL (hard error).
  Does *not* fetch the URL — reachability is Phase 1's problem.
- `text`: present (warning only — no format to validate; it's a free-text
  address).

**File:** `csv_validate.py`

**Definition of Done:** running it against a CSV with deliberately broken
rows (missing asset_id, duplicate asset_id, malformed URL, missing URL,
empty text) correctly flags every planted issue and nothing else; running
it against a clean CSV passes with no errors.

**Validation gate:** synthetic test CSVs, both broken and clean, reviewed
row-by-row against expected output.

---

## Phase 1 — Photo Staging

**Goal:** turn each row's `photo_url` into a local file the generation
step can use, without letting one bad URL take down the whole batch.

**Behavior:**
- Download each `photo_url` to a local staging directory, named by
  `asset_id`.
- Handle failure modes per-row without halting the batch: timeout,
  non-2xx status, non-image `Content-Type`, oversized file.
- Produce a manifest mapping `asset_id -> local path` for successes and
  `asset_id -> failure reason` for failures.

**File:** `photo_fetch.py`

**Definition of Done:** given a Phase-0-validated CSV with a mix of valid
and deliberately broken URLs (404, wrong content-type, unreachable host),
the manifest correctly separates successes from failures with accurate
reasons, and one bad row does not stop the others from being fetched.

**Validation gate:** run against a handful of real URLs (mix of
valid/invalid), inspect the manifest and the staged files by hand.

---

## Phase 2 — Single-Call Generation

**Goal:** confirm the actual model call produces usable stickers, not
just that the code runs.

**Behavior:** one function, given a scene image path and a local person
photo path, calls Gemini 3 Pro Image and returns the generated image.
Raises a clear error if the response contains no image (e.g. safety
filter block).

**File:** `scene_fit_core.py` (generation half)

**Definition of Done:** the function runs against the real API and
returns a usable image for a real scene + real photo pair, and fails
loudly (not silently) when the API returns no image.

**Validation gate:** this one is manual, not automatable. Generate
individual stickers for 5–8 real people. Evaluate each **on its own
merits only** — no cross-comparison between people (see "no cross-person
consistency requirement" above). For each:
- Is the person properly integrated into the scene (placement, scale,
  lighting/style match)?
- Is facial identity preserved?
- Is skin tone preserved (the specific risk flagged above — look for it
  explicitly, don't just eyeball general quality)?
- Is it a usable, finished-looking sticker?

If most come out usable and occasional misses are acceptable as
"regenerate that one," the approach is validated and Phase 2 is done.

---

## Phase 3 — Finalize / Post-process

**Goal:** turn whatever image comes out of Phase 2 into the exact output
spec.

**Behavior:**
- Pad to square (never crop/distort), resize to 450×450.
- Embed `asset_id` as invisible PNG metadata.

**File:** `scene_fit_core.py` (finalize half)

**Definition of Done:** output image is exactly 450×450, square,
undistorted, and reading the PNG's metadata back yields the correct
`asset_id`.

**Validation gate:** smoke test against a reference image — pad/resize
result inspected visually, metadata read back and checked against the
input `asset_id`.

---

## Phase 4 — Single-Person Orchestration

**Goal:** wire Phases 1–3 together for exactly one person, end to end.

**Behavior:** given one CSV row: fetch the photo → generate the sticker →
finalize it → save the final PNG, named by `asset_id`. Errors at any
stage propagate clearly (which stage failed, and why).

**File:** `run_single.py`

**Definition of Done:** given one real row from the CSV, produces one
correctly named, correctly sized, correctly metadata-tagged PNG file.

**Validation gate:** run for 2–3 real rows. Open each output file, confirm
size/squareness, and read the embedded `asset_id` back out to confirm it
matches the input row.

---

## Phase 5 — Batch Runner

**Goal:** run the whole CSV through the Phase 4 pipeline without one bad
row taking down the batch, and produce a report of what happened.

**Behavior:**
- Iterate every row in the validated CSV through the Phase 4 pipeline.
- Per-row try/except: one failure (bad photo, generation error, etc.)
  does not stop the rest of the batch.
- Produce a run report: counts of success/failure, and for each failure,
  the `asset_id` and the reason.
- Regeneration of a flagged bad result is a manual re-run of that one
  `asset_id` (per the "no correction path" decision above) — not an
  automatic retry loop guessing at what went wrong.

**File:** `run_batch.py`

**Definition of Done:** a full run over the confirmed 5–8 person test set
produces an output directory of PNGs plus a report file, and the report's
counts match what actually landed in the output directory.

**Validation gate:** run end-to-end on the test set, review the report
and the output directory together.

---

## Explicitly deferred (not part of this build)

- Any workflow for what happens with the `text`/address field downstream
  of this pipeline (labeling, packaging, etc.).
- Any automatic "detect and retry" logic for bad generations — the plan
  is manual review + manual re-run of that one `asset_id`, per the
  no-correction-path decision.
