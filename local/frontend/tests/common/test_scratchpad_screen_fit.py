"""草稿纸跨屏：整窗落在小屏上才收进去；贴着交界或横跨两屏时不动。"""

from PySide2.QtCore import QRect

from app.apps.scratchpad.scratchpad_window import clamp_resize_rect, fit_rect_inside, settle_window_rect


def test_large_window_shrinks_into_the_smaller_screen():
    small = QRect(1920, 0, 1280, 720)
    huge = QRect(2000, 40, 1800, 1000)
    fitted = fit_rect_inside(huge, small, 520, 380)
    assert fitted.width() == 1280
    assert fitted.height() == 720
    assert fitted.left() == small.left()
    assert fitted.top() == small.top()
    assert small.contains(fitted)


def test_window_hanging_off_the_right_is_shifted_in():
    screen = QRect(0, 0, 1366, 768)
    hanging = QRect(1100, 80, 600, 400)
    fitted = fit_rect_inside(hanging, screen, 520, 380)
    assert fitted.size() == hanging.size()
    assert fitted.right() <= screen.right()
    assert fitted.left() >= screen.left()
    assert screen.contains(fitted)


def test_window_that_already_fits_stays_put():
    screen = QRect(0, 0, 1920, 1080)
    current = QRect(40, 60, 920, 580)
    assert fit_rect_inside(current, screen, 520, 380) == current


def test_window_across_the_shared_edge_stays_put():
    large = QRect(0, 0, 1920, 1080)
    small = QRect(1920, 0, 1280, 800)
    spanning = QRect(1500, 80, 800, 500)
    assert settle_window_rect(spanning, [large, small], 520, 380) == spanning


def test_window_flush_with_the_shared_edge_is_not_pushed_away():
    large = QRect(0, 0, 1920, 1080)
    small = QRect(1920, 0, 1280, 800)
    flush = QRect(1920, 40, 700, 480)
    assert settle_window_rect(flush, [large, small], 520, 380) == flush


def test_oversized_window_fully_on_the_small_screen_still_shrinks():
    large = QRect(0, 0, 1920, 1080)
    small = QRect(1920, 0, 1280, 800)
    huge = QRect(1960, 20, 1800, 900)
    fitted = settle_window_rect(huge, [large, small], 520, 380)
    assert small.contains(fitted)
    assert fitted.width() == 1280
    assert fitted.height() == 800


def test_resize_may_cross_onto_the_other_screen():
    large = QRect(0, 0, 1920, 1080)
    small = QRect(1920, 0, 1280, 800)
    grown = clamp_resize_rect(1700, 40, 900, 500, [large, small], 520, 380)
    assert grown == QRect(1700, 40, 900, 500)
