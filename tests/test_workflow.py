from job_to_team import nodes
from job_to_team.workflow import create_workflow


def test_missing_job_details_stop_before_report_is_written(monkeypatch, tmp_path):
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    monkeypatch.setattr(
        nodes,
        "fetch_page",
        lambda url: {"url": url, "title": "Job title only", "text": "Job title only", "job_postings": []},
    )
    output_path = tmp_path / "report.json"

    result = create_workflow().invoke(
        {
            "input_url": "https://jobs.example.com/jobs/123456",
            "output_path": str(output_path),
            "warnings": [],
            "errors": [],
        }
    )

    assert result["execution_status"] == "needs_job_description"
    assert "report" not in result
    assert not output_path.exists()


def test_job_with_no_location_pauses_before_research(monkeypatch, tmp_path):
    monkeypatch.setattr(
        nodes,
        "fetch_page",
        lambda url: {
            "url": url,
            "title": "Software Engineer - Careers at Apple",
            "text": "Responsibilities: Build software. " * 20,
            "job_postings": [],
        },
    )
    monkeypatch.setattr(
        nodes,
        "_structured",
        lambda *args, **kwargs: nodes.JobDetails(
            company="Apple",
            title="Software Engineer",
            source_url="https://jobs.example.com/job/123",
        ),
    )
    output_path = tmp_path / "report.json"

    result = create_workflow().invoke(
        {
            "input_url": "https://jobs.example.com/job/123",
            "supplied_description": "Responsibilities: Build software. " * 10,
            "output_path": str(output_path),
            "warnings": [],
            "errors": [],
        }
    )

    assert result["execution_status"] == "needs_location"
    assert "location_override" not in result
    assert not output_path.exists()