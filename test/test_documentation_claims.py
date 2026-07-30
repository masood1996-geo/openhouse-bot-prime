from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_license_badge_and_metadata_match_agpl_license():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    license_text = (ROOT / "LICENSE").read_text(encoding="utf-8")

    assert "GNU AFFERO GENERAL PUBLIC LICENSE" in license_text
    assert "License-AGPL_v3" in readme
    assert "License-MIT" not in readme
    assert 'license = "AGPL-3.0-only"' in pyproject


def test_readme_qualifies_state_machine_event_sourcing_and_uptime():
    readme = (ROOT / "README.md").read_text(encoding="utf-8").lower()

    assert "durable workflow state machine" in readme
    assert "not event sourcing" in readme
    assert "does not claim independently measured 24/7 uptime" in readme
    assert "no universal bypass claim" in readme
