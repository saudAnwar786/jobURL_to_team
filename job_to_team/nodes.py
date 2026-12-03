import json
import os
import re
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from langchain_groq import ChatGroq

from job_to_team.models import CandidateBatch, JobDetails, SearchPlan, TeamResearch
from job_to_team.location import parse_location_scope
from job_to_team.people import validate_and_select
from job_to_team.tools import fetch_page, web_search


JOB_DESCRIPTION_MARKERS = (
    "responsibilities",
    "minimum qualifications",
    "preferred qualifications",
    "required qualifications",
    "requirements",
    "you will",
    "your responsibilities",
    "what you'll do",
    "job description",
)


def _explicit_role_team(text: str):
    match = re.search(
        r"\bthis role\s+(?:sits|is)\s+(?:in|within)\s+(?:the\s+)?([^,.;\n]{3,120})",
        text,
        re.IGNORECASE,
    )
    return match.group(1).strip() if match else None


def _job_title_from_page_title(page_title: str):
    title = re.sub(r"\s+-\s+Jobs\s+-\s+Careers at .+$", "", page_title, flags=re.IGNORECASE)
    title = re.sub(r"\s+-\s+Careers at .+$", "", title, flags=re.IGNORECASE)
    return title.strip() if title != page_title else None


def _company_from_page_title(page_title: str):
    match = re.search(r"\bCareers at\s+([^|]+?)\s*$", page_title, re.IGNORECASE)
    return match.group(1).strip(" -") if match else None


def _matching_job_search_results(results: List[Dict[str, Any]], job_id: str, page_title: str):
    title_terms = {
        term
        for term in re.findall(r"[a-z0-9]+", page_title.casefold())
        if term not in {"jobs", "job", "careers", "career", "at"}
    }
    matching = []
    for result in results:
        content = str(result.get("raw_content") or result.get("content") or "")
        result_text = " ".join(
            str(result.get(key, "")) for key in ("title", "url", "content", "raw_content")
        ).casefold()
        content_lower = content.casefold()
        result_terms = set(re.findall(r"[a-z0-9]+", result_text))
        title_matches = len(title_terms.intersection(result_terms))
        if (
            job_id.casefold() in result_text
            and title_matches >= min(3, len(title_terms))
            and len(content) >= 200
            and any(marker in content_lower for marker in JOB_DESCRIPTION_MARKERS)
        ):
            matching.append(result)
    return matching


def _compact_candidate_evidence(results: List[Dict[str, Any]], per_category: int = 4) -> List[Dict[str, Any]]:
    categories = ("engineers", "managers", "recruiters", "job_posters")
    compact = []
    seen = set()
    for category in categories:
        count = 0
        for result in results:
            if result.get("search_category") != category or not result.get("url"):
                continue
            if result["url"] in seen:
                continue
            compact.append(
                {
                    "search_category": category,
                    "title": result.get("title", "")[:240],
                    "url": result["url"],
                    "content": (result.get("content") or "")[:700],
                }
            )
            seen.add(result["url"])
            count += 1
            if count >= per_category:
                break

    for result in results:
        if len(compact) >= per_category * len(categories) + 4:
            break
        if result.get("search_category") in categories:
            continue
        if not result.get("url") or result["url"] in seen:
            continue
        compact.append(
            {
                "title": result.get("title", "")[:240],
                "url": result["url"],
                "content": (result.get("content") or "")[:700],
            }
        )
        seen.add(result["url"])
    return compact


