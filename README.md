# Scene-Fit Sticker Studio

Local web app over the scene-fit sticker pipeline. Upload a contacts CSV and
a scene image, describe how the stickers should look, preview 5 samples, then
generate the whole batch and download them.

## Layout

- `backend/` — FastAPI service + the pipeline modules it wraps:
  - `app.py` (HTTP API), `jobs.py` (background generation jobs),
    `compose.py` (decor overlay).
  - Pipeline: `schema.py`, `csv_validate.py`, `photo_fetch.py`,
    `config.py` (Vertex client), `scene_fit_core.py` (generation + die-cut +
    finalize), `run_single.py` (one-person orchestration).
  - `work/` — per-session runtime data (uploads, generated stickers, batches).
- `files/` — project docs only: `SPEC.md`, `PROGRESS.md`,
  `DEFERRED_ISSUES.md`.
- `frontend/` — React (Vite) + shadcn/ui app.

The pipeline: CSV validation → photo staging → Vertex `gemini-3-pro-image`
generation (all-LLM, pop-out + chroma die-cut) → finalize to a transparent
450×450 PNG with `asset_id` metadata.

## Prerequisites

- Python deps used by the pipeline + `fastapi`, `uvicorn`, `python-multipart`.
- Node 18+ for the front end.
- A `.env` at the project root with Vertex AI credentials
  (`GOOGLE_GENAI_USE_VERTEXAI`, `STICKER_IMAGE_MODEL`,
  `STICKER_IMAGE_LOCATION`, `GOOGLE_APPLICATION_CREDENTIALS_B64`).

## Run (two terminals)

**Backend** (port 8000):

```bash
cd backend
python -m uvicorn app:app --port 8000 --reload
```

**Front end** (port 5173, proxies `/api` → backend):

```bash
cd frontend
npm install      # first time only
npm run dev
```

Open http://localhost:5173.

## Flow

1. Upload the contacts CSV (columns: `Asset Code, Name, Profile Photo`).
2. Upload the scene image.
3. Validation runs automatically (bad rows are flagged and skipped).
4. Enter a prompt, pick framing (portrait/half/full) and composition
   (pop-out/contained).
5. Generate 5 samples; review them.
6. Accept → full generation over every valid row → **Download all (ZIP)** or
   click any sticker to save it.
