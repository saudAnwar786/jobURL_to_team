import pytest

from job_to_team.url_resolver import resolve_job_url


def test_linkedin_search_results_extracts_job_id():
    result = resolve_job_url("https://www.linkedin.com/jobs/search-results/?currentJobId=4485126307")

    assert result["platform"] == "LinkedIn"
    assert result["url_type"] == "indirect"
    assert result["job_id"] == "4485126307"


def test_direct_careers_url_extracts_requisition_id():
    result = resolve_job_url("https://jobs.example.com/careers/REQ-123456")

    assert result["url_type"] == "direct"
    assert result["job_id"] == "REQ-123456"


def test_invalid_url_is_rejected():
    with pytest.raises(ValueError):
        resolve_job_url("linkedin.com/jobs/view/123")
