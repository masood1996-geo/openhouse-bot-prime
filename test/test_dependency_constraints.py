from pathlib import Path


def test_firecrawl_dependency_matches_imported_client_api():
    root = Path(__file__).resolve().parents[1]
    pyproject = (root / "pyproject.toml").read_text(encoding="utf-8")
    setup = (root / "setup.py").read_text(encoding="utf-8")

    assert '"firecrawl-py>=4.13.0"' in pyproject
    assert "project metadata lives in pyproject.toml" in setup
    assert "install_requires" not in setup
