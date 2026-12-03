from job_to_team.people import evidence_profile_urls, normalize_linkedin_profile_url, validate_and_select


def test_profile_url_requires_a_linkedin_profile_path():
    assert normalize_linkedin_profile_url("https://linkedin.com/in/jane-doe") == "https://www.linkedin.com/in/jane-doe/"
    assert normalize_linkedin_profile_url("https://in.linkedin.com/in/jane-doe") == "https://www.linkedin.com/in/jane-doe/"
    assert normalize_linkedin_profile_url("https://linkedin.com/posts/jane-doe") is None


def test_regional_linkedin_profile_is_recognized_from_result_evidence():
    regional_profile = "https://in.linkedin.com/in/jane-doe"

    assert regional_profile not in {"https://www.linkedin.com/in/jane-doe/"}
    assert "https://www.linkedin.com/in/jane-doe/" in evidence_profile_urls(
        [{"url": regional_profile, "title": "Jane Doe - LinkedIn", "content": "Engineer at Apple"}]
    )


def test_candidate_is_rejected_when_profile_url_is_not_in_evidence():
    candidate = {
        "name": "Jane Doe",
        "category": "engineer",
        "linkedin_url": "https://linkedin.com/in/jane-doe",
        "employment_status": "confirmed",
        "team_evidence": ["Search result mentions the team"],
        "source_urls": ["https://example.com/profile"],
        "role_relevance": 20,
        "technical_relevance": 10,
    }

    selected = validate_and_select([candidate], [{"url": "https://example.com/profile", "content": "No profile URL"}])

    assert selected["engineers"] == []


def test_candidate_requires_minimum_evidence_score():
    candidate = {
        "name": "Jane Doe",
        "category": "engineer",
        "linkedin_url": "https://linkedin.com/in/jane-doe/",
        "employment_status": "likely_current",
        "team_evidence": [],
        "source_urls": ["https://linkedin.com/in/jane-doe/"],
        "role_relevance": 20,
        "technical_relevance": 10,
    }

    selected = validate_and_select(
        [candidate],
        [{"url": "https://linkedin.com/in/jane-doe/", "content": "Jane Doe engineer"}],
    )

    assert selected["engineers"] == []


def test_job_poster_requires_a_public_hiring_post_source():
    post_url = "https://www.linkedin.com/posts/company_hiring-example"
    profile_url = "https://www.linkedin.com/in/jane-doe/"
    candidate = {
        "name": "Jane Doe",
        "category": "job_poster",
        "linkedin_url": profile_url,
        "employment_status": "confirmed",
        "team_evidence": ["My team is hiring engineers for the AI platform"],
        "source_urls": [post_url],
        "role_relevance": 20,
        "technical_relevance": 10,
    }
    results = [
        {
            "url": post_url,
            "search_category": "job_posters",
            "title": "My team is hiring engineers",
            "content": f"Jane Doe wrote: My team is hiring engineers for the AI platform. Profile: {profile_url}",
        }
    ]

    selected = validate_and_select([candidate], results)

    assert selected["job_posters"][0]["name"] == "Jane Doe"


def test_random_employee_is_not_accepted_as_job_poster():
    profile_url = "https://www.linkedin.com/in/jane-doe/"
    candidate = {
        "name": "Jane Doe",
        "category": "job_poster",
        "linkedin_url": profile_url,
        "employment_status": "confirmed",
        "team_evidence": ["Works on the team"],
        "source_urls": [profile_url],
        "role_relevance": 20,
        "technical_relevance": 10,
    }
    results = [{"url": profile_url, "title": "Jane Doe - Engineer", "content": profile_url}]

    selected = validate_and_select([candidate], results)

    assert selected["job_posters"] == []


def test_candidate_employer_must_match_the_job_company():
    profile_url = "https://www.linkedin.com/in/jane-doe/"
    official_url = "https://example.com/team"
    candidate = {
        "name": "Jane Doe",
        "current_title": "Software Engineer",
        "company": "Other Company",
        "category": "engineer",
        "linkedin_url": profile_url,
        "relevance_reason": "Works in a related area",
        "employment_status": "confirmed",
        "team_evidence": [],
        "source_urls": [profile_url, official_url],
        "role_relevance": 20,
        "technical_relevance": 10,
    }
    results = [
        {"url": profile_url, "title": "Jane Doe - Software Engineer at Acme", "content": profile_url},
        {"url": official_url, "title": "Acme Engineering", "content": "Acme team"},
    ]

    selected = validate_and_select([candidate], results, target_company="Acme")

    assert selected["engineers"] == []


def test_location_ranking_prefers_city_then_country_and_requires_relevance_elsewhere():
    results = []
    candidates = []
    people = [
        ("Hyderabad Engineer", "hyderabad-engineer", "Hyderabad, Telangana, India", []),
        ("Bengaluru Engineer", "bengaluru-engineer", "Bengaluru, Karnataka, India", []),
        (
            "Austin Team Engineer",
            "austin-team-engineer",
            "Austin, United States",
            ["Reliability Platform Engineering team"],
        ),
        ("Austin Unrelated Engineer", "austin-unrelated-engineer", "Austin, United States", []),
    ]
    for name, slug, location, team_evidence in people:
        profile = f"https://www.linkedin.com/in/{slug}/"
        detail = f"https://example.com/people/{slug}"
        results.extend(
            [
                {
                    "url": profile,
                    "title": f"{name} - Software Engineer at Apple",
                    "content": f"Location: {location}; Apple; {team_evidence}",
                },
                {
                    "url": detail,
                    "title": f"{name} at Apple",
                    "content": f"Location: {location}; Apple; {team_evidence}",
                },
            ]
        )
        candidates.append(
            {
                "name": name,
                "current_title": "Software Engineer",
                "company": "Apple",
                "location": location,
                "category": "engineer",
                "linkedin_url": profile,
                "relevance_reason": "Works on the target platform team",
                "employment_status": "confirmed",
                "team_evidence": team_evidence,
                "source_urls": [profile, detail],
                "role_relevance": 20,
                "technical_relevance": 10,
            }
        )

    selected = validate_and_select(
        candidates,
        results,
        target_company="Apple",
        target_location="Hyderabad, Telangana, India",
        target_team="Reliability & Platform Engineering organization",
        target_job_title="Software Engineer - AI & Data Platforms",
        target_job_id="200696143",
    )

    assert [person["name"] for person in selected["engineers"]] == [
        "Hyderabad Engineer",
        "Bengaluru Engineer",
        "Austin Team Engineer",
    ]
    assert [person["location_match"] for person in selected["engineers"]] == [
        "city",
        "country",
        "other",
    ]
