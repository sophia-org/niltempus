"""Reduce one captured screen to a few colours. Runs as `python3 -I -c` text inside the capture sandbox."""

import json
import sys


def summarize(pam, bar, xs):
    head, pixels = pam.split(b"ENDHDR\n", 1)
    fields = dict(row.split(" ", 1) for row in head.decode("ascii").splitlines() if " " in row)
    width, height = int(fields["WIDTH"]), int(fields["HEIGHT"])
    if fields["DEPTH"] != "4" or height <= bar or len(pixels) != width * height * 4:
        raise ValueError("capture has the wrong size")

    def at(x, y):
        return pixels[(y * width + x) * 4:(y * width + x) * 4 + 4].hex()

    black, body, stray = b"\0\0\0\xff", pixels[bar * width * 4:], None
    if body != black * (len(body) // 4):
        first = next(i for i in range(0, len(body), 4) if body[i:i + 4] != black) // 4
        x, y = first % width, bar + first // width
        stray = [x, y, at(x, y)]
    return {"width": width, "height": height, "stray": stray,
            "empty_bar": sorted({at(width // 2, y) for y in range(bar)}),
            "slots": [[at(x, 2), at(x, bar - 1)] for x in xs]}


if __name__ == "__main__":
    path, nonce, facts, bar, *xs = sys.argv[1:]
    with open(path, "rb") as image:
        summary = summarize(image.read(), int(bar), list(map(int, xs)))
    print("\nt081_pixels", nonce, json.dumps({**dict(f.split("=", 1) for f in facts.split()), **summary}), flush=True)