def _staged_people_queries(
    company: str,
    title: str,
    location: str,
    skills: str,
    team_name: str,
    planned_queries: Dict[str, List[str]],
) -> Dict[str, Dict[str, List[str]]]:
    scope = parse_location_scope(location)
    stages: Dict[str, Dict[str, List[str]]] = {
        category: {"city": [], "country": [], "team": [], "general": []}
        for category in ("engineers", "managers", "recruiters", "job_posters")
    }
    role_queries = {
        "engineers": lambda place: f'site:linkedin.com/in "{company}" "{title}" "{place}" {skills}',
        "managers": lambda place: f'site:linkedin.com/in "{company}" "engineering manager" "{team_name}" "{place}"',
        "recruiters": lambda place: f'site:linkedin.com/in "{company}" "technical recruiter" "{place}" {title}',
        "job_posters": lambda place: f'site:linkedin.com/posts "{company}" "{title}" "{place}" ("my team is hiring" OR "we are hiring" OR hiring)',
    }
    for category, build_query in role_queries.items():
        if scope.city:
            stages[category]["city"].append(build_query(scope.city))
        if scope.country and _normalized_location(scope.country) != _normalized_location(scope.city or ""):
            stages[category]["country"].append(build_query(scope.country))

    if team_name:
        stages["engineers"]["team"].append(
            f'site:linkedin.com/in "{company}" "{team_name}" {skills}'
        )
        stages["managers"]["team"].append(
            f'site:linkedin.com/in "{company}" "{team_name}" "engineering manager"'
        )
        stages["recruiters"]["team"].append(
            f'site:linkedin.com/in "{company}" "technical recruiter" "{team_name}" "{title}"'
        )
        stages["job_posters"]["team"].append(
            f'site:linkedin.com/posts "{company}" "{team_name}" "{title}" ("my team is hiring" OR "we are hiring" OR hiring)'
        )

    fallback = {
        "engineers": f'site:linkedin.com/in "{company}" "{title}" {location} {skills}',
        "managers": f'site:linkedin.com/in "{company}" engineering manager {team_name} {location}',
        "recruiters": f'site:linkedin.com/in "{company}" technical recruiter {location}',
        "job_posters": f'site:linkedin.com/posts "{company}" "{title}" hiring',
    }
    for category in stages:
        extras = (planned_queries.get(category) or [])[:1] + [fallback[category]]
        stages[category]["general"] = list(dict.fromkeys(extras))
    return stages


