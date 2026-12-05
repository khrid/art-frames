"""Fork: where to crop a work so that it fills the screen without cutting what matters.

A small copy of the image gets an interest map: edges (detail), saturated colour, and skin tones (faces
and figures count three times). The 16:9 window that holds the most interest, with a slight pull to the
centre, gives the focal point. Pillow only; a 4K work takes a few hundredths of a second.
"""

from __future__ import annotations

from PIL import Image, ImageFilter

SAMPLE = 160  # longest side of the copy that is analysed
SKIN = 3.0
CENTRE = 0.12  # how much a window loses at the far edge, against one in the middle
MARGIN = 0.02  # scanned frames and colour bars at the edges are ignored


def interest(image: Image.Image):
    """(width, height, values) of the interest map of a small copy."""
    small = image.convert("RGB")
    small.thumbnail((SAMPLE, SAMPLE), Image.Resampling.BILINEAR)
    width, height = small.size
    edges = small.convert("L").filter(ImageFilter.FIND_EDGES).tobytes()
    saturation = small.convert("HSV").getchannel("S").tobytes()
    raw = small.convert("YCbCr").tobytes()
    ycc = zip(raw[0::3], raw[1::3], raw[2::3], strict=True)
    skip_x, skip_y = max(1, round(width * MARGIN)), max(1, round(height * MARGIN))
    values = []
    for index, (edge, sat, (luma, cb, cr)) in enumerate(zip(edges, saturation, ycc, strict=True)):
        x, y = index % width, index // width
        if x < skip_x or y < skip_y or x >= width - skip_x or y >= height - skip_y:
            values.append(0.0)
            continue
        value = edge + 0.35 * sat
        if 77 <= cb <= 127 and 133 <= cr <= 173 and luma > 60:
            value *= SKIN
        values.append(value)
    return width, height, values


def focal(image: Image.Image, window: tuple[float, float]) -> tuple[float, float]:
    """Focal point (x, y), each 0–1, for a crop window given as fractions of the image (width, height)."""
    width, height, values = interest(image)
    crop_w = max(1, min(width, round(width * window[0])))
    crop_h = max(1, min(height, round(height * window[1])))
    if crop_w >= width and crop_h >= height:
        return 0.5, 0.5
    # Summed-area table: the interest of any window in four lookups.
    table = [[0.0] * (width + 1) for _ in range(height + 1)]
    for y in range(height):
        running = 0.0
        row, above, base = table[y + 1], table[y], y * width
        for x in range(width):
            running += values[base + x]
            row[x + 1] = above[x + 1] + running
    free_x, free_y = width - crop_w, height - crop_h
    best, choice = -1.0, (free_x // 2, free_y // 2)
    for top in range(free_y + 1):
        for left in range(free_x + 1):
            total = (table[top + crop_h][left + crop_w] - table[top][left + crop_w]
                     - table[top + crop_h][left] + table[top][left])
            off_x = abs(left / free_x - 0.5) * 2 if free_x else 0
            off_y = abs(top / free_y - 0.5) * 2 if free_y else 0
            score = total * (1 - CENTRE * max(off_x, off_y))
            if score > best:
                best, choice = score, (left, top)
    return (round(choice[0] / free_x, 3) if free_x else 0.5, round(choice[1] / free_y, 3) if free_y else 0.5)
