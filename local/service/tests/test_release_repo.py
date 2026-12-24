"""安装包只进 releases 仓库。"""

from pathlib import Path

from app.releases.store import ReleaseRepo, package_name


def test_publish_catalog_and_reject_bad_names(tmp_path: Path):
    repo = ReleaseRepo(str(tmp_path / "releases"))
    source = tmp_path / "built.zip"
    source.write_bytes(b"zip")
    repo.add_zip("0.3.0", "第一版", str(source))
    repo.add_zip("0.4.0", "更新", str(source))
    catalog = repo.catalog()
    assert catalog["ready"] is True
    assert catalog["version"] == "0.4.0"
    assert catalog["file"] == "Melina-0.4.0-win64.zip"
    assert repo.file_path(catalog["file"])
    assert repo.file_path("../secrets.zip") is None
    repo.set_current("0.3.0")
    assert repo.catalog()["version"] == "0.3.0"
    try:
        package_name("../x")
    except ValueError:
        pass
    else:
        raise AssertionError("非法版本号应该被拒绝")
