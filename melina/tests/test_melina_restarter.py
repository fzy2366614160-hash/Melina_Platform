"""新程序起不来时，重启脚本回到旧 exe。"""

import importlib.util
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("melina_restarter", ROOT / "scripts" / "melina_restarter.py")
restarter = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(restarter)


def test_failed_new_exe_rolls_back(tmp_path, monkeypatch):
    current = tmp_path / "Melina.exe"
    incoming = tmp_path / "incoming.exe"
    current.write_bytes(b"old-exe")
    incoming.write_bytes(b"new-exe")
    started = []

    monkeypatch.setenv("MELINA_DATA_DIR", str(tmp_path / "data"))
    result = restarter.apply_update(
        exe=str(current),
        incoming=str(incoming),
        health="http://127.0.0.1:9/health",
        stopper=lambda: None,
        starter=lambda path: started.append(Path(path).read_bytes()),
        checker=lambda url: False,
    )
    assert result["rolled_back"] is True
    assert current.read_bytes() == b"old-exe"
    assert started[-1] == b"old-exe"


def test_healthy_new_exe_stays(tmp_path, monkeypatch):
    current = tmp_path / "Melina.exe"
    incoming = tmp_path / "incoming.exe"
    current.write_bytes(b"old-exe")
    incoming.write_bytes(b"new-exe")
    started = []
    monkeypatch.setenv("MELINA_DATA_DIR", str(tmp_path / "data"))
    result = restarter.apply_update(
        exe=str(current),
        incoming=str(incoming),
        health="http://127.0.0.1:9/health",
        stopper=lambda: None,
        starter=lambda path: started.append(Path(path).read_bytes()),
        checker=lambda url: True,
    )
    assert result["ok"] is True
    assert current.read_bytes() == b"new-exe"
    assert started[-1] == b"new-exe"


def test_standalone_script_finds_sibling_data(tmp_path, monkeypatch):
    server = tmp_path / "melina"
    server.mkdir()
    script = server / "melina_restarter.py"
    script.write_text((ROOT / "scripts" / "melina_restarter.py").read_text(encoding="utf-8"), encoding="utf-8")
    (server / "Melina.exe").write_bytes(b"exe")
    (server / "data").mkdir()
    spec = importlib.util.spec_from_file_location("standalone_restarter", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.delenv("MELINA_DATA_DIR", raising=False)
    monkeypatch.delenv("MELINA_EXE", raising=False)
    assert os.path.abspath(module.data_dir()) == os.path.abspath(server / "data")
    assert os.path.abspath(module.current_exe()) == os.path.abspath(server / "Melina.exe")
    source = (ROOT / "scripts" / "melina_restarter.py").read_text(encoding="utf-8")
    assert "from settings import" not in source
    assert "import settings" not in source
