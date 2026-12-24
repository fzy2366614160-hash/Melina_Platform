"""四个应用各自有入口，旧入口已经拿掉。"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def test_four_app_entries_exist():
    assert (ROOT / "local" / "run.py").is_file()
    assert (ROOT / "net_backend" / "run.py").is_file()
    assert (ROOT / "melina" / "run.py").is_file()
    assert (ROOT / "app" / "run.py").is_file()
    assert (ROOT / "app" / "site" / "m.html").is_file()
    assert not (ROOT / "backend" / "run.py").exists()
    assert not (ROOT / "backend" / "run_cloud.py").exists()
    assert not (ROOT / "pyside" / "run.py").exists()
    assert not (ROOT / "melina" / "site" / "m.html").exists()
    assert (ROOT / "local" / "frontend" / "app" / "main.py").is_file()
    assert (ROOT / "local" / "data" / "notebook" / "workspace.json").is_file()
    assert (ROOT / "local" / "service" / "app" / "main.py").is_file()
    assert (ROOT / "net_backend" / "service" / "app" / "main.py").is_file()
    assert not (ROOT / "shared" / "service").exists()
    assert not (ROOT / "pyside").exists()
    assert not (ROOT / "backend").exists()
    assert not (ROOT / "proxy_server").exists()
