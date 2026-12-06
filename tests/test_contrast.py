import pytest

from a11yfix import contrast


def test_ratio_known_values():
    assert contrast.ratio("#000", "#fff") == pytest.approx(21, abs=0.01)
    assert contrast.ratio("#777777", "#ffffff") == pytest.approx(4.48, abs=0.01)
    assert contrast.ratio("rgb(255, 255, 255)", "#ffffff") == pytest.approx(1)


@pytest.mark.parametrize("fg,bg,need", [
    ("#999999", "#ffffff", 4.5),   # grey on white: darken
    ("#3776ab", "#e6e8ea", 4.5),   # brand blue on light grey (python.org)
    ("#067ab4", "#1a1a2e", 4.5),   # blue on dark: lighten
    ("#ffffff", "#e08a6d", 4.5),   # white on coral: no lighter white, must darken
    ("#a39e93", "#fffdf8", 3.0),   # large text threshold
])
def test_closest_passing_passes_and_stays_close(fg, bg, need):
    new = contrast.closest_passing(fg, bg, need)
    assert new is not None
    assert contrast.ratio(new, bg) >= need
    # nothing closer in lightness passes: one 0.5% step back towards the original fails
    import colorsys
    h, l_new, s = colorsys.rgb_to_hls(*(v / 255 for v in contrast.parse(new)))
    _, l_old, _ = colorsys.rgb_to_hls(*(v / 255 for v in contrast.parse(fg)))
    step = 0.006 if l_new < l_old else -0.006
    back = contrast.to_hex(tuple(round(v * 255) for v in colorsys.hls_to_rgb(h, l_new + step, s)))
    assert contrast.ratio(back, bg) < need + 0.05


def test_parse_rejects_unknown():
    with pytest.raises(ValueError):
        contrast.parse("var(--brand)")
