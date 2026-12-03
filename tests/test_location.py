from job_to_team.location import classify_candidate_location, parse_location_scope


def test_parse_city_region_and_country():
    location = parse_location_scope("Hyderabad, Telangana, India")

    assert location.city == "Hyderabad"
    assert location.country == "India"


def test_parse_city_without_guessing_country():
    location = parse_location_scope("Hyderabad")

    assert location.city == "Hyderabad"
    assert location.country is None


def test_candidate_location_priority_uses_cited_evidence():
    target = parse_location_scope("Hyderabad, Telangana, India")

    assert classify_candidate_location("Hyderabad, India", "Location: Hyderabad, India", target) == "city"
    assert classify_candidate_location("Bengaluru, India", "Location: Bengaluru, India", target) == "country"
    assert classify_candidate_location("Austin, United States", "Location: Austin, United States", target) == "other"
    assert classify_candidate_location("Austin, United States", "Apple employee", target) == "unknown"