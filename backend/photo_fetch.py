"""
Scene-fit sticker pipeline — Phase 1: Photo Staging.

Turns each CSV row's `photo_url` into a local file the generation step
(Phase 2) can use, without letting one bad URL take down the whole batch.

Per SPEC.md Phase 1:
- Download each `photo_url` to a local staging directory, named by
  `asset_id`.
- Handle failure modes per-row without halting the batch: timeout,
  non-2xx status, non-image Content-Type, oversized file, unreachable host.
- Produce a manifest mapping asset_id -> local path (successes) and
  asset_id -> failure reason (failures).

This module speaks canonical field names only (asset_id, photo_url, name)
by going through schema.py — it never hardcodes real CSV header labels.

It makes network calls but no model calls. Run it after Phase 0
(csv_validate.py) has passed.
"""

import csv
import json
import os
import sys

import requests

import schema

# --- Tunables (all overridable via stage_photos args) ---------------------

# Per-request timeout in seconds. Applies to both conn(establish) and read
# so a host that accepts the connection then hangs still trips it.
DEFAULT_TIMEOUT = 10

# Hard cap on a single downloaded file. Enforced *while streaming* so an
# oversized (or malicious) response can't fill the disk before we notice.
DEFAULT_MAX_BYTES = 15 * 1024 * 1024  # 15 MB

# Read the body in chunks this size while enforcing the byte cap.
_CHUNK_SIZE = 64 * 1024  # 64 KB

# Content-Type -> file extension. mimetypes.guess_extension gives ".jpe"
# for jpeg and misses some, so we keep a small explicit map and fall back
# to ".img" for anything image/* we don't recognize.
_CONTENT_TYPE_EXT = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "image/bmp": ".bmp",
    "image/tiff": ".tiff",
    "image/heic": ".heic",
    "image/heif": ".heif",
}


def _ext_for_content_type(content_type):
    """Map a Content-Type header value to a file extension. Returns None
    if it isn't an image type at all (caller treats that as a failure)."""
    # Content-Type can carry parameters, e.g. "image/jpeg; charset=binary".
    base = (content_type or "").split(";")[0].strip().lower()
    if not base.startswith("image/"):
        return None
    return _CONTENT_TYPE_EXT.get(base, ".img")


def fetch_one(url, dest_base, timeout=DEFAULT_TIMEOUT, max_bytes=DEFAULT_MAX_BYTES):
    """
    Download a single URL to a local file.

    Args:
        url: the photo_url to fetch.
        dest_base: destination path WITHOUT extension (e.g. ".../ASSET123").
                   The extension is appended based on the response's
                   Content-Type, so the final path is returned to the caller.
        timeout, max_bytes: per-request limits.

    Returns:
        (ok, info) where:
          - on success: (True, {"path": <final path>, "content_type": str,
                                "bytes": int})
          - on failure: (False, {"reason": <human-readable reason>})

    Never raises for expected network/HTTP problems — those come back as
    (False, {"reason": ...}) so the batch keeps going.
    """
    try:
        with requests.get(url, stream=True, timeout=timeout) as resp:
            if not (200 <= resp.status_code < 300):
                return False, {"reason": f"http {resp.status_code}"}

            content_type = resp.headers.get("Content-Type", "")
            ext = _ext_for_content_type(content_type)
            if ext is None:
                return False, {
                    "reason": f"non-image content-type: {content_type or 'none'!r}"
                }

            # Reject obviously-oversized responses up front if the server
            # declared a length, before downloading a byte.
            declared = resp.headers.get("Content-Length")
            if declared and declared.isdigit() and int(declared) > max_bytes:
                return False, {
                    "reason": f"file too large: {int(declared)} bytes "
                              f"(cap {max_bytes})"
                }

            dest_path = dest_base + ext
            total = 0
            with open(dest_path, "wb") as out:
                for chunk in resp.iter_content(chunk_size=_CHUNK_SIZE):
                    if not chunk:
                        continue
                    total += len(chunk)
                    # Enforce the cap mid-stream for servers that lie about
                    # (or omit) Content-Length.
                    if total > max_bytes:
                        out.close()
                        os.remove(dest_path)
                        return False, {
                            "reason": f"file too large: exceeded cap "
                                      f"{max_bytes} bytes mid-download"
                        }
                    out.write(chunk)

            if total == 0:
                os.remove(dest_path)
                return False, {"reason": "empty response body (0 bytes)"}

            return True, {
                "path": dest_path,
                "content_type": content_type,
                "bytes": total,
            }

    except requests.exceptions.Timeout:
        return False, {"reason": f"timeout after {timeout}s"}
    except requests.exceptions.ConnectionError as e:
        return False, {"reason": f"unreachable host / connection error: {e}"}
    except requests.exceptions.RequestException as e:
        return False, {"reason": f"request error: {e}"}
    except OSError as e:
        return False, {"reason": f"local file error: {e}"}


