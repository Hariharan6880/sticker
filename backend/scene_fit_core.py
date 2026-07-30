"""
Scene-fit sticker pipeline — Phase 2 (generation) and Phase 3 (finalize).

Architecture: one LLM call per person (scene + photo in, finished sticker
out). No separate person layer, no chroma-key, no face-alignment — those
tools don't apply to this approach (see SPEC.md, "no correction/editing
path after generation").
"""

import numpy as np
from PIL import Image, ImageOps
from PIL.PngImagePlugin import PngInfo
from scipy import ndimage

# Output canvas size — 1.5in x 1.5in at 300 DPI, per SPEC.md's output spec.
OUTPUT_SIZE_PX = int(1.5 * 300)  # 450x450

# Generation resolution / shape. Scene is ~square (1024x1035), so 1:1.
# 2K gives face-detail headroom well above the 450px final size.
GEN_IMAGE_SIZE = "2K"
GEN_ASPECT_RATIO = "1:1"

# Chroma-key background. The model can't emit true alpha, so we make it paint
# the area OUTSIDE the sticker (card + person) a flat, uniform green we can
# key out reliably in finalize (make_die_cut). Green is chosen because it's
# absent from the scene's purple/white UI and typical skin/clothing — the
# scene's own green "+42%" arrows are interior, so border-connected keying
# leaves them untouched.
CHROMA_RGB = (0, 177, 64)
_CHROMA_INSTRUCTION = (
    "Fill the entire area OUTSIDE the sticker (everything that is not the card "
    "or the person) with a single flat, uniform, solid green, RGB (0, 177, 64). "
    "That surrounding region must be pure flat green with no checkerboard, "
    "pattern, gradient, shadow, or texture of any kind. "
    "Keep a small even flat-green margin around the whole sticker so it does "
    "not touch the image edges. "
)

# theme name -> style fragment. Each completes the sentence "...rendered as
# ___". Style is a per-run preset like framing/composition. Adding a theme is
# a one-line change here.
THEME_PRESETS = {
    "cartoon": "a clean cartoon/illustrated sticker (flat vector-style "
               "illustration with bold clean outlines)",
    "realistic": "a photorealistic sticker — keep the person looking like a "
                 "real photograph with natural skin texture and detail; do "
                 "NOT cartoonify, flatten, or stylize them",
    "3d": "a glossy stylized 3D-rendered character (Pixar / animated-film "
          "look, smooth soft studio lighting)",
    "watercolor": "a soft hand-painted watercolor illustration sticker",
}
DEFAULT_THEME = "cartoon"

# Base instruction, split around the theme's style fragment. Keeps the scene's
# UI intact, preserves identity + exact colors (theme-agnostic), and enforces
# the die-cut hug. Placement/scale is NOT here — it lives in COMPOSITION_PRESETS.
_BASE_HEAD = (
    "Insert the person shown in the second reference image into the first "
    "reference image (the scene), rendered as "
)
_BASE_TAIL = (
    ". Keep the scene's existing card, widgets, charts, text, and layout "
    "intact — do not regenerate or reinterpret them. "
    "Reproduce this specific person's real appearance from their reference "
    "photo EXACTLY: their natural hair color, eye color, facial hair, and "
    "exact skin tone. Do NOT recolor, tint, restyle, lighten, or darken the "
    "person's hair or skin, and do NOT shift them toward the scene's "
    "purple/blue palette or lighting — the person's colors come only from "
    "their photo, never from the scene. "
    "The finished sticker MUST be cut on ONE single continuous white die-cut "
    "outline that HUGS the combined outer silhouette of the person and the "
    "card together — NOT a plain rounded rectangle drawn around the card. "
)

# framing name -> prompt fragment describing how much of the person to show.
# One framing is chosen per run (see generate_sticker_single_call); switching
# framing for a whole batch needs no code change.
FRAMING_PRESETS = {
    "portrait": "Render the person as a head-and-shoulders bust portrait.",
    "half": "Render the person from roughly the waist up (half-body).",
    "full": "Render the full figure of the person, head to feet.",
}
DEFAULT_FRAMING = "portrait"

