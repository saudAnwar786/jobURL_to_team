import re
from typing import Any, Dict, Iterable, List, Optional
from urllib.parse import urlparse

from job_to_team.location import (
    LOCATION_PRIORITY,
    LocationScope,
    classify_candidate_location,
)


LINKEDIN_PROFILE_RE = re.compile(
    r"https?://(?:[A-Za-z0-9-]+\.)*linkedin\.com/in/[A-Za-z0-9_%.-]+/?",
    re.IGNORECASE,
)


def normalize_linkedin_profile_url(value: str) -> Optional[str]:
    candidate = value.strip().rstrip(".,);]")
    parsed = urlparse(candidate)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in {"http", "https"} or (
        host != "linkedin.com" and not host.endswith(".linkedin.com")
    ):
        return None
    if not re.fullmatch(r"/in/[A-Za-z0-9_%.-]+/?", parsed.path, re.IGNORECASE):
        return None
    return f"https://www.linkedin.com{parsed.path.rstrip('/')}/"


def evidence_profile_urls(results: Iterable[Dict[str, Any]]) -> set:
    urls = set()
    for result in results:
        text = " ".join(str(result.get(key, "")) for key in ("url", "title", "content"))
        for match in LINKEDIN_PROFILE_RE.findall(text):
            normalized = normalize_linkedin_profile_url(match)
            if normalized:
                urls.add(normalized)
    return urls


