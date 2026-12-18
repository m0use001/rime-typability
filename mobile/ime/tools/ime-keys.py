#!/usr/bin/env python3
"""Locate Typability IME key positions from a device screenshot.

The keyboard height depends on system insets (bottom safe area, gesture bar), so
hard-coded tap coordinates drift between devices and even between runs. This
helper anchors on the one colour that is unique to our keyboard - the blue
search/enter key - and derives every other key position from it.

Usage:
    python ime-keys.py <screenshot.png> [more.png ...]

Prints one JSON object per input file:
  {
    "file": "...",
    "bottom_y": 2501,
    "keys": {
       "q123": [86,2501], "comma": [232,2501], "emoji": [361,2501],
       "zhong": [496,2501], "space": [765,2501], "period": [1028,2501],
       "search": [1155,2501], "abc": [86,2501],
       "letter": [336,1877]
    }
  }
  Ratios are calibrated on PLK110 (1272x2772@560dpi) and scale with width.
"""
import json
import sys

try:
    from PIL import Image
except ImportError:
    print("Pillow required", file=sys.stderr)
    sys.exit(2)

# x centre as a fraction of screen width (measured on PLK110)
BOTTOM_RATIOS = {
    "q123": 0.068,
    "comma": 0.182,
    "emoji": 0.284,
    "zhong": 0.390,
    "space": 0.602,
    "period": 0.808,
    "search": 0.908,
    "abc": 0.068,
}
# letter row (E key) y as a fraction of the bottom row y
LETTER_Y_RATIO = 0.7505
LETTER_X_RATIO = 0.265


def find_bottom_row(img):
    """y of the blue search/enter key: the lowest row with a blue blob."""
    w, h = img.size
    best_y, best_count = None, 0
    y = int(h * 0.60)
    while y < h - 2:
        count = 0
        for x in range(0, w, 3):
            r, g, b = img.getpixel((x, y))
            if b > 150 and b > r + 40 and b > g + 10:
                count += 1
        if count > 12:
            if count > best_count:
                best_count, best_y = count, y
        y += 2
    return best_y


def analyse(path):
    img = Image.open(path).convert("RGB")
    w, h = img.size
    out = {"file": path, "size": [w, h]}
    bottom_y = find_bottom_row(img)
    if bottom_y is None:
        out["error"] = "blue search key not found (is our IME on screen?)"
        return out
    out["bottom_y"] = bottom_y
    keys = {}
    for name, ratio in BOTTOM_RATIOS.items():
        keys[name] = [int(ratio * w), bottom_y]
    keys["letter"] = [int(LETTER_X_RATIO * w), int(LETTER_Y_RATIO * bottom_y)]
    out["keys"] = keys
    return out


def main():
    files = sys.argv[1:]
    if not files:
        print(__doc__)
        sys.exit(1)
    for f in files:
        print(json.dumps(analyse(f), ensure_ascii=True))


if __name__ == "__main__":
    main()
