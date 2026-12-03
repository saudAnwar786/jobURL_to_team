from job_to_team import nodes
from job_to_team.models import CandidateBatch, JobDetails, SearchPlan


def test_title_only_page_requests_description_without_calling_llm(monkeypatch):
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    monkeypatch.setattr(
        nodes,
        "fetch_page",
        lambda url: {
            "url": url,
            "title": "Software Engineer - AI & Data Platforms - Jobs - Careers at Apple",
            "text": "Software Engineer - AI & Data Platforms - Jobs - Careers at Apple",
            "job_postings": [],
        },
    )
    monkeypatch.setattr(
        nodes,
        "_structured",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("LLM must not receive a title-only page")),
    )
    state = {
        "input_url": "https://jobs.apple.com/en-us/details/200696143/software-engineer-ai-data-platforms",
        "resolved_url": "https://jobs.apple.com/en-us/details/200696143/software-engineer-ai-data-platforms",
        "job_id": "200696143",
        "warnings": [],
        "errors": [],
    }

    result = nodes.extract_job_details(state)

    assert result["execution_status"] == "needs_job_description"
    assert any("TAVILY_API_KEY is not set" in warning for warning in result["warnings"])


def test_people_discovery_reports_missing_tavily_key(monkeypatch):
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)

    result = nodes.discover_people({"job_details": {"company": "Apple"}, "warnings": []})

    assert result["execution_status"] == "partial"
    assert "Set TAVILY_API_KEY in .env to research teams and discover people." in result["warnings"]
    assert result["final_results"]["job_posters"] == []


def test_explicit_role_organization_is_extracted_over_general_team_copy():
    text = (
        "The Applied Machine Learning team builds AI systems. "
        "This role sits in the Reliability & Platform Engineering organization, "
        "where you will build automation and deployment pipelines."
    )

    assert nodes._explicit_role_team(text) == "Reliability & Platform Engineering organization"


def test_explicit_posting_team_is_reported_as_medium_confidence_without_search(monkeypatch):
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)

    result = nodes.research_team(
        {
            "job_details": {
                "team": "Reliability & Platform Engineering organization",
                "source_url": "https://jobs.example.com/job/123",
            },
            "warnings": [],
        }
    )

    assert result["team_research"]["confidence"] == "medium"
    assert result["team_research"]["evidence_urls"] == ["https://jobs.example.com/job/123"]


def test_job_search_snippets_do_not_trigger_groq_extraction(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "configured")
    monkeypatch.setattr(
        nodes,
        "fetch_page",
        lambda url: {
            "url": url,
            "title": "Software Engineer - AI & Data Platforms - Jobs - Careers at Apple",
            "text": "Software Engineer - AI & Data Platforms - Jobs - Careers at Apple",
            "job_postings": [],
        },
    )
    monkeypatch.setattr(
        nodes,
        "web_search",
        lambda query, max_results: [
            {
                "title": "Searching for a Job",
                "url": "https://help.example.com/200696143",
                "content": "Unrelated job search guidance " * 40,
            },
            {
                "title": "Software Engineer - AI & Data Platforms",
                "url": "https://jobs.apple.com/en-us/details/200696143/software-engineer-ai-data-platforms",
                "content": "Role Number 200696143. Please enable JavaScript in your browser for best experience. " * 5,
            },
        ],
    )
    monkeypatch.setattr(
        nodes,
        "_structured",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("Snippets must not be sent to Groq")),
    )
    state = {
        "resolved_url": "https://jobs.apple.com/en-us/details/200696143/software-engineer-ai-data-platforms",
        "job_id": "200696143",
        "warnings": [],
        "errors": [],
    }

    result = nodes.extract_job_details(state)

    assert result["execution_status"] == "needs_job_description"
    assert any("substantive description text" in warning for warning in result["warnings"])


def test_groq_tool_refusal_requests_job_description(monkeypatch):
    monkeypatch.setattr(
        nodes,
        "fetch_page",
        lambda url: {
            "url": url,
            "title": "Example Engineer",
            "text": "Responsibilities: You will build platform tools. Requirements: " + ("Python experience. " * 30),
            "job_postings": [],
        },
    )
    monkeypatch.setattr(
        nodes,
        "_structured",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            RuntimeError("tool_use_failed: Tool choice is required, but model did not call a tool")
        ),
    )
    state = {
        "resolved_url": "https://jobs.example.com/job/123456",
        "job_id": "",
        "warnings": [],
        "errors": [],
    }

    result = nodes.extract_job_details(state)

    assert result["execution_status"] == "needs_job_description"
    assert result["errors"] == ["Paste the full job description to continue."]


