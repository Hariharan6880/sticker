"""
Scene-fit sticker pipeline — runtime config & Gemini/Vertex client.

Centralizes how the pipeline talks to the model, so scene_fit_core.py (and
later the orchestration/batch phases) don't each re-implement auth.

This deployment uses **Vertex AI** (not the direct Gemini API key path).
Credentials come from a base64-encoded service-account JSON in .env, under
GOOGLE_APPLICATION_CREDENTIALS_B64. We decode it *in memory* and build
google-auth credentials from it — the service-account JSON is never written
to disk here.

Relevant .env keys:
    GOOGLE_GENAI_USE_VERTEXAI=1                 # use the Vertex backend
    STICKER_IMAGE_MODEL=gemini-3-pro-image      # model id
    STICKER_IMAGE_LOCATION=global               # Vertex location
    GOOGLE_APPLICATION_CREDENTIALS_B64=<b64>    # service-account JSON, base64
    # STICKER_BUCKET=...                        # (optional, unused for now)
"""

import base64
import binascii
import json
import os

from dotenv import load_dotenv

# Load .env from the project root (one level up from this files/ dir),
# falling back to the process's default search if that isn't found.
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_DOTENV_PATH = os.path.join(_PROJECT_ROOT, ".env")
load_dotenv(_DOTENV_PATH if os.path.exists(_DOTENV_PATH) else None)

# Scope required for Vertex AI generate calls.
_SCOPES = ["https://www.googleapis.com/auth/cloud-platform"]


def get_model():
    """Model id for image generation (from .env, with a sane default)."""
    return os.getenv("STICKER_IMAGE_MODEL", "gemini-3-pro-image")


def get_location():
    """Vertex AI location (from .env, defaults to 'global')."""
    return os.getenv("STICKER_IMAGE_LOCATION", "global")


def _load_service_account_info():
    """Decode the base64 service-account JSON from .env into a dict.

    Raises a clear RuntimeError if the var is missing or not valid
    base64-encoded JSON — better to fail loudly at startup than to hand a
    broken credential to the API and get a cryptic auth error later."""
    raw = os.getenv("GOOGLE_APPLICATION_CREDENTIALS_B64", "").strip().strip('"').strip("'")
    if not raw:
        raise RuntimeError(
            "GOOGLE_APPLICATION_CREDENTIALS_B64 is not set in .env — cannot "
            "authenticate to Vertex AI."
        )
    try:
        decoded = base64.b64decode(raw)
    except (binascii.Error, ValueError) as e:
        raise RuntimeError(f"GOOGLE_APPLICATION_CREDENTIALS_B64 is not valid base64: {e}")
    try:
        return json.loads(decoded)
    except json.JSONDecodeError as e:
        raise RuntimeError(
            f"Decoded GOOGLE_APPLICATION_CREDENTIALS_B64 is not valid JSON: {e}"
        )


def get_credentials():
    """Build google-auth service-account credentials from the .env blob."""
    from google.oauth2 import service_account

    info = _load_service_account_info()
    return service_account.Credentials.from_service_account_info(info, scopes=_SCOPES)


def get_client():
    """
    Return a google-genai Client configured for Vertex AI using the
    service-account credentials from .env.

    The project id is taken from the service-account JSON itself, so there's
    no separate GOOGLE_CLOUD_PROJECT to keep in sync.
    """
    from google import genai

    creds = get_credentials()
    project = getattr(creds, "project_id", None) or _load_service_account_info().get("project_id")
    if not project:
        raise RuntimeError("Service-account credential has no project_id.")

    return genai.Client(
        vertexai=True,
        project=project,
        location=get_location(),
        credentials=creds,
    )


if __name__ == "__main__":
    # Auth smoke test: confirm credentials decode, mint a token, and a
    # Vertex client can be constructed — WITHOUT generating an image (that
    # needs a scene). Prints only non-secret identity info.
    info = _load_service_account_info()
    print("Service account:", info.get("client_email"))
    print("Project:        ", info.get("project_id"))
    print("Model:          ", get_model())
    print("Location:       ", get_location())

    creds = get_credentials()
    import google.auth.transport.requests
    creds.refresh(google.auth.transport.requests.Request())
    print("Token minted:   ", "yes" if creds.valid else "no")

    client = get_client()
    print("Vertex client constructed OK:", type(client).__name__)
