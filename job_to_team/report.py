import json
from pathlib import Path
from typing import Any, Dict

from job_to_team.location import parse_location_scope


def build_report(state: Dict[str, Any]) -> Dict[str, Any]:
    job = state.get("job_details", {})
    team = state.get("team_research", {})
    people = state.get("final_results", {})
    location_scope = parse_location_scope(job.get("location"))
    location_order = []
    if location_scope.city:
        location_order.append(location_scope.city)
    if location_scope.country:
        location_order.append(location_scope.country)
    location_order.append("team-wide")
    return {
        "job": {
            "company": job.get("company"),
            "title": job.get("title"),
            "job_id": job.get("job_id"),
            "location": job.get("location"),
            "department": team.get("department") or job.get("department"),
            "team": team.get("team") or job.get("team"),
            "team_confidence": team.get("confidence", "low"),
            "source_url": job.get("source_url") or state.get("input_url"),
            "required_skills": job.get("required_skills", []),
        },
        "location_search": {
            "city": location_scope.city,
            "country": location_scope.country,
            "order": location_order,
        },
        "people": people,
        "summary": {
            "candidates_discovered": len(state.get("candidates", [])),
            "candidates_selected": sum(len(items) for items in people.values()),
        },
        "warnings": state.get("warnings", []),
        "errors": state.get("errors", []),
    }


def write_report(report: Dict[str, Any], output_path: str) -> None:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")


def render_report(report: Dict[str, Any]) -> str:
    job = report["job"]
    lines = [
        "JOB-TO-TEAM RESEARCH",
        f"{job.get('company') or 'Unknown company'} | {job.get('title') or 'Unknown role'}",
        f"Job ID: {job.get('job_id') or 'Not found'} | Location: {job.get('location') or 'Not found'}",
        f"Team: {job.get('team') or 'Unidentified'} ({job.get('team_confidence', 'low')} confidence)",
        f"Location search: {' > '.join(report.get('location_search', {}).get('order', [])) or 'unscoped'}",
        f"Posting: {job.get('source_url') or 'Not available'}",
    ]
    labels = [
        ("recruiters", "RECRUITER"),
        ("managers", "ENGINEERING MANAGERS"),
        ("engineers", "RELEVANT ENGINEERS"),
        ("job_posters", "PUBLIC JOB POSTERS"),
    ]
    for key, label in labels:
        lines.extend(["", label])
        people = report.get("people", {}).get(key, [])
        if not people:
            lines.append("No evidence-backed candidates found.")
            continue
        for person in people:
            lines.extend(
                [
                    f"- {person.get('name')} | {person.get('current_title') or 'Title unknown'} | {person.get('company') or 'Company unknown'}",
                    f"  LinkedIn: {person.get('linkedin_url')}",
                    f"  Location: {person.get('location') or 'Unknown'} ({person.get('location_match', 'unknown')})",
                    f"  Relevance: {person.get('relevance_reason')}",
                    f"  Confidence: {person.get('confidence_score')}/100 | Employment: {person.get('employment_status')}",
                    f"  Evidence: {', '.join(person.get('source_urls', []))}",
                ]
            )
    if report.get("warnings") or report.get("errors"):
        lines.extend(["", "NOTES"])
        lines.extend(f"- {message}" for message in report.get("warnings", []) + report.get("errors", []))
    return "\n".join(lines)