def test_pasted_text_uses_page_title_for_missing_job_identity(monkeypatch):
    url = "https://jobs.apple.com/en-us/details/200696143/software-engineer-ai-data-platforms"
    monkeypatch.setattr(
        nodes,
        "fetch_page",
        lambda value: {
            "url": value,
            "title": "Software Engineer - AI & Data Platforms - Jobs - Careers at Apple",
            "text": "Software Engineer - AI & Data Platforms - Jobs - Careers at Apple",
            "job_postings": [],
        },
    )
    monkeypatch.setattr(
        nodes,
        "web_search",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("Pasted text should skip search fallback")),
    )
    captured = {}

    def extract(schema, system, content):
        captured["content"] = content
        return JobDetails(source_url=url)

    monkeypatch.setattr(nodes, "_structured", extract)
    state = {
        "resolved_url": url,
        "job_id": "200696143",
        "supplied_description": (
            "AI & Data Platforms supports generative AI.\n\n"
            "This role sits in the Reliability & Platform Engineering organization."
        ),
        "warnings": [],
        "errors": [],
    }

    result = nodes.extract_job_details(state)

    assert result["job_details"]["company"] == "Apple"
    assert result["job_details"]["title"] == "Software Engineer - AI & Data Platforms"
    assert result["job_details"]["team"] == "Reliability & Platform Engineering organization"
    assert "Page title: Software Engineer - AI & Data Platforms" in captured["content"]


def test_people_discovery_uses_deterministic_queries_when_groq_refuses(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "configured")
    monkeypatch.setattr(
        nodes,
        "_structured",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            RuntimeError("tool_use_failed: model returned text instead of structured output")
        ),
    )
    searched = []

    def search(query, max_results):
        searched.append(query)
        return []

    monkeypatch.setattr(nodes, "web_search", search)
    state = {
        "job_details": {
            "company": "Apple",
            "title": "Software Engineer - AI & Data Platforms",
            "location": "Hyderabad",
            "required_skills": ["Kubernetes", "AWS"],
        },
        "team_research": {"team": "Reliability & Platform Engineering"},
        "warnings": [],
    }

    result = nodes.discover_people(state)

    assert result["execution_status"] == "running"
    assert "engineers" in result["search_queries"]
    assert "job_posters" in result["search_queries"]
    assert any('"my team is hiring"' in query for query in searched)
    assert any("using deterministic search queries" in warning for warning in result["warnings"])


def test_structured_retries_json_mode_after_tool_choice_refusal(monkeypatch):
    calls = []

    class BoundModel:
        def __init__(self, mode):
            self.mode = mode

        def invoke(self, messages):
            calls.append(self.mode)
            if self.mode == "function_calling":
                raise RuntimeError("tool_use_failed: Tool choice is required")
            return JobDetails(company="Apple", title="Software Engineer", source_url="https://example.com/job")

    class FakeModel:
        def with_structured_output(self, schema, method="function_calling"):
            return BoundModel(method)

    monkeypatch.setattr(nodes, "_llm", lambda: FakeModel())

    result = nodes._structured(JobDetails, "Extract job facts.", "Apple Software Engineer")

    assert result.company == "Apple"
    assert calls == ["function_calling", "json_mode"]


def test_job_id_accepts_numeric_json_output():
    job = JobDetails.model_validate(
        {"company": "Apple", "title": "Engineer", "job_id": 200696143, "source_url": "https://example.com"}
    )

    assert job.job_id == "200696143"


def test_candidate_evidence_is_compacted_and_balanced_by_category():
    results = [
        {
            "search_category": category,
            "title": f"{category} result {index}",
            "url": f"https://example.com/{category}/{index}",
            "content": "evidence " * 200,
        }
        for category in ("engineers", "managers", "recruiters", "job_posters")
        for index in range(8)
    ]

    compact = nodes._compact_candidate_evidence(results)

    assert len(compact) == 16
    assert {item["search_category"] for item in compact} == {
        "engineers",
        "managers",
        "recruiters",
        "job_posters",
    }
    assert all(len(item["content"]) <= 700 for item in compact)