# composition name -> prompt fragment describing placement/scale relative to
# the scene's card. "popout" is the default per the product requirement: the
# person is large and bursts out of the card in a 3D-style break-the-frame
# effect. "contained" keeps them neatly inside the card's empty area (the
# original Phase 2 behavior), still available as a user choice.
COMPOSITION_PRESETS = {
    "popout": (
        "Make the person the large, dominant foreground subject — clearly "
        "BIGGER than the card and standing in FRONT of it, bursting out in a "
        "3D pop-out effect. Their head rises well above the top edge of the "
        "card, and their shoulders and body are wide enough to spill past the "
        "card's left, right, and bottom edges, so the card is partly hidden "
        "behind them. Do NOT shrink the person to fit inside the card and do "
        "NOT keep them contained within its boundary. Add a subtle drop "
        "shadow so they lift off the scene."
    ),
    "contained": (
        "Place the person inside the scene's large empty area, sized to sit "
        "neatly within the card without overflowing its edges."
    ),
}
DEFAULT_COMPOSITION = "popout"


def generate_sticker_single_call(scene_path, photo_path, framing=DEFAULT_FRAMING,
                                 composition=DEFAULT_COMPOSITION, prompt_extra="",
                                 prev_image_path=None, correction_note="",
                                 style_ref_path=None, theme=DEFAULT_THEME):
    """
    Generates the finished sticker in one call using Gemini 3 Pro Image
    (gemini-3-pro-image / "Nano Banana Pro"), via the multimodal re-edit
    pattern: scene image + person's photo + instructions, all passed in
    one `contents` list.

    FACIAL / SKIN TONE PRESERVATION:
    Passing the person's actual photo as a reference image (not just a
    text description) gives the model a concrete identity anchor — this
    is the primary mechanism relied on for likeness preservation here.

    Skin-tone preservation is an open risk to test for (see SPEC.md,
    Phase 2 validation gate), not an assumed-solved problem: ambient
    scene color/lighting can bias how a model renders skin. The prompt
    below explicitly instructs the model to preserve exact skin tone as
    reinforcement, but that's prompt-level insurance, not a verified fix.

    Args:
        scene_path: path to the pre-made scene/background asset
        photo_path: path to the person's source photo (local file — this
                    is Phase 1's output; if only a URL is available, that
                    means Phase 1 hasn't run yet)
        framing: how much of the person to show — one of FRAMING_PRESETS
                 ("portrait" | "half" | "full"). One choice per run.
        composition: placement/scale relative to the card — one of
                 COMPOSITION_PRESETS ("popout" | "contained"). Defaults to
                 "popout" (person bursts out of the frame, 3D-style).
        prompt_extra: optional additional styling instructions, appended
                      after the framing + composition fragments
        prev_image_path: optional path to a PREVIOUS attempt at this sticker.
                      When set, it is passed as an extra reference image and
                      the model is told to fix `correction_note` — a manual,
                      feedback-driven regeneration (see the front end's
                      per-sticker Regenerate).
        correction_note: what was wrong with the previous attempt; only used
                      when prev_image_path is set.
        style_ref_path: optional path to an APPROVED sticker used as a style
                      anchor. When set, it is passed as an extra reference
                      image and the model is told to match its die-cut /
                      pop-out / overall style — for batch consistency. Only
                      the person's identity/colors come from their photo.
        theme: visual style — one of THEME_PRESETS ("cartoon" | "realistic" |
                      "3d" | "watercolor"). Defaults to "cartoon".

    Returns:
        PIL.Image (RGBA) — the finished, model-generated sticker. This is
        a flattened composition; there is no separate person layer.

    Raises:
        ValueError: unknown framing name.
        RuntimeError: the API returned no usable image — the message names
                      the reason (safety/recitation block, refusal text,
                      empty response) rather than failing silently.
    """
    import io

    from google.genai import types

    import config

    if framing not in FRAMING_PRESETS:
        raise ValueError(
            f"Unknown framing {framing!r}. Valid: {', '.join(sorted(FRAMING_PRESETS))}"
        )
    if composition not in COMPOSITION_PRESETS:
        raise ValueError(
            f"Unknown composition {composition!r}. "
            f"Valid: {', '.join(sorted(COMPOSITION_PRESETS))}"
        )
    if theme not in THEME_PRESETS:
        raise ValueError(
            f"Unknown theme {theme!r}. Valid: {', '.join(sorted(THEME_PRESETS))}"
        )

    # Vertex AI client + model id come from config.py (.env-driven).
    client = config.get_client()
    model = config.get_model()

    scene_image = Image.open(scene_path)
    person_photo = Image.open(photo_path)

    prompt = (
        _BASE_HEAD + THEME_PRESETS[theme] + _BASE_TAIL
        + FRAMING_PRESETS[framing] + " "
        + COMPOSITION_PRESETS[composition] + " "
        + _CHROMA_INSTRUCTION
        + prompt_extra
    )

    # #1 = scene, #2 = person. Optional extra reference images are appended in
    # order and described by their actual position number so the model can
    # tell a STYLE anchor apart from a PREVIOUS attempt when both are present.
    # Images are loaded eagerly so a file (e.g. the prev output) can be safely
    # overwritten by this same run's finalize step.
    contents = [scene_image, person_photo]

    if style_ref_path:
        style_image = Image.open(style_ref_path)
        style_image.load()
        contents.append(style_image)
        prompt += (
            f" Reference image #{len(contents)} is an APPROVED STYLE anchor: "
            "match its die-cut outline, pop-out framing, scale, and overall "
            "sticker style as closely as possible so this sticker looks like "
            "it belongs to the same set — but take the person's face, "
            "identity, and colors ONLY from their own photo, never from this "
            "style image."
        )

    if prev_image_path:
        prev_image = Image.open(prev_image_path)
        prev_image.load()
        contents.append(prev_image)
        note = correction_note.strip() or "it did not look right"
        prompt += (
            f" Reference image #{len(contents)} is a PREVIOUS attempt at this "
            f"exact sticker. Its problem was: {note}. Regenerate the sticker "
            "fixing that problem specifically, while keeping everything else "
            "consistent with the instructions above."
        )

    contents.append(prompt)

    # Explicit image-output config: force an image modality and pin size /
    # aspect. person_generation=ALLOW_ADULT because these are identifiable
    # adults from real photos (the default can be more restrictive).
    gen_config = types.GenerateContentConfig(
        response_modalities=["IMAGE"],
        image_config=types.ImageConfig(
            aspect_ratio=GEN_ASPECT_RATIO,
            image_size=GEN_IMAGE_SIZE,
            person_generation="ALLOW_ADULT",
        ),
    )

    response = client.models.generate_content(
        model=model,
        contents=contents,
        config=gen_config,
    )

    return _extract_image_or_raise(response, io)


