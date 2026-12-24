"""本地后端和云端后端默认不共用数据目录。"""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.data_layout import default_data_root


def test_local_default_is_local_data(monkeypatch):
    monkeypatch.delenv("MELINA_BACKEND_ROLE", raising=False)
    root = default_data_root().replace("\\", "/")
    assert root.endswith("/local/data")


def test_cloud_default_is_net_backend_data(monkeypatch):
    monkeypatch.setenv("MELINA_BACKEND_ROLE", "cloud")
    root = default_data_root().replace("\\", "/")
    assert root.endswith("/net_backend/data")
    assert "/local/data" not in root
