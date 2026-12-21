import zipfile

from cotral_maintenance import launcher


def test_tag_follows_the_project_version():
    assert launcher.tag() == f"v{launcher.version()}"
    assert launcher.version().count(".") == 2


def test_unpack_replaces_the_build_and_marks_its_release(tmp_path, monkeypatch):
    monkeypatch.setitem(launcher.BUILDS, "dashboard", tmp_path)
    old = tmp_path / "dist"
    old.mkdir()
    (old / "stale.js").write_text("old")
    archive = tmp_path / "build.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("index.html", "<html></html>")
        z.writestr("assets/app.js", "app")

    launcher.unpack("dashboard", archive, "v9.9.9")

    assert not (old / "stale.js").exists()
    assert (old / "index.html").read_text() == "<html></html>"
    assert (old / "assets" / "app.js").is_file()
    assert launcher.installed("dashboard") == "v9.9.9"
    assert not (tmp_path / "dist.partial").exists()


def test_download_skips_builds_already_at_this_release(tmp_path, monkeypatch):
    for build in launcher.BUILDS:
        monkeypatch.setitem(launcher.BUILDS, build, tmp_path / build)
        (tmp_path / build / "dist").mkdir(parents=True)
        (tmp_path / build / "dist" / launcher.MARKER).write_text(launcher.tag())
    monkeypatch.setattr(launcher.requests, "get", lambda *a, **k: (_ for _ in ()).throw(AssertionError("fetched")))

    assert launcher.download_builds() is False
