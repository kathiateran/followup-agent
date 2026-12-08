"""Smoke test: confirms the project installs and the folders exist."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_package_imports():
    import followup_agent  # noqa: F401


def test_project_folders_exist():
    for folder in ("data", "prompts", "tests"):
        assert (ROOT / folder).is_dir(), f"missing {folder}/"


def test_env_file_is_ignored():
    gitignore = (ROOT / ".gitignore").read_text()
    assert ".env" in gitignore.splitlines()
