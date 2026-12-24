"""关闭窗口不等网络；本地安装包和普通客户端看各自的更新。"""

import threading
import time

from app.common.app_update import pending_update
from app.common.auth_gate import local_install_allowed


def test_quit_flush_does_not_wait_for_the_network(tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_BACKEND_DATA_DIR", str(tmp_path))
    from app.common.storage import JsonStorage

    storage = JsonStorage(str(tmp_path))
    started = threading.Event()
    release = threading.Event()

    def slow(_data):
        started.set()
        release.wait(2)

    storage._el_write_now = slow
    began = time.perf_counter()
    storage.flush_english_learning_workspace({"version": 3, "words": [{"lemma": "apple"}]})
    elapsed = time.perf_counter() - began
    assert elapsed < 0.5
    assert started.wait(2)
    release.set()
    thread = storage._el_save_thread
    assert thread is not None
    thread.join(3)
    assert not thread.is_alive()


def test_local_package_uses_its_own_catalog_entry():
    catalog = {
        "ready": True,
        "version": "0.3.1",
        "file": "Melina-0.3.1-win64.zip",
        "local": {
            "ready": True,
            "version": "0.9.0",
            "file": "MelinaLocal-0.9.0-win64.zip",
        },
    }
    assert pending_update(catalog, local_install=False, current="0.3.0") == (
        "0.3.1",
        "Melina-0.3.1-win64.zip",
    )
    assert pending_update(catalog, local_install=True, current="0.3.0") == (
        "0.9.0",
        "MelinaLocal-0.9.0-win64.zip",
    )
    assert pending_update(catalog, local_install=True, current="0.9.0") is None


def test_local_install_requires_the_grant():
    assert local_install_allowed({"role": "admin", "local_backend": "remote"})
    assert local_install_allowed({"role": "tester", "local_backend": "granted"})
    assert not local_install_allowed({"role": "tester", "local_backend": "remote"})


def test_local_package_root_is_the_folder_with_the_backend(tmp_path, monkeypatch):
    from app.common import runtime_mode

    root = tmp_path / "MelinaLocal"
    (root / "backend").mkdir(parents=True)
    (root / "backend" / "MelinaBackend.exe").write_bytes(b"x")
    (root / "frontend").mkdir()
    monkeypatch.setattr(runtime_mode, "executable_dir", lambda: str(root / "frontend"))
    assert runtime_mode.local_package_root() == str(root)
