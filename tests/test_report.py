from job_to_team.report import build_report, render_report


def test_report_shows_city_country_and_team_search_order():
    report = build_report(
        {"job_details": {"company": "Apple", "location": "Hyderabad, Telangana, India"}}
    )

    assert report["location_search"] == {
        "city": "Hyderabad",
        "country": "India",
        "order": ["Hyderabad", "India", "team-wide"],
    }
    assert "Location search: Hyderabad > India > team-wide" in render_report(report)