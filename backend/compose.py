"""
Compose the uploaded text-decor overlay onto a finished sticker.

Coordinate convention (agreed with the user): the origin is the BOTTOM-LEFT
of the square canvas, and the decor is anchored by its OWN bottom-left corner.
Layout is stored as fractions of the canvas size:

    x_frac : decor's left edge, measured from the canvas LEFT
    y_frac : decor's bottom edge, measured from the canvas BOTTOM
    w_frac : decor width / canvas width  (aspect ratio preserved)

Pillow's origin is top-left / y-down, so we convert when pasting.
"""

from PIL import Image


def overlay_decor(sticker_path, decor_path, x_frac, y_frac, w_frac):
    """Return an RGBA image = sticker with the decor composited on top.

    All fractions are of the sticker's own width/height (square output).
    """
    base = Image.open(sticker_path).convert("RGBA")
    W, H = base.size

    decor = Image.open(decor_path).convert("RGBA")
    dw = max(1, int(round(w_frac * W)))
    dh = max(1, int(round(dw * decor.height / decor.width)))
    decor = decor.resize((dw, dh), Image.LANCZOS)

    # bottom-left anchor -> Pillow top-left paste point
    left = int(round(x_frac * W))
    top = int(round(H - y_frac * H - dh))

    base.alpha_composite(decor, (left, top))
    return base