def _extract_image_or_raise(response, io):
    """Pull the first image out of a generate_content response, or raise a
    RuntimeError that names why there wasn't one (DoD: fail loudly).

    `io` is passed in so this stays importable without a top-level io import
    in the hot path; it's just the stdlib module.
    """
    # Top-level prompt block (no candidates at all).
    if not getattr(response, "candidates", None):
        feedback = getattr(response, "prompt_feedback", None)
        raise RuntimeError(
            f"No candidates returned — request likely blocked. "
            f"prompt_feedback={feedback!r}"
        )

    candidate = response.candidates[0]
    finish_reason = getattr(candidate, "finish_reason", None)

    # Walk the parts: return the first image; collect any text for context.
    text_parts = []
    content = getattr(candidate, "content", None)
    for part in (getattr(content, "parts", None) or []):
        if getattr(part, "inline_data", None) and part.inline_data.data:
            return Image.open(io.BytesIO(part.inline_data.data)).convert("RGBA")
        if getattr(part, "text", None):
            text_parts.append(part.text)

    # No image. Surface finish_reason + any refusal text the model returned.
    detail = f"finish_reason={finish_reason!r}"
    if text_parts:
        detail += f"; model text: {' '.join(text_parts)[:500]!r}"
    raise RuntimeError(f"No image returned in response — {detail}")


