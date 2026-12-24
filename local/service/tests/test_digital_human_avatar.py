"""上传视频生成数字人形象：任务状态会走到完成，失败会写回原因。"""

from __future__ import annotations

import os
import time

from app.digital_human.service import AvatarService


def _ready_runner(video: str, work: str, on_step=None) -> dict:
    del video
    if on_step:
        on_step("extracting", "正在从视频里提取人脸")
    os.makedirs(os.path.join(work, "assets"), exist_ok=True)
    with open(os.path.join(work, "assets", "combined_data.json.gz"), "wb") as handle:
        handle.write(b"pack")
    with open(os.path.join(work, "preview.jpg"), "wb") as handle:
        handle.write(b"jpg")
    return {"ok": True}


def test_avatar_job_becomes_ready(tmp_path) -> None:
    service = AvatarService(str(tmp_path), runner=_ready_runner)
    first = service.start("persona_abc", b"fake-video", ".mp4")
    assert first["status"] == "queued"
    deadline = time.time() + 3
    status = first
    while time.time() < deadline and status["status"] not in ("ready", "failed"):
        time.sleep(0.05)
        status = service.status("persona_abc")
    assert status["ready"] is True
    assert status["step"] == "数字人形象已生成"
    assert os.path.isfile(service.preview_path("persona_abc"))


def test_avatar_job_records_failure(tmp_path) -> None:
    def fail(video: str, work: str, on_step=None) -> dict:
        del video, work, on_step
        return {"ok": False, "error": "视频里没有脸"}

    service = AvatarService(str(tmp_path), runner=fail)
    service.start("persona_abc", b"fake-video")
    deadline = time.time() + 3
    status = {"status": "queued"}
    while time.time() < deadline and status["status"] not in ("ready", "failed"):
        time.sleep(0.05)
        status = service.status("persona_abc")
    assert status["status"] == "failed"
    assert "没有脸" in status["error"]
    assert status["ready"] is False


def test_missing_video_does_not_start_engine() -> None:
    import sys

    shared = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "shared"))
    sys.path.insert(0, shared)
    import dh_live

    result = dh_live.prepare_avatar(os.path.join(os.path.dirname(__file__), "no-such-face.mp4"), os.path.dirname(__file__))
    assert result["ok"] is False
    assert "找不到" in result["error"]
