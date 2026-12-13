import numpy as np

from spinclicker.vision import Point, Rect, changed_fraction, crop, region_changed, similarity


def solid(color, h=15, w=15):
    img = np.empty((h, w, 3), np.uint8)
    img[:] = color
    return img


def test_similarity_bounds():
    a = solid((10, 200, 30))
    assert similarity(a, a.copy()) == 1.0
    assert similarity(solid((0, 0, 0)), solid((255, 255, 255))) == 0.0
    assert similarity(a, solid((10, 200, 30), w=14)) == 0.0


def test_similarity_tolerates_hover_tint():
    normal = solid((60, 200, 40))
    hovered = solid((70, 210, 50))
    greyed = solid((90, 90, 90))
    assert similarity(normal, hovered) > 0.95
    assert similarity(normal, greyed) < 0.85


def test_region_change_detects_a_digit_but_not_noise():
    before = np.zeros((20, 120, 3), np.uint8)
    digit = before.copy()
    digit[8:13, 50:53] = 255  # 15 of 2400 pixels
    noise = before + 10
    assert region_changed(before, digit)
    assert not region_changed(before, noise)
    assert not region_changed(before, before.copy())
    assert changed_fraction(before, np.zeros((5, 5, 3), np.uint8)) == 1.0


def test_rect_helpers():
    r = Rect.from_corners(Point(50, 80), Point(10, 20))
    assert r == Rect(10, 20, 40, 60)
    assert r.center == Point(30, 50)
    assert Rect.around(Point(100, 100)) == Rect(93, 93, 15, 15)
    assert Rect(0, 0, 0, 5).is_empty


def test_crop_clamps_to_image():
    img = np.arange(10 * 10 * 3, dtype=np.uint8).reshape(10, 10, 3)
    origin = Point(-5, -5)  # image covers screen x/y in [-5, 5)
    assert crop(img, origin, Rect(-5, -5, 3, 2)).shape == (2, 3, 3)
    assert crop(img, origin, Rect(3, 3, 10, 10)).shape == (2, 2, 3)
    assert crop(img, origin, Rect(50, 50, 4, 4)).size == 0