def make_die_cut(img, chroma=CHROMA_RGB, tol=110, erode_px=2, border_px=22):
    """
    Turn a chroma-key generation (flat green outside the sticker) into a
    transparent die-cut sticker with a white border tracing the whole
    silhouette (card + popped-out person as one shape) — the sample.png look.

    Steps:
      1. Key out green that is CONNECTED TO THE IMAGE BORDER only. This is
         what makes it reliable: the scene's own green "+42%" UI arrows are
         interior, not border-connected, so they survive.
      2. Fill holes + keep the largest component (drop stray keyed specks).
      3. Erode a hair to shed chroma spill/anti-alias fringe at the edge.
      4. Dilate the silhouette and fill white to make the die-cut border.

    Args:
        img: RGB/RGBA PIL image from generate_sticker_single_call().
        chroma: the flat background color the model was told to paint.
        tol: Euclidean color distance under which a pixel counts as chroma.
        erode_px: pixels to erode the silhouette before bordering (defringe).
        border_px: white die-cut stroke thickness, in generation pixels.

    Returns:
        RGBA PIL image, background transparent, white border, same size.
    """
    rgb = np.asarray(img.convert("RGB"), dtype=np.int16)
    dist = np.sqrt(((rgb - np.array(chroma)) ** 2).sum(axis=2))
    green = dist < tol

    # keep only green connected to the image border (protect interior green)
    lbl, n = ndimage.label(green)
    border_labels = set(lbl[0, :]) | set(lbl[-1, :]) | set(lbl[:, 0]) | set(lbl[:, -1])
    border_labels.discard(0)
    background = np.isin(lbl, list(border_labels))

    fg = ndimage.binary_fill_holes(~background)
    lbl2, n2 = ndimage.label(fg)
    if n2 > 1:
        sizes = ndimage.sum(np.ones_like(lbl2), lbl2, range(1, n2 + 1))
        fg = lbl2 == (int(np.argmax(sizes)) + 1)
    if erode_px:
        fg = ndimage.binary_erosion(fg, iterations=erode_px)

    dilated = ndimage.binary_dilation(fg, iterations=border_px)

    h, w = fg.shape
    out = np.zeros((h, w, 4), dtype=np.uint8)
    out[dilated] = (255, 255, 255, 255)     # white die-cut stroke
    out[fg, :3] = rgb.astype(np.uint8)[fg]  # sticker pixels on top
    out[fg, 3] = 255
    return Image.fromarray(out, "RGBA")


def finalize_output(img, asset_id, size_px=OUTPUT_SIZE_PX, die_cut=True):
    """
    Post-processing to the final output spec:
      - (optional) die-cut: key the chroma background to transparency and
        add the white sticker border (make_die_cut).
      - pad to square (never crop/distort) and resize to size_px.
      - embed asset_id as invisible PNG metadata for traceability.

    Args:
        img: PIL.Image, whatever came out of generate_sticker_single_call()
        asset_id: external CSV identifier, embedded as metadata only —
                  never rendered visibly in the artwork
        size_px: target square size in pixels
        die_cut: run the chroma-key + white-border step. Leave True for the
                 normal pipeline (generation paints a green background);
                 set False to finalize an image that has no chroma background.

    Returns:
        (PIL.Image, PIL.PngInfo) — pass the PngInfo as `pnginfo=` to
        Image.save(), e.g.:
            out, meta = finalize_output(img, asset_id)
            out.save(f"{asset_id}.png", pnginfo=meta)
    """
    work = make_die_cut(img) if die_cut else img.convert("RGBA")
    square = ImageOps.pad(work, (size_px, size_px), color=(0, 0, 0, 0))

    meta = PngInfo()
    meta.add_text("asset_id", str(asset_id))
    return square, meta


if __name__ == "__main__":
    # Smoke test for finalize_output() only — generate_sticker_single_call()
    # can't be smoke-tested this way; it needs the real API and the
    # Phase 2 manual review pass described in SPEC.md.
    # Point this at any real image on disk to confirm the resize/pad/
    # metadata logic works.
    import sys

    if len(sys.argv) != 2:
        print("Usage: python scene_fit_core.py <path_to_test_image>")
        sys.exit(1)

    # die_cut=False: this smoke test uses an arbitrary image with no chroma
    # background, so it only exercises the pad/resize/metadata path.
    img = Image.open(sys.argv[1])
    out, meta = finalize_output(img, asset_id="smoke-test-001", die_cut=False)
    out.save("smoke_test_output.png", pnginfo=meta)
    print(f"Saved smoke_test_output.png at {out.size}, asset_id embedded")
