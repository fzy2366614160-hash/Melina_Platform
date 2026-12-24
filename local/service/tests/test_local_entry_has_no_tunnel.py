"""本地入口不挂隧道，云端入口才挂。"""

from pathlib import Path


def test_local_run_does_not_start_tunnel():
    root = Path(__file__).resolve().parents[3]
    text = (root / "local" / "backend.py").read_text(encoding="utf-8")
    assert "apply_local_runtime" in text
    assert "ws_tunnel_agent" not in text
    assert "_start_tunnel" not in text


def test_cloud_run_starts_tunnel():
    root = Path(__file__).resolve().parents[3]
    text = (root / "net_backend" / "run.py").read_text(encoding="utf-8")
    assert "MELINA_BACKEND_ROLE" in text
    assert "_start_tunnel" in text
    assert "ws_tunnel_agent" in text