def _normalized_location(value: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", value.casefold()))


def _llm():
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError("GROQ_API_KEY is not set. Add it to your .env file.")
    return ChatGroq(
        model=os.getenv("GROQ_MODEL", "openai/gpt-oss-20b"),
        temperature=0,
        api_key=api_key,
    )


def _structured(schema: Any, system: str, content: str) -> Any:
    llm = _llm()
    messages = [("system", system), ("human", content)]
    try:
        return llm.with_structured_output(schema).invoke(messages)
    except Exception as error:
        error_text = str(error).casefold()
        if "tool_use_failed" not in error_text and "tool choice is required" not in error_text:
            raise
        json_system = (
            system
            + " Return only a valid JSON object matching this schema: "
            + json.dumps(schema.model_json_schema(), ensure_ascii=True)
        )
        return llm.with_structured_output(schema, method="json_mode").invoke(
            [("system", json_system), ("human", content)]
        )


def _groq_rate_limit_warning(error: Exception) -> Optional[str]:
    message = str(error).casefold()
    if "429" not in message and "rate limit" not in message and "rate_limit_exceeded" not in message:
        return None
    return "Groq rate limit reached; wait for quota reset or change GROQ_MODEL. Unverified candidates will be excluded."


def resolve_job_url(state: Dict[str, Any]) -> Dict[str, Any]:
    from job_to_team.url_resolver import resolve_job_url as parse_url

    try:
        resolved = parse_url(state.get("input_url", ""))
    except ValueError as error:
        return {
            "execution_status": "invalid_url",
            "errors": list(state.get("errors", [])) + [str(error)],
        }
    return {
        "platform": resolved["platform"],
        "url_type": resolved["url_type"],
        "job_id": resolved["job_id"] or "",
        "resolved_url": resolved["normalized_url"],
        "execution_status": "running",
    }


def extract_job_details(state: Dict[str, Any]) -> Dict[str, Any]:
    if state.get("execution_status") == "invalid_url":
        return {}
    if state.get("job_details") and state.get("location_override"):
        job = dict(state["job_details"])
        job["location"] = state["location_override"]
        return {"job_details": job, "execution_status": "running"}

    warnings = list(state.get("warnings", []))
    page = fetch_page(state["resolved_url"])
    page_body = (page.get("text") or "").strip()
    job_postings = page.get("job_postings", [])
    source_text = "\n".join(
        [page.get("title", ""), page_body, json.dumps(job_postings)]
    )
    source_urls = [page.get("url") or state["resolved_url"]]
    page_body_lower = page_body.casefold()
    has_job_content = bool(job_postings) or (
        len(page_body) >= 300
        and any(marker in page_body_lower for marker in JOB_DESCRIPTION_MARKERS)
    )
    supplied = state.get("supplied_description", "").strip()
    if not has_job_content and not supplied:
        if state.get("job_id"):
            try:
                host = urlparse(state["resolved_url"]).hostname or ""
                search_results = web_search(
                    f'site:{host} "{state["job_id"]}"', max_results=5
                )
                relevant_results = _matching_job_search_results(
                    search_results, state["job_id"], page.get("title", "")
                )
                fallback_text = "\n".join(
                    f'{result["title"]} {result["url"]} {result["content"]}' for result in search_results
                )
                if relevant_results:
                    fallback_text = "\n".join(
                        f'{result["title"]} {result["url"]} '
                        f'{result.get("raw_content") or result.get("content", "")}'
                        for result in relevant_results
                    )
                    source_text += "\n" + fallback_text
                    source_urls.extend(result["url"] for result in relevant_results if result.get("url"))
                    has_job_content = True
                else:
                    warnings.append(
                        "Job-ID search did not find a matching result with substantive description text."
                    )
            except Exception as error:
                warnings.append(f"Job search fallback was unavailable: {error}")

    if supplied:
        source_text = "\n".join(
            part
            for part in (
                f"Page title: {page.get('title', '')}" if page.get("title") else "",
                f"Job ID: {state.get('job_id')}" if state.get("job_id") else "",
                supplied,
            )
            if part
        )
        has_job_content = len(supplied) >= 80
    if not has_job_content:
        return {
            "execution_status": "needs_job_description",
            "warnings": warnings,
            "errors": list(state.get("errors", []))
            + ["Could not retrieve enough job details. Paste the job description to continue."],
        }

    prompt = (
        "Extract only facts supported by the supplied job-page text. Do not infer a team or fabricate fields. "
        "Job pages may include broad organization summaries before the specific role description. Populate department and team "
        "from text describing this exact role; prioritize statements such as 'this role sits in X'. Do not assign the role "
        "to a team mentioned only in a general overview. If supported, use the umbrella organization as department and the "
        "role-specific organization as team. "
        "Use null for unknown optional values and an empty list when no skills or responsibilities are stated. "
        f"The source URL is {state['resolved_url']}."
    )
    try:
        job = _structured(JobDetails, prompt, source_text[:22000])
    except Exception as error:
        error_text = str(error).casefold()
        if "tool_use_failed" in error_text or "tool choice is required" in error_text:
            return {
                "execution_status": "needs_job_description",
                "warnings": warnings + ["Groq could not extract structured details from the retrieved text."],
                "errors": list(state.get("errors", []))
                + ["Paste the full job description to continue."],
            }
        return {
            "execution_status": "llm_error",
            "warnings": warnings,
            "errors": list(state.get("errors", [])) + [f"Job extraction failed: {error}"],
        }

    job_data = job.model_dump()
    page_title = page.get("title", "")
    page_company = _company_from_page_title(page_title)
    page_job_title = _job_title_from_page_title(page_title)
    if page_company:
        job_data["company"] = page_company
    if page_job_title:
        job_data["title"] = page_job_title
    if state.get("location_override"):
        job_data["location"] = state["location_override"]
    job_data["job_id"] = job_data.get("job_id") or state.get("job_id") or None
    job_data["source_url"] = state["resolved_url"]
    job_data["evidence_urls"] = list(dict.fromkeys(source_urls))
    explicit_role_team = _explicit_role_team(source_text)
    if explicit_role_team:
        job_data["team"] = explicit_role_team
    if not job_data.get("title") or not job_data.get("company"):
        return {
            "job_details": job_data,
            "execution_status": "needs_job_description",
            "warnings": warnings,
            "errors": list(state.get("errors", []))
            + ["Job title or company could not be verified from retrieved content."],
        }
    return {"job_details": job_data, "warnings": warnings, "execution_status": "running"}


def research_team(state: Dict[str, Any]) -> Dict[str, Any]:
    job = state["job_details"]
    if not os.getenv("TAVILY_API_KEY"):
        has_posting_team = bool(job.get("team"))
        return {
            "team_research": {
                "department": job.get("department"),
                "team": job.get("team"),
                "summary": (
                    "Role organization was extracted from the job posting; broader research was skipped because "
                    "TAVILY_API_KEY is not configured."
                    if has_posting_team
                    else "Team research was skipped because TAVILY_API_KEY is not configured."
                ),
                "confidence": "medium" if has_posting_team else "low",
                "evidence_urls": [job["source_url"]] if has_posting_team and job.get("source_url") else [],
            },
            "search_results": list(state.get("search_results", [])),
            "warnings": list(state.get("warnings", []))
            + ["Set TAVILY_API_KEY in .env to research teams and discover people."],
        }
    company = job.get("company") or ""
    title = job.get("title") or ""
    queries = [
        f'"{company}" "{title}" team engineering',
        f'site:{company.lower().replace(" ", "")} engineering organization {job.get("department") or ""}',
        f'"{company}" "{job.get("team") or "engineering team"}" {", ".join(job.get("required_skills", [])[:3])}',
    ]
    results: List[Dict[str, Any]] = []
    warnings = list(state.get("warnings", []))
    for query in queries:
        try:
            results.extend(web_search(query, max_results=4))
        except Exception as error:
            warnings.append(f"Team research search failed: {error}")
            break

    try:
        research = _structured(
            TeamResearch,
            "Identify a likely department/team only from the provided search evidence. Explicitly distinguish uncertainty. "
            "Return evidence_urls only from the supplied result URLs.",
            json.dumps({"job": job, "results": results}, ensure_ascii=True)[:18000],
        )
        team = research.model_dump()
        allowed = {item.get("url") for item in results}
        team["evidence_urls"] = [url for url in team["evidence_urls"] if url in allowed]
        if not team["evidence_urls"]:
            team["confidence"] = "low"
    except Exception as error:
        team = {
            "department": job.get("department"),
            "team": job.get("team"),
            "summary": "Team could not be established from available public evidence.",
            "confidence": "low",
            "evidence_urls": [],
        }
        warnings.append(f"Team analysis was unavailable: {error}")
    return {
        "team_research": team,
        "search_results": list(state.get("search_results", [])) + results,
        "warnings": warnings,
    }


def discover_people(state: Dict[str, Any]) -> Dict[str, Any]:
    job = state["job_details"]
    team = state.get("team_research", {})
    if not os.getenv("TAVILY_API_KEY"):
        warnings = list(state.get("warnings", []))
        message = "Set TAVILY_API_KEY in .env to research teams and discover people."
        if message not in warnings:
            warnings.append(message)
        return {
            "search_queries": {},
            "search_results": list(state.get("search_results", [])),
            "candidates": [],
            "final_results": {"recruiters": [], "managers": [], "engineers": [], "job_posters": []},
            "warnings": warnings,
            "execution_status": "partial",
        }
    context = json.dumps({"job": job, "team": team}, ensure_ascii=True)
    warnings = list(state.get("warnings", []))
    try:
        plan = _structured(
            SearchPlan,
            "Create focused public web search queries for employees and public hiring posts. "
            "Include company, job title, location, relevant skills, and team where available. "
            "Employee queries should target public LinkedIn profiles. Hiring queries should target public LinkedIn posts "
            "and phrases like 'my team is hiring', 'we are hiring', or the exact job title. Avoid broad queries.",
            context,
        )
        plan_data = plan.model_dump()
    except Exception as error:
        plan_data = {}
        rate_limit_warning = _groq_rate_limit_warning(error)
        if rate_limit_warning:
            warnings.append(rate_limit_warning)
        else:
            warnings.append("Groq query planning failed; using deterministic search queries instead.")
        warnings.append("Using deterministic search queries instead.")

    company = job.get("company") or ""
    title = job.get("title") or ""
    location = job.get("location") or ""
    skills = " ".join(job.get("required_skills", [])[:3])
    team_name = team.get("team") or team.get("department") or ""
    staged_queries = _staged_people_queries(company, title, location, skills, team_name, plan_data)
    plan_data = {
        category: list(
            dict.fromkeys(
                query
                for stage in ("city", "country", "team", "general")
                for query in staged_queries[category][stage]
            )
        )
        for category in staged_queries
    }
    query_stages = {
        (category, query): stage
        for category, stages in staged_queries.items()
        for stage, queries in stages.items()
        for query in queries
    }

    results = list(state.get("search_results", []))
    for stage in ("city", "country", "team", "general"):
        for category, stages in staged_queries.items():
            for query in stages[stage]:
                try:
                    category_results = web_search(query, max_results=5)
                    for result in category_results:
                        result["search_category"] = category
                        result["location_stage"] = query_stages.get((category, query), stage)
                    results.extend(category_results)
                except Exception as error:
                    warnings.append(f"People search failed for {category}: {error}")
                    break

    deduplicated = {}
    for result in results:
        if result.get("url"):
            deduplicated[result["url"]] = result
    return {
        "search_queries": plan_data,
        "search_results": list(deduplicated.values()),
        "warnings": warnings,
        "execution_status": "running",
    }


def verify_and_rank(state: Dict[str, Any]) -> Dict[str, Any]:
    results = state.get("search_results", [])
    if not results:
        warnings = list(state.get("warnings", []))
        if not any("TAVILY_API_KEY" in warning for warning in warnings):
            warnings.append("No public search results were collected.")
        return {
            "candidates": [],
            "final_results": {"recruiters": [], "managers": [], "engineers": [], "job_posters": []},
            "warnings": warnings,
            "execution_status": "partial",
        }
    existing_rate_limit = next(
        (warning for warning in state.get("warnings", []) if warning.startswith("Groq rate limit reached")),
        None,
    )
    if existing_rate_limit:
        return {
            "candidates": [],
            "final_results": {"recruiters": [], "managers": [], "engineers": [], "job_posters": []},
            "warnings": list(state.get("warnings", []))
            + ["Candidate verification skipped because Groq is rate-limited."],
            "execution_status": "partial",
        }
    try:
        job = state.get("job_details", {})
        job_context = {
            key: job.get(key)
            for key in (
                "company",
                "title",
                "job_id",
                "location",
                "department",
                "team",
                "required_skills",
                "responsibilities",
            )
        }
        team = state.get("team_research", {})
        team_context = {
            key: team.get(key)
            for key in ("department", "team", "summary", "confidence", "evidence_urls")
        }
        evidence = _compact_candidate_evidence(results)
        evidence_by_category: Dict[str, List[Dict[str, Any]]] = {}
        for item in evidence:
            evidence_by_category.setdefault(item.get("search_category", "other"), []).append(item)
        candidates = []
        failed_categories = []
        rate_limit_warning = None
        system_prompt = (
            "Extract only people supported by the supplied search results. Never invent names, titles, employers, profile URLs, "
            "locations, or evidence. Candidate location must be copied from supplied result text; use null if absent. "
            "linkedin_url must be a LinkedIn /in/ profile URL literally present in the supplied results. "
            "Use source_urls only from result URLs. Distinguish current, likely current, former, and unknown employment. "
            "A job_poster must be an author/person explicitly associated with a public hiring post, not merely a random employee. "
            "team_evidence must contain short exact quotes copied from the cited result text. "
            "Exclude irrelevant employees. Estimate role_relevance from 0-20 and technical_relevance from 0-10, based only on evidence."
        )
        for category, category_results in evidence_by_category.items():
            try:
                batch = _structured(
                    CandidateBatch,
                    f"{system_prompt} The search category for this batch is {category}.",
                    json.dumps(
                        {"job": job_context, "team": team_context, "results": category_results},
                        ensure_ascii=True,
                    ),
                )
                candidates.extend(candidate.model_dump() for candidate in batch.candidates)
            except Exception as error:
                rate_limit_warning = _groq_rate_limit_warning(error)
                if rate_limit_warning:
                    break
                recovered = []
                recovery_succeeded = False
                for item in category_results:
                    try:
                        batch = _structured(
                            CandidateBatch,
                            f"{system_prompt} The search category for this result is {category}.",
                            json.dumps(
                                {"job": job_context, "team": team_context, "results": [item]},
                                ensure_ascii=True,
                            ),
                        )
                        recovery_succeeded = True
                        recovered.extend(candidate.model_dump() for candidate in batch.candidates)
                    except Exception as error:
                        rate_limit_warning = _groq_rate_limit_warning(error)
                        if rate_limit_warning:
                            break
                        continue
                if rate_limit_warning:
                    break
                if recovery_succeeded:
                    candidates.extend(recovered)
                else:
                    failed_categories.append(category)
            if rate_limit_warning:
                break

        warnings = list(state.get("warnings", []))
        if rate_limit_warning:
            warnings.append(rate_limit_warning)
            warnings.append("Candidate verification stopped; remaining categories were not verified.")
        if failed_categories:
            warnings.append(
                "Candidate verification failed for search categories: " + ", ".join(failed_categories)
            )
        if not candidates and (failed_categories or rate_limit_warning):
            return {
                "candidates": [],
                "final_results": {"recruiters": [], "managers": [], "engineers": [], "job_posters": []},
                "warnings": warnings,
                "execution_status": "partial",
            }
    except Exception as error:
        return {
            "candidates": [],
            "final_results": {"recruiters": [], "managers": [], "engineers": [], "job_posters": []},
            "warnings": list(state.get("warnings", [])) + [f"Candidate verification failed: {error}"],
            "execution_status": "partial",
        }

    final_results = validate_and_select(
        candidates,
        results,
        target_company=state.get("job_details", {}).get("company"),
        target_location=state.get("job_details", {}).get("location"),
        target_team=(state.get("team_research", {}).get("team") or state.get("job_details", {}).get("team")),
        target_job_title=state.get("job_details", {}).get("title"),
        target_job_id=state.get("job_details", {}).get("job_id"),
    )
    return {
        "candidates": candidates,
        "final_results": final_results,
        "warnings": warnings,
        "execution_status": "complete" if any(final_results.values()) else "partial",
    }
