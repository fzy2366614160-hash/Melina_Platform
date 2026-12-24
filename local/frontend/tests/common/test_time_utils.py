"""time_utils 单点收敛测试。"""

from __future__ import annotations

from datetime import datetime

from app.common.time_utils import now_iso


def test_now_iso_format():
    ts = now_iso()
    assert "T" in ts
    parsed = datetime.fromisoformat(ts)
    assert abs((parsed - datetime.now()).total_seconds()) < 5
