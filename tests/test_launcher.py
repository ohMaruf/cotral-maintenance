import os
import subprocess

import pytest

from cotral_maintenance import launcher


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    app = root / "app"
    (app / "src").mkdir(parents=True)
    (app / "src" / "main.ts").write_text("one")
    (app / ".gitignore").write_text("dist/\nnode_modules/\n")
    (app / "dist").mkdir()
    (app / "dist" / "main.js").write_text("built")
    (app / "node_modules").mkdir()
    (app / "node_modules" / "dep.js").write_text("dep")
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    monkeypatch.setitem(launcher.BUILDS, "dashboard", app)
    (app / ".node-version").write_text("24.22.2\n")
    return app


def test_the_stamp_covers_sources_not_builds_or_dependencies(project):
    names = {f.relative_to(project).as_posix() for f in launcher.source_files(project)}
    assert names == {".gitignore", ".node-version", "src/main.ts"}
    first = launcher.source_stamp(project)
    (project / "dist" / "main.js").write_text("rebuilt")
    (project / "node_modules" / "dep.js").write_text("updated")
    assert launcher.source_stamp(project) == first
    (project / "src" / "main.ts").write_text("two")
    assert launcher.source_stamp(project) != first
    (project / "src" / "new.ts").write_text("new")
    assert len(launcher.source_files(project)) == 4


def test_the_stamp_changes_with_the_node_version(project):
    first = launcher.source_stamp(project)
    (project / ".node-version").write_text("26.1.0\n")
    assert launcher.source_stamp(project) != first


def test_builds_whose_sources_did_not_change_are_skipped(project, monkeypatch):
    monkeypatch.setattr(launcher, "BUILDS", {"dashboard": project})
    (project / "dist" / launcher.MARKER).write_text(launcher.source_stamp(project) + "\n")
    monkeypatch.setattr(launcher, "_npm", lambda *a: pytest.fail("rebuilt"))
    assert launcher.build_apps() == []


def test_a_changed_source_is_rebuilt_and_stamped(project, monkeypatch):
    monkeypatch.setattr(launcher, "BUILDS", {"dashboard": project})
    monkeypatch.setattr(launcher.shutil, "which", lambda name: None)
    (project / "node_modules" / ".package-lock.json").write_text("{}")
    (project / "package-lock.json").write_text("{}")
    os.utime(project / "package-lock.json", (0, 0))
    calls = []
    monkeypatch.setattr(launcher, "_npm", lambda path, *args: calls.append(args))
    assert launcher.build_apps() == ["dashboard"]
    assert calls == [("run", "build")]
    assert launcher.built_stamp("dashboard") == launcher.source_stamp(project)


def test_windows_runs_npm_through_node_because_fnm_cannot_start_npm_cmd(project, monkeypatch, tmp_path):
    install = tmp_path / "installation"
    (install / "node_modules" / "npm" / "bin").mkdir(parents=True)
    (install / "node_modules" / "npm" / "bin" / "npm-cli.js").write_text("")
    seen = []

    def run(argv, cwd=launcher.REPO, check=True):
        seen.append(argv)
        return subprocess.CompletedProcess(argv, 0, str(install / "node.exe") + "\n", "")

    monkeypatch.setattr(launcher, "_run", run)
    assert launcher.npm_command("fnm", windows=True) == ["node", str(install / "node_modules" / "npm" / "bin" / "npm-cli.js")]
    assert seen == [["fnm", "exec", "--using=24.22.2", "--", "node", "-p", "process.execPath"]]
    assert launcher.npm_command("fnm", windows=False) == ["npm"]
