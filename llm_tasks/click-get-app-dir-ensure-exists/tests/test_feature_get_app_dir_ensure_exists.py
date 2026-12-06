import sys
import os
import pytest
import click


@pytest.fixture(autouse=True)
def isolate_app_dirs(tmp_path, monkeypatch):
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    monkeypatch.setattr(
        os.path,
        "expanduser",
        lambda path: path.replace("~", str(fake_home)) if path.startswith("~") else path,
    )
    monkeypatch.setenv("XDG_CONFIG_HOME", str(fake_home / ".config"))
    monkeypatch.setenv("APPDATA", str(fake_home / "AppData" / "Roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(fake_home / "AppData" / "Local"))
    return fake_home


def test_ensure_exists_false_does_not_create():
    app_dir = click.get_app_dir("Test App Nonexistent", ensure_exists=False)
    assert isinstance(app_dir, str)
    assert not os.path.exists(app_dir)


def test_ensure_exists_true_creates_dir():
    app_dir = click.get_app_dir("Test App Created", ensure_exists=True)
    assert isinstance(app_dir, str)
    assert os.path.isdir(app_dir)


def test_ensure_exists_true_is_idempotent():
    app_dir_1 = click.get_app_dir("Test App Idempotent", ensure_exists=True)
    assert os.path.isdir(app_dir_1)
    app_dir_2 = click.get_app_dir("Test App Idempotent", ensure_exists=True)
    assert app_dir_1 == app_dir_2
    assert os.path.isdir(app_dir_2)


def test_ensure_exists_true_force_posix():
    app_dir = click.get_app_dir(
        "Test Posix App", force_posix=True, ensure_exists=True
    )
    assert os.path.isdir(app_dir)
    assert os.path.basename(app_dir).startswith(".")


def test_ensure_exists_raises_on_file_conflict():
    app_dir = click.get_app_dir("Test Conflict App", ensure_exists=False)
    os.makedirs(os.path.dirname(app_dir), exist_ok=True)
    with open(app_dir, "w", encoding="utf-8") as f:
        f.write("conflict")
    with pytest.raises(OSError):
        click.get_app_dir("Test Conflict App", ensure_exists=True)


def test_ensure_exists_darwin(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    app_dir = click.get_app_dir("Test App", ensure_exists=True)
    expected = os.path.join(
        os.path.expanduser("~/Library/Application Support"), "Test App"
    )
    assert app_dir == expected
    assert os.path.isdir(app_dir)


def test_ensure_exists_linux(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    app_dir = click.get_app_dir("Test App", ensure_exists=True)
    expected = os.path.join(os.environ["XDG_CONFIG_HOME"], "test-app")
    assert app_dir == expected
    assert os.path.isdir(app_dir)
