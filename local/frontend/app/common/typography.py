"""平台统一字号阶梯。

新改版表面请用下方「Platform scale」；遗留 FONT_XXL / FONT_H1(=30) 等仅兼容旧调用，
勿在 restyle 时继续扩散。
"""

from __future__ import annotations

from PySide2.QtGui import QFont

# --- Platform scale: 16 / 18 / 20 / 22 / 24 / 26 ---
# 主窗口和单词书、笔记都用这一档。不要再整体抬到 36，否则一张词卡就会占满屏幕。
FONT_XS = 16
FONT_BODY = 18
FONT_EMPH = 20
FONT_H3 = 22
FONT_H2 = 24
FONT_PAGE = 26

# --- Legacy aliases (do not use in new / restyled code) ---
FONT_XXL = 40  # 超大
FONT_XL = FONT_PAGE
FONT_H1 = FONT_PAGE
FONT_LG = FONT_H2
FONT_MD = FONT_BODY
FONT_SM = FONT_XS

FONT_FAMILY = "Microsoft YaHei UI"


def font(size: int, *, bold: bool = False, weight: int = -1) -> QFont:
    f = QFont(FONT_FAMILY)
    f.setPixelSize(size)
    if weight >= 0:
        f.setWeight(weight)
    elif bold:
        f.setBold(True)
    return f


def label_css(
    size: int,
    color: str,
    *,
    weight: int = 400,
    extra: str = "",
) -> str:
    w = ""
    if weight >= 700:
        w = "font-weight:700;"
    elif weight >= 600:
        w = "font-weight:600;"
    elif weight >= 500:
        w = "font-weight:500;"
    return (
        f"font-family:'{FONT_FAMILY}'; font-size:{size}px; color:{color}; "
        f"{w} background:transparent; border:none; {extra}"
    )


def input_css(
    size: int,
    color: str,
    bg: str,
    border: str,
    *,
    radius: int = 8,
    padding: str = "10px 12px",
) -> str:
    return (
        f"font-family:'{FONT_FAMILY}'; font-size:{size}px; color:{color}; "
        f"background:{bg}; border:1px solid {border}; border-radius:{radius}px; padding:{padding};"
    )


def button_css(
    size: int,
    color: str,
    *,
    bg: str = "transparent",
    border: str = "none",
    radius: int = 8,
    padding: str = "0px 12px",
) -> str:
    return (
        f"QPushButton {{ font-family:'{FONT_FAMILY}'; font-size:{size}px; color:{color}; "
        f"background:{bg}; border:{border}; border-radius:{radius}px; padding:{padding}; "
        f"min-height:36px; }}"
        f"QPushButton:hover {{ color:#E2E8F0; }}"
    )
