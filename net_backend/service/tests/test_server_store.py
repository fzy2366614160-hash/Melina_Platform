"""主页和版本只记在 server_store 里。"""

import importlib.util
from pathlib import Path


def _store_cls():
    path = Path(__file__).resolve().parents[3] / "melina" / "server_store.py"
    spec = importlib.util.spec_from_file_location("server_store", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module.ServerStore


def test_frontend_switch_and_release_catalog(tmp_path):
    site = tmp_path / "site"
    site.mkdir()
    (site / "index.html").write_text("<h1>home</h1>", encoding="utf-8")
    other = tmp_path / "other"
    other.mkdir()
    (other / "index.html").write_text("<h1>other</h1>", encoding="utf-8")
    store = _store_cls()(str(tmp_path / "server.sqlite"))
    store.ensure_default(str(site))
    assert store.active_path() == str(site.resolve())
    added = store.add_frontend("另一份主页", str(other))
    store.set_active_frontend(added["id"])
    assert store.active_path() == str(other.resolve())
    try:
        store.add_frontend("空目录", str(tmp_path))
    except ValueError as exc:
        assert "index.html" in str(exc)
    else:
        raise AssertionError("没有 index.html 的目录不该被接受")
    store.add_release("0.3.0", "Melina-0.3.0-win64.zip", "第一版", make_current=True)
    store.add_release("0.4.0", "Melina-0.4.0-win64.zip", "更新", make_current=True)
    catalog = store.catalog()
    assert catalog["ready"] is True
    assert catalog["version"] == "0.4.0"
    assert catalog["file"] == "Melina-0.4.0-win64.zip"
    assert [item["version"] for item in catalog["versions"]] == ["0.4.0", "0.3.0"]
    store.set_current_release("0.3.0")
    assert store.catalog()["version"] == "0.3.0"
