"""版本号和页面授权：管理员全开，测试/用户按目录收口。"""

from app.agent.shared_modules import load

pa = load("product_access")


def test_version_order():
    assert pa.version_ok("0.3.0", "0.3.0")
    assert pa.version_ok("0.4.0", "0.3.0")
    assert not pa.version_ok("0.2.9", "0.3.0")


def test_admin_sees_every_page():
    access = pa.resolve_access({"roles": ["admin"]})
    assert access["pages"] == pa.page_ids()
    assert "wordbooks" in access["tabs"]["english_learning"]


def test_tester_defaults_to_english():
    access = pa.resolve_access({"roles": ["tester"]})
    assert access["pages"] == ["home", "english_learning", "english_mini"]
    assert "spoken" in access["tabs"]["english_learning"]


def test_custom_pages_keep_home_and_drop_unknown():
    access = pa.resolve_access({
        "roles": ["user"],
        "pages": ["news", "not-a-page"],
        "tabs": {"english_learning": ["wordbooks", "nope"]},
    })
    assert access["pages"] == ["home", "news"]
    assert "english_learning" not in access["tabs"]


def test_empty_tab_list_keeps_the_whole_page():
    access = pa.resolve_access({
        "roles": ["user"],
        "pages": ["english_learning"],
        "tabs": {"english_learning": []},
    })
    assert access["tabs"]["english_learning"][0] == "home"
    assert "wordbooks" in access["tabs"]["english_learning"]


def test_old_viewer_role_becomes_user():
    assert pa.normalize_role(["viewer"]) == "user"
    assert pa.normalize_role(["user", "admin"]) == "admin"