def _normalized_text(value: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", value.casefold()))


def _has_supported_name(candidate: Dict[str, Any], results: Iterable[Dict[str, Any]]) -> bool:
    name = _normalized_text(str(candidate.get("name", "")))
    corpus = _normalized_text(
        " ".join(
            " ".join(str(result.get(key, "")) for key in ("url", "title", "content"))
            for result in results
        )
    )
    return bool(name) and name in corpus


def _has_supported_company(
    candidate: Dict[str, Any], results: Iterable[Dict[str, Any]], target_company: str
) -> bool:
    suffixes = {"inc", "incorporated", "corp", "corporation", "limited", "ltd", "llc", "plc", "company", "co"}
    target_tokens = set(_normalized_text(target_company).split()) - suffixes
    candidate_tokens = set(_normalized_text(str(candidate.get("company", ""))).split())
    corpus = _normalized_text(
        " ".join(
            " ".join(str(result.get(key, "")) for key in ("url", "title", "content"))
            for result in results
        )
    )
    return bool(target_tokens) and target_tokens.issubset(candidate_tokens) and all(
        token in corpus for token in target_tokens
    )


def _has_supported_team_evidence(candidate: Dict[str, Any], results: Iterable[Dict[str, Any]]) -> bool:
    corpus = _normalized_text(
        " ".join(str(result.get("title", "")) + " " + str(result.get("content", "")) for result in results)
    )
    for evidence in candidate.get("team_evidence", []):
        quote = _normalized_text(str(evidence))
        if len(quote.split()) >= 4 and quote in corpus:
            return True
    return False


def _supports_target_team(candidate: Dict[str, Any], target_team: Optional[str]) -> bool:
    if not target_team:
        return False
    meaningful = set(_normalized_text(target_team).split()) - {
        "and", "the", "team", "organization", "engineering", "group"
    }
    if not meaningful:
        return False
    evidence = _normalized_text(" ".join(str(item) for item in candidate.get("team_evidence", [])))
    return meaningful.issubset(set(evidence.split()))


def _supports_job_scope(
    results: Iterable[Dict[str, Any]],
    target: LocationScope,
    job_title: Optional[str],
    job_id: Optional[str],
) -> bool:
    location_terms = {
        term
        for value in (target.city, target.country)
        if value
        for term in _normalized_text(value).split()
    }
    title_terms = set(_normalized_text(job_title or "").split())
    title_terms -= {"software", "engineer", "engineering", "senior", "junior"}
    for result in results:
        text = _normalized_text(
            " ".join(str(result.get(key, "")) for key in ("title", "url", "content"))
        )
        has_location = bool(location_terms) and any(term in text.split() for term in location_terms)
        has_job_reference = bool(job_id and job_id.casefold() in text) or (
            bool(title_terms) and len(title_terms.intersection(text.split())) >= min(2, len(title_terms))
        )
        if has_location and has_job_reference:
            return True
    return False


def score_candidate(candidate: Dict[str, Any], team_evidence_supported: Optional[bool] = None) -> int:
    status_points = {
        "confirmed": 25,
        "likely_current": 18,
        "unknown": 5,
        "former": 0,
    }.get(candidate.get("employment_status"), 0)
    if team_evidence_supported is None:
        team_evidence_supported = bool(candidate.get("team_evidence"))
    team_points = 35 if team_evidence_supported else 0
    source_count = len(set(candidate.get("source_urls", [])))
    source_points = 10 if source_count >= 2 else 5 if source_count == 1 else 0
    return min(
        100,
        team_points
        + status_points
        + int(candidate.get("role_relevance", 0))
        + int(candidate.get("technical_relevance", 0))
        + source_points,
    )


def validate_and_select(
    candidates: Iterable[Dict[str, Any]],
    results: List[Dict[str, Any]],
    target_company: Optional[str] = None,
    target_location: Optional[str] = None,
    target_team: Optional[str] = None,
    target_job_title: Optional[str] = None,
    target_job_id: Optional[str] = None,
) -> Dict[str, List[Dict[str, Any]]]:
    allowed_profiles = evidence_profile_urls(results)
    allowed_sources = {item.get("url") for item in results if item.get("url")}
    hiring_post_sources = {
        item.get("url")
        for item in results
        if item.get("url")
        and item.get("search_category") == "job_posters"
        and re.search(
            r"my team is hiring|we are hiring|we're hiring|hiring for|looking for .* (engineer|developer)",
            " ".join((str(item.get("title", "")), str(item.get("content", "")))),
            re.IGNORECASE,
        )
    }
    selected: Dict[str, List[Dict[str, Any]]] = {
        "recruiters": [],
        "managers": [],
        "engineers": [],
        "job_posters": [],
    }
    seen = set()
    caps = {"recruiter": 1, "manager": 2, "engineer": 4, "job_poster": 3}
    location_scope = LocationScope(raw="", city=None, country=None)
    if target_location:
        from job_to_team.location import parse_location_scope

        location_scope = parse_location_scope(target_location)
    category_names = {
        "recruiter": "recruiters",
        "manager": "managers",
        "engineer": "engineers",
        "job_poster": "job_posters",
    }

    for candidate in candidates:
        category = candidate.get("category")
        key = category_names.get(category)
        profile = normalize_linkedin_profile_url(candidate.get("linkedin_url", ""))
        sources = [url for url in candidate.get("source_urls", []) if url in allowed_sources]
        cited_results = [item for item in results if item.get("url") in sources]
        profile_is_cited = profile in evidence_profile_urls(cited_results) if profile else False
        team_evidence_supported = _has_supported_team_evidence(candidate, cited_results)
        location_match = classify_candidate_location(
            candidate.get("location"),
            " ".join(
                " ".join(str(item.get(key, "")) for key in ("title", "content"))
                for item in cited_results
            ),
            location_scope,
        )
        same_team = team_evidence_supported and _supports_target_team(candidate, target_team)
        job_scope = _supports_job_scope(cited_results, location_scope, target_job_title, target_job_id)
        score = score_candidate(candidate, team_evidence_supported)
        identity = profile.casefold() if profile else ""
        if (
            not key
            or not profile
            or profile not in allowed_profiles
            or not profile_is_cited
            or not _has_supported_name(candidate, cited_results)
            or (
                target_company
                and not _has_supported_company(candidate, cited_results, target_company)
            )
            or candidate.get("employment_status") == "former"
            or score < 65
            or not sources
            or (location_match == "other" and not same_team and not job_scope)
            or (candidate.get("team_evidence") and not team_evidence_supported and score < 65)
            or (category == "job_poster" and not set(sources).intersection(hiring_post_sources))
            or identity in seen
            or len(selected[key]) >= caps[category]
        ):
            continue
        seen.add(identity)
        selected[key].append(
            {
                **candidate,
                "linkedin_url": profile,
                "source_urls": sources,
                "location_match": location_match,
                "confidence_score": score,
            }
        )

    for values in selected.values():
        values.sort(
            key=lambda person: (
                LOCATION_PRIORITY.get(person["location_match"], LOCATION_PRIORITY["unknown"]),
                -person["confidence_score"],
            )
        )
    return selected
