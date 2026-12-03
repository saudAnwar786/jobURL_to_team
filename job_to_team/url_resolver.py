import re
from typing import Dict, Optional
from urllib.parse import parse_qs, urlparse, urlunparse


JOB_ID_PATTERNS = (
    re.compile(r"/jobs/view/(\d+)", re.IGNORECASE),
    re.compile(r"/details/([A-Za-z0-9-]+)", re.IGNORECASE),
    re.compile(r"/(?:job|jobs|position|positions)/([A-Za-z0-9-]+)", re.IGNORECASE),
    re.compile(r"/(?:careers/)?([A-Za-z0-9-]{6,})/?$", re.IGNORECASE),
)


def resolve_job_url(value: str) -> Dict[str, Optional[str]]:
    parsed = urlparse(value.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Enter a complete job URL beginning with http:// or https://.")

    host = parsed.hostname.lower().removeprefix("www.")
    path = parsed.path or "/"
    query = parse_qs(parsed.query)
    job_id = query.get("currentJobId", [None])[0] or query.get("jobId", [None])[0]
    if not job_id:
        for pattern in JOB_ID_PATTERNS:
            match = pattern.search(path)
            if match:
                job_id = match.group(1)
                break

    if "linkedin.com" in host:
        platform = "LinkedIn"
        url_type = "indirect" if "search-results" in path or "currentJobId" in query else "direct"
    elif "greenhouse.io" in host or "boards.greenhouse" in host:
        platform = "Greenhouse"
        url_type = "direct"
    elif "lever.co" in host:
        platform = "Lever"
        url_type = "direct"
    elif "ashbyhq.com" in host:
        platform = "Ashby"
        url_type = "direct"
    elif "myworkdayjobs.com" in host or "workday" in host:
        platform = "Workday"
        url_type = "direct"
    else:
        platform = "Company careers"
        url_type = "direct"

    normalized = urlunparse((parsed.scheme, parsed.netloc, path, "", parsed.query, ""))
    return {
        "platform": platform,
        "url_type": url_type,
        "job_id": job_id,
        "normalized_url": normalized,
    }