def test_candidate_verification_batches_by_category(monkeypatch):
    batches = []

    def verify(schema, system, content):
        batches.append(__import__("json").loads(content)["results"])
        return CandidateBatch(candidates=[])

    monkeypatch.setattr(nodes, "_structured", verify)
    results = [
        {
            "search_category": category,
            "title": f"{category} result {index}",
            "url": f"https://example.com/{category}/{index}",
            "content": "short evidence",
        }
        for category in ("engineers", "managers", "recruiters", "job_posters")
        for index in range(6)
    ]

    result = nodes.verify_and_rank(
        {
            "job_details": {"company": "Apple", "title": "Engineer"},
            "team_research": {},
            "search_results": results,
            "warnings": [],
        }
    )

    assert len(batches) == 4
    assert all(len(batch) == 4 for batch in batches)
    assert result["candidates"] == []


def test_failed_candidate_category_retries_each_result(monkeypatch):
    batch_sizes = []

    def verify(schema, system, content):
        results = __import__("json").loads(content)["results"]
        batch_sizes.append(len(results))
        if len(results) > 1:
            raise RuntimeError("batch response could not be parsed")
        return CandidateBatch(candidates=[])

    monkeypatch.setattr(nodes, "_structured", verify)
    results = [
        {
            "search_category": "job_posters",
            "title": f"Hiring post {index}",
            "url": f"https://example.com/posts/{index}",
            "content": "Short hiring evidence",
        }
        for index in range(4)
    ]

    result = nodes.verify_and_rank(
        {
            "job_details": {"company": "Apple", "title": "Engineer"},
            "team_research": {},
            "search_results": results,
            "warnings": [],
        }
    )

    assert batch_sizes == [4, 1, 1, 1, 1]
    assert result["warnings"] == []


def test_query_planning_rate_limit_uses_deterministic_searches(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "configured")
    monkeypatch.setattr(
        nodes,
        "_structured",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            RuntimeError("429 rate_limit_exceeded: tokens per day limit")
        ),
    )
    searched = []
    monkeypatch.setattr(nodes, "web_search", lambda query, max_results: searched.append(query) or [])

    result = nodes.discover_people(
        {
            "job_details": {
                "company": "Apple",
                "title": "Engineer",
                "location": "Hyderabad, India",
                "required_skills": [],
            },
            "team_research": {"team": "Platform Engineering"},
            "warnings": [],
        }
    )

    assert len(searched) == 16
    assert any("Groq rate limit reached" in warning for warning in result["warnings"])
    assert "Using deterministic search queries instead." in result["warnings"]


def test_verification_skips_model_calls_after_groq_rate_limit(monkeypatch):
    monkeypatch.setattr(
        nodes,
        "_structured",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("No Groq retry after quota limit")),
    )

    result = nodes.verify_and_rank(
        {
            "job_details": {"company": "Apple", "title": "Engineer"},
            "team_research": {},
            "search_results": [{"url": "https://example.com/result", "content": "Search evidence"}],
            "warnings": ["Groq rate limit reached; wait for quota reset."],
        }
    )

    assert result["candidates"] == []
    assert any("Candidate verification skipped" in warning for warning in result["warnings"])


def test_people_search_runs_city_then_country_then_team_queries(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "configured")
    monkeypatch.setattr(nodes, "_structured", lambda *args, **kwargs: SearchPlan())
    searched = []

    def search(query, max_results):
        searched.append(query)
        return [{"url": f"https://example.com/result/{len(searched)}", "content": "result"}]

    monkeypatch.setattr(nodes, "web_search", search)
    state = {
        "job_details": {
            "company": "Apple",
            "title": "Software Engineer - AI & Data Platforms",
            "location": "Hyderabad, Telangana, India",
            "required_skills": ["Kubernetes", "AWS"],
        },
        "team_research": {"team": "Reliability & Platform Engineering"},
        "warnings": [],
    }

    result = nodes.discover_people(state)

    assert len(searched) >= 12
    assert all("Hyderabad" in query for query in searched[:4])
    assert all("India" in query for query in searched[4:8])
    assert all("Reliability & Platform Engineering" in query for query in searched[8:12])
    stages = [item["location_stage"] for item in result["search_results"]]
    assert stages[:4] == ["city"] * 4
    assert stages[4:8] == ["country"] * 4
