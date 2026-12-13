import numpy as np

from spinclicker.desktop import to_unit_scale


def test_unscaled_capture_is_unchanged():
    img = np.arange(2 * 3 * 3, dtype=np.uint8).reshape(2, 3, 3)
    assert np.array_equal(to_unit_scale(img, 3, 2), img)


def test_retina_capture_is_averaged_down_to_points():
    img = np.zeros((4, 6, 3), np.uint8)  # 2x capture of a 3x2-point area
    img[0:2, 0:2] = [10, 20, 30]
    img[0:2, 2:4] = [0, 0, 0]
    img[0, 2] = [40, 40, 40]  # one bright pixel in that 2x2 block
    out = to_unit_scale(img, 3, 2)
    assert out.shape == (2, 3, 3)
    assert out[0, 0].tolist() == [10, 20, 30]
    assert out[0, 1].tolist() == [10, 10, 10]


def test_uneven_scale_samples_nearest_pixel():
    img = np.arange(5 * 5 * 3, dtype=np.uint8).reshape(5, 5, 3)
    out = to_unit_scale(img, 2, 2)
    assert out.shape == (2, 2, 3)
    assert out[1, 1].tolist() == img[2, 2].tolist()
