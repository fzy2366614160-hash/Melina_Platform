"""Shell content-splitter persistence (right panel width / collapsed).

Uses QSettings so UI chrome does not ride the remote-synced config API.
Widths are stored as absolute px plus a ratio for multi-monitor re-clamp.
"""

from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

from PySide2.QtCore import QSettings

ORG = "PersonalTools"
APP = "MainShell"

RIGHT_DEFAULT = 360
RIGHT_MIN = 280
RIGHT_MAX = 960
LEFT_MIN = 420

_KEY_COLLAPSED = "shell/right_collapsed"
_KEY_RIGHT_W = "shell/right_width"
_KEY_RIGHT_RATIO = "shell/right_ratio"
_KEY_APP_LEFT = "shell/app_left/{app_id}"


def _settings() -> QSettings:
    return QSettings(ORG, APP)


def load_shell_layout() -> Dict[str, Any]:
    s = _settings()
    collapsed = bool(s.value(_KEY_COLLAPSED, False))
    try:
        right_w = int(s.value(_KEY_RIGHT_W, RIGHT_DEFAULT))
    except (TypeError, ValueError):
        right_w = RIGHT_DEFAULT
    try:
        ratio = float(s.value(_KEY_RIGHT_RATIO, 0.0))
    except (TypeError, ValueError):
        ratio = 0.0
    right_w = max(RIGHT_MIN, min(RIGHT_MAX, right_w))
    if ratio <= 0.05 or ratio >= 0.7:
        ratio = 0.0
    return {
        "collapsed": collapsed,
        "right_width": right_w,
        "right_ratio": ratio,
    }


def save_collapsed(collapsed: bool) -> None:
    s = _settings()
    s.setValue(_KEY_COLLAPSED, bool(collapsed))
    s.sync()


def save_right_size(right_w: int, total: int) -> None:
    """Persist absolute right width and ratio when user drags or toggles open."""
    if total <= 0 or right_w <= 0:
        return
    right_w = max(RIGHT_MIN, min(RIGHT_MAX, int(right_w)))
    ratio = float(right_w) / float(total)
    s = _settings()
    s.setValue(_KEY_RIGHT_W, right_w)
    s.setValue(_KEY_RIGHT_RATIO, ratio)
    s.sync()


def clamp_right_for_total(total: int, preferred: int, ratio: float = 0.0) -> int:
    """Pick a right width that fits ``total`` without crushing the left pane."""
    if total < LEFT_MIN + RIGHT_MIN:
        return max(0, total - LEFT_MIN)
    if ratio > 0.05:
        cand = int(round(total * ratio))
    else:
        cand = int(preferred) if preferred > 0 else RIGHT_DEFAULT
    cand = max(RIGHT_MIN, min(RIGHT_MAX, cand))
    if cand + LEFT_MIN > total:
        cand = max(RIGHT_MIN, total - LEFT_MIN)
    return cand


def load_app_left_width(app_id: str) -> Optional[int]:
    if not app_id:
        return None
    s = _settings()
    raw = s.value(_KEY_APP_LEFT.format(app_id=app_id), None)
    if raw is None:
        return None
    try:
        w = int(raw)
    except (TypeError, ValueError):
        return None
    return w if w >= 160 else None


def save_app_left_width(app_id: str, width: int) -> None:
    if not app_id or width < 160:
        return
    s = _settings()
    s.setValue(_KEY_APP_LEFT.format(app_id=app_id), int(width))
    s.sync()


def split_open_sizes(total: int, preferred_right: int, ratio: float = 0.0) -> Tuple[int, int]:
    right_w = clamp_right_for_total(total, preferred_right, ratio)
    left_w = max(LEFT_MIN, total - right_w)
    if left_w + right_w > total and total > 0:
        left_w = max(LEFT_MIN, total - right_w)
    return left_w, right_w
