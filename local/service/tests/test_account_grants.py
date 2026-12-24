"""账号角色和页面授权写在原来的用户记录里。"""

from app.users.store import UserStore


def test_owner_admin_is_created_and_keeps_every_page(tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_ADMIN_USER", "owner")
    monkeypatch.setenv("LLM_ADMIN_PASSWORD", "secret1")
    monkeypatch.setenv("LLM_ADMIN_NAME", "我自己")
    store = UserStore(str(tmp_path / "users.json"))
    store.ensure_default_admin()
    admin = store.list_users()[0]
    assert admin["username"] == "owner"
    assert admin["role"] == "admin"
    assert "english_learning" in admin["pages"]
    assert "dog_watch" in admin["pages"]
    store.ensure_default_admin()
    assert len(store.list_users()) == 1


def test_tester_pages_can_be_narrowed(tmp_path):
    store = UserStore(str(tmp_path / "users.json"))
    created = store.create_user("ada", "secret1", roles=["tester"], display_name="Ada")
    assert created["role"] == "tester"
    assert created["pages"] == ["home", "english_learning", "english_mini"]
    updated = store.update_user(
        created["id"],
        pages=["english_learning"],
        tabs={"english_learning": ["wordbooks", "spoken"]},
    )
    assert updated["pages"] == ["home", "english_learning"]
    assert updated["tabs"]["english_learning"] == ["wordbooks", "spoken"]


def test_viewer_is_folded_into_user(tmp_path):
    store = UserStore(str(tmp_path / "users.json"))
    store.create_user("bea", "secret1", roles=["user"])
    data = store._repo.load()
    data["users"][0]["roles"] = ["viewer"]
    store._repo.save(data)
    store.normalize_roles()
    assert store.list_users()[0]["role"] == "user"
