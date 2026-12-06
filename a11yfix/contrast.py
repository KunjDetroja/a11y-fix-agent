"""WCAG 2.x contrast maths and the search for the closest passing colour.

Everything here is deterministic: the LLM is never asked for a colour.
"""
import colorsys
import re

_HEX = re.compile(r"^#([0-9a-f]{3,4}|[0-9a-f]{6}|[0-9a-f]{8})$", re.I)
_RGB = re.compile(r"^rgba?\(\s*([\d.]+)[\s,]+([\d.]+)[\s,]+([\d.]+)", re.I)


def parse(color: str) -> tuple[int, int, int]:
    """Parse '#rgb', '#rrggbb' (alpha ignored) or 'rgb(r, g, b)' into an RGB tuple."""
    c = color.strip()
    if m := _HEX.match(c):
        h = m.group(1)
        if len(h) in (3, 4):
            h = "".join(ch * 2 for ch in h[:3])
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    if m := _RGB.match(c):
        return tuple(min(255, round(float(x))) for x in m.groups())
    raise ValueError(f"unsupported colour: {color!r}")


def to_hex(rgb: tuple[int, int, int]) -> str:
    return "#{:02x}{:02x}{:02x}".format(*rgb)


def luminance(rgb: tuple[int, int, int]) -> float:
    def channel(v: int) -> float:
        s = v / 255
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = (channel(v) for v in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio(fg: str, bg: str) -> float:
    a, b = luminance(parse(fg)), luminance(parse(bg))
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)


def closest_passing(fg: str, bg: str, required: float, margin: float = 0.05) -> str | None:
    """Return the colour nearest to fg (same hue and saturation, lightness changed as little as
    possible) whose contrast against bg is at least required + margin. None if no lightness works."""
    r, g, b = (v / 255 for v in parse(fg))
    h, l0, s = colorsys.rgb_to_hls(r, g, b)
    target = required + margin
    best = None
    for step in range(1, 201):          # walk outwards from the original lightness in 0.5% steps
        for l in (l0 - step * 0.005, l0 + step * 0.005):
            if not 0 <= l <= 1:
                continue
            rgb = tuple(round(v * 255) for v in colorsys.hls_to_rgb(h, l, s))
            cand = to_hex(rgb)
            if ratio(cand, bg) >= target:
                best = cand
                break
        if best:
            return best
    return None


if __name__ == "__main__":
    assert round(ratio("#000", "#fff"), 2) == 21.0
    fixed = closest_passing("#999999", "#ffffff", 4.5)
    assert fixed and ratio(fixed, "#ffffff") >= 4.5, fixed
    print("ok", fixed, round(ratio(fixed, "#ffffff"), 2))
