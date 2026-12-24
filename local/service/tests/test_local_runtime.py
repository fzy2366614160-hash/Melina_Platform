import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path.insert(0, os.path.join(_ROOT, "shared"))
sys.path.insert(0, os.path.join(_ROOT, "local"))

from local_data_pref import classify_data_dir, create_empty_data_dir, resolve_user_data_dir, save_preferred_dir
from local_runtime import apply_local_runtime, is_local_runtime, local_data_dir


def test_local_runtime_strips_tunnel(monkeypatch, tmp_path):
    monkeypatch.setenv("TUNNEL_PROXY_WS_URL", "ws://melina.com.cn/ws/tunnel-agent")
    monkeypatch.setenv("TUNNEL_AGENT_TOKEN", "secret")
    monkeypatch.setenv("LLM_BACKEND_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("MELINA_RUNTIME", raising=False)
    apply_local_runtime()
    assert is_local_runtime()
    assert os.environ["LLM_BACKEND_HOST"] == "127.0.0.1"
    assert "TUNNEL_PROXY_WS_URL" not in os.environ
    assert "TUNNEL_AGENT_TOKEN" not in os.environ
    assert os.environ["LLM_BACKEND_DATA_DIR"] == str(tmp_path)


def test_repo_lookup_uses_local_data(monkeypatch):
    monkeypatch.delenv("LLM_BACKEND_DATA_DIR", raising=False)
    monkeypatch.setenv("APPDATA", os.path.join(_ROOT, "local", "service", "tests"))
    resolved = resolve_user_data_dir(os.path.join(_ROOT, "local")).replace("\\", "/")
    assert resolved.endswith("/local/data")
    assert "AppData" not in resolved
    assert "Melina/data" not in resolved


def test_preferred_dir_overrides_repo(monkeypatch, tmp_path):
    monkeypatch.delenv("LLM_BACKEND_DATA_DIR", raising=False)
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    chosen = tmp_path / "notes"
    create_empty_data_dir(str(chosen))
    save_preferred_dir(str(chosen))
    assert local_data_dir() == str(chosen.resolve())


def _session(appdata, username: str) -> None:
    folder = appdata / "Melina"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "session.json").write_text(
        '{"username": "%s", "token": "t"}' % username,
        encoding="utf-8",
    )


def test_other_account_cannot_take_package(monkeypatch, tmp_path):
    appdata = tmp_path / "app"
    monkeypatch.setenv("APPDATA", str(appdata))
    monkeypatch.delenv("LLM_BACKEND_DATA_DIR", raising=False)
    _session(appdata, "alice")
    chosen = tmp_path / "notes"
    create_empty_data_dir(str(chosen))
    save_preferred_dir(str(chosen))
    assert local_data_dir() == str(chosen.resolve())
    _session(appdata, "bob")
    try:
        save_preferred_dir(str(chosen))
    except ValueError as exc:
        assert "alice" in str(exc)
    else:
        raise AssertionError("another account was allowed to save this package")
    assert local_data_dir() != str(chosen.resolve())


def test_data_dir_accepts_partial_and_renamed_layout(tmp_path):
    foreign = tmp_path / "photos"
    foreign.mkdir()
    (foreign / "trip.txt").write_text("x", encoding="utf-8")
    assert classify_data_dir(str(foreign)) == "foreign"
    try:
        save_preferred_dir(str(foreign))
    except ValueError:
        pass
    else:
        raise AssertionError("foreign folder was accepted")

    partial = tmp_path / "old"
    (partial / "english_learning").mkdir(parents=True)
    (partial / "brand_new_app").mkdir()
    assert classify_data_dir(str(partial)) == "ours"

    renamed = tmp_path / "renamed"
    meta = renamed / "_meta"
    meta.mkdir(parents=True)
    (meta / "layout_version.json").write_text('{"version": 9, "layout": "later"}', encoding="utf-8")
    (renamed / "some_future_table").mkdir()
    assert classify_data_dir(str(renamed)) == "ours"

    empty = tmp_path / "blank"
    empty.mkdir()
    assert classify_data_dir(str(empty)) == "empty"
    create_empty_data_dir(str(empty))
    assert classify_data_dir(str(empty)) == "ours"
    assert (empty / "_meta" / "layout_version.json").is_file()
