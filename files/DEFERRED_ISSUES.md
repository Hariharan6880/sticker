# Deferred Issues — revisit after the pipeline is complete

Running list of everything intentionally parked while we finish the core
pipeline (Phases 0–5). **Nothing here is abandoned** — the plan is to
complete the pipeline first, then work through this list. Add to it as new
things get deferred; check items off when addressed.

Architecture note: we are **deliberately staying all-LLM** (one call
redraws the whole scene per person). The hybrid composite (crisp real
dashboard + cut-out person) was already tried previously and rejected due
to its own complications — so "just composite it" is NOT the fix for the
quality items below. Any fix must live within the all-LLM approach.

---

## A. Image quality

1. **Soft / re-rendered dashboard text.** The LLM redraws the entire
   dashboard (text, charts, numbers) for every person, so text is slightly
   soft vs the Canva vector original and can vary or misspell run-to-run.
   The 2K generation is acceptable; softness is inherent to re-rendering.
   Accepted for now because output is a **physical 1.5in sticker @ 300 DPI
   (450px)** — on-screen zoom "breaking pixels" is expected at that print
   size, not a print defect.
2. **450px output is small for on-screen/digital use.** Correct for 1.5in
   print. If a digital/large display use ever appears, keep a hi-res master
   (e.g. 2048px) and derive 450px from it.
3. **Batch API pricing (~50% discount).** SPEC flags this as worth checking
   for a batch CSV workload. Cost optimization, not yet evaluated.

## B. Sticker fidelity vs sample.png

4. **Bottom die-cut around the person.** In `sample.png` the person's torso
   reaches the bottom and the white die-cut curves around the *body*. Ours
   is a contained portrait bust, so the card forms the bottom edge and the
   person's lower body has no die-cut. Fix: person should overflow the
   bottom too (half-body framing + larger/lower scale) so their torso forms
   the bottom edge.
5. **Chroma-key edge fringe.** A faint green fringe can remain at the
   silhouette edge after keying; mitigated with erosion, but could be
   refined (defringe / feather the alpha) for a cleaner white border.
6. **Scale varies person-to-person.** No cross-person consistency is
   required (per SPEC), so acceptable — but if tighter, uniform scale is
   wanted later, it's a prompt/scale tweak.

## C. Features to add later

7. **Person style parameter (realistic vs cartoon).** Currently cartoon
   only. Introduce selectable styles (incl. photorealistic like sample.png)
   AFTER the pipeline is complete — extends the existing preset pattern
   (`framing`, `composition` → add `style`).
8. **Brand elements.** `sample.png` includes a branded mug in hand and a
   `delightloop.com` logo badge (bottom-right). Deferred to a branding pass.
9. **Prop / action support (e.g. holding a coffee cup).** Feasible via the
   prompt (model invents arms/props even from a headshot); needs half/full
   framing so hands show, and possibly a prop reference image for a specific
   branded item. Deferred with the branding work.
10. **Per-person prompt controls.** `framing` / `composition` / future
    `style` / `prop` are per-run today. Could become per-person / CSV-driven
    (a column per control) if different recipients need different treatments.

## D. Data / schema

11. **`text` / address column.** Not in the current CSVs. When it arrives,
    add its real header to `schema.py:HEADER_MAP`. Never enters generation;
    handled downstream (labeling/packaging), which is out of scope per SPEC.

## E. Housekeeping

12. **`phase2_review.py` — removed.** The throwaway Phase 2 review harness
    has been deleted (Phase 4/5 are the real runners). Kept here for history.
13. **Color-drift non-determinism.** Mitigated via prompt color-lock, but
    generation is non-deterministic — an occasional bad roll is a
    "regenerate that one" case (per SPEC's no-correction-path decision), not
    a guaranteed-zero situation.
14. **Intermittent `IMAGE_SAFETY` blocks.** The model's safety filter
    occasionally refuses a person (non-deterministic — same person can
    succeed on retry). Surfaced as a per-row failure; remedy is regenerate.

## F. Production infrastructure (post-demo)

The web app is demo-level. Before a real deployment, replace the demo
scaffolding:
15. **Job queue → Redis.** Currently an in-process threading worker + in-
    memory job store. Move to a Redis-backed queue for durability / multi-
    worker / multi-user.
16. **Persistence → Postgres.** Sessions, batches, and job state are in
    memory + local disk (`backend/work/<session>/...`, batches under a simple
    name). Move to Postgres (+ object storage) for real persistence.
17. **Packaging → Docker.** Containerize backend + front end for deployment.
18. **Per-person name text on the decor.** The text decor is a single shared
    overlay for now. Later: render each person's name onto it (code-drawn,
    like the reference project) once the CSV name/text handling is decided.
19. **Decor rotation.** Playground supports move + scale only; add rotation
    if needed.