def stage_photos(csv_path, staging_dir,
                 timeout=DEFAULT_TIMEOUT, max_bytes=DEFAULT_MAX_BYTES):
    """
    Stage every row's photo from a Phase-0-validated CSV into staging_dir.

    One bad row (missing URL, 404, wrong type, timeout, oversize) is
    recorded and skipped — it never stops the rest of the batch.

    Returns a manifest dict:
        {
          "staging_dir": str,
          "counts": {"success": int, "failure": int, "total": int},
          "success": {
              asset_id: {"path", "name", "photo_url", "content_type", "bytes"}
          },
          "failure": {
              asset_id: {"reason", "name", "photo_url"}
          },
        }

    The same manifest is also written to <staging_dir>/manifest.json.
    """
    # Absolute so the manifest's paths are valid regardless of which
    # directory later phases (run_single/run_batch) are invoked from.
    staging_dir = os.path.abspath(staging_dir)
    os.makedirs(staging_dir, exist_ok=True)

    manifest = {
        "staging_dir": staging_dir,
        "counts": {"success": 0, "failure": 0, "total": 0},
        "success": {},
        "failure": {},
    }

    with open(csv_path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for raw_row in reader:
            row = schema.normalize_row(raw_row)
            asset_id = row.get("asset_id", "")
            name = row.get("name", "")
            url = row.get("photo_url", "")

            manifest["counts"]["total"] += 1

            # Guard: a row without an asset_id can't be keyed or named.
            # (Phase 0 makes this a hard error; Phase 1 just refuses to
            # crash on it.)
            if not asset_id:
                # Key such rows under a synthetic marker so they still show
                # up in the report instead of vanishing.
                key = f"<no asset_id row {manifest['counts']['total']}>"
                manifest["failure"][key] = {
                    "reason": "missing asset_id",
                    "name": name,
                    "photo_url": url,
                }
                manifest["counts"]["failure"] += 1
                continue

            if not url:
                manifest["failure"][asset_id] = {
                    "reason": "missing photo_url",
                    "name": name,
                    "photo_url": "",
                }
                manifest["counts"]["failure"] += 1
                continue

            dest_base = os.path.join(staging_dir, asset_id)
            ok, info = fetch_one(url, dest_base, timeout=timeout, max_bytes=max_bytes)

            if ok:
                manifest["success"][asset_id] = {
                    "path": info["path"],
                    "name": name,
                    "photo_url": url,
                    "content_type": info["content_type"],
                    "bytes": info["bytes"],
                }
                manifest["counts"]["success"] += 1
            else:
                manifest["failure"][asset_id] = {
                    "reason": info["reason"],
                    "name": name,
                    "photo_url": url,
                }
                manifest["counts"]["failure"] += 1

    manifest_path = os.path.join(staging_dir, "manifest.json")
    with open(manifest_path, "w", encoding="utf-8") as mf:
        json.dump(manifest, mf, indent=2, ensure_ascii=False)

    return manifest


def _print_report(manifest):
    c = manifest["counts"]
    print(f"Staging dir: {manifest['staging_dir']}")
    print(f"Rows: {c['total']}  |  Success: {c['success']}  |  Failure: {c['failure']}")

    if manifest["success"]:
        print(f"\nStaged OK ({c['success']}):")
        for aid, info in manifest["success"].items():
            print(f"  - {aid} ({info['name'] or 'no name'}): "
                  f"{info['path']}  [{info['bytes']} bytes, {info['content_type']}]")

    if manifest["failure"]:
        print(f"\nFailed ({c['failure']}):")
        for aid, info in manifest["failure"].items():
            print(f"  - {aid} ({info['name'] or 'no name'}): {info['reason']}")

    print(f"\nManifest written to: {os.path.join(manifest['staging_dir'], 'manifest.json')}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Usage: python photo_fetch.py <path_to_csv> <staging_dir>")
        sys.exit(1)

    result = stage_photos(sys.argv[1], sys.argv[2])
    _print_report(result)
    # Exit non-zero if nothing staged at all — a fully-empty batch is worth
    # a loud signal. Individual per-row failures do NOT fail the process.
    sys.exit(0 if result["counts"]["success"] > 0 else 1)
