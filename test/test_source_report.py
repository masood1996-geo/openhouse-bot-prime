from pathlib import Path

from openhouse.source_report import check_readme, source_report_data


ROOT = Path(__file__).resolve().parents[1]


def test_source_report_separates_catalogued_enabled_and_native_counts():
    report = source_report_data()

    assert report["catalogued"] == 139
    assert report["enabled_entries"] == 86
    assert report["enabled_crawlable_urls"] == 81
    assert report["native_catalogued"] == 18
    assert report["native_enabled"] == 17
    assert report["intake_only"] == 6
    assert report["by_city_or_region"] == {"Berlin": 139}


def test_readme_source_report_is_current():
    assert check_readme(ROOT / "README.md")
