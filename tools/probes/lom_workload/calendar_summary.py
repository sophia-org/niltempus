"""Reduce one captured screen to the calendar's place and colours. Runs like pixel_summary.py."""

import hashlib
import json
import sys


def summarize(pam, bar, box, clock, active):
    """`box` is where the calendar belongs, `clock` its height without the running time."""
    head, pixels = pam.split(b"ENDHDR\n", 1)
    fields = dict(row.split(" ", 1) for row in head.decode("ascii").splitlines() if " " in row)
    width, height = int(fields["WIDTH"]), int(fields["HEIGHT"])
    if fields["DEPTH"] != "4" or height <= bar or len(pixels) != width * height * 4:
        raise ValueError("capture has the wrong size")
    black, found = b"\0\0\0\xff", None
    for y in range(bar, height):
        row = pixels[y * width * 4:(y + 1) * width * 4]
        if row != black * width:
            lit = [x for x in range(width) if row[x * 4:x * 4 + 4] != black]
            left, top, right, _ = found or (lit[0], y, lit[-1], y)
            found = min(left, lit[0]), top, max(right, lit[-1]), y
    x, y, w, h = box
    rows = [pixels[(at * width + x) * 4:(at * width + x + w) * 4] for at in range(max(y, bar), y + h)]
    edge = {row[i:i + 4].hex() for row in rows for i in (0, (w - 1) * 4)}
    edge |= {rows[-1][i:i + 4].hex() for i in range(0, w * 4, 4)}
    month = b"".join(rows[y + clock - max(y, bar):])
    lit = sum(month[i:i + 4].hex() == active for i in range(0, len(month), 4))
    return {"width": width, "height": height, "found": found, "edge": sorted(edge),
            "month": hashlib.sha256(month).hexdigest()[:16], "today": lit}


if __name__ == "__main__":
    path, nonce, facts, bar, *numbers = sys.argv[1:]
    x, y, w, h, clock = map(int, numbers)
    with open(path, "rb") as image:
        summary = summarize(image.read(), int(bar), (x, y, w, h), clock, "6699ccff")
    print("\nt081_pixels", nonce, json.dumps({**dict(f.split("=", 1) for f in facts.split()), **summary}), flush=True)
