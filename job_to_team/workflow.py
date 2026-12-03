from langgraph.graph import END, START, StateGraph

from job_to_team.nodes import (
    discover_people,
    extract_job_details,
    research_team,
    resolve_job_url,
    verify_and_rank,
)
from job_to_team.report import build_report, write_report
from job_to_team.state import AgentState


def generate_report(state: AgentState) -> dict:
    report = build_report(state)
    output_path = state.get("output_path", "output/report.json")
    try:
        write_report(report, output_path)
    except OSError as error:
        return {
            "report": report,
            "errors": list(state.get("errors", [])) + [f"Could not write JSON report: {error}"],
        }
    return {"report": report, "output_path": output_path}


def after_extract(state: AgentState) -> str:
    job = state.get("job_details", {})
    if not job.get("title") or not job.get("company"):
        return "stop"
    return "research_team" if job.get("location") else "request_location"


def request_location(state: AgentState) -> dict:
    return {
        "execution_status": "needs_location",
        "errors": list(state.get("errors", []))
        + ["Job location is missing. Provide --location 'City, Country' to search by geography."],
    }


def create_workflow():
    graph = StateGraph(AgentState)
    graph.add_node("resolve_job_url", resolve_job_url)
    graph.add_node("extract_job_details", extract_job_details)
    graph.add_node("request_location", request_location)
    graph.add_node("research_team", research_team)
    graph.add_node("discover_people", discover_people)
    graph.add_node("verify_and_rank", verify_and_rank)
    graph.add_node("generate_report", generate_report)

    graph.add_edge(START, "resolve_job_url")
    graph.add_edge("resolve_job_url", "extract_job_details")
    graph.add_conditional_edges(
        "extract_job_details",
        after_extract,
        {
            "research_team": "research_team",
            "request_location": "request_location",
            "stop": END,
        },
    )
    graph.add_edge("request_location", END)
    graph.add_edge("research_team", "discover_people")
    graph.add_edge("discover_people", "verify_and_rank")
    graph.add_edge("verify_and_rank", "generate_report")
    graph.add_edge("generate_report", END)
    return graph.compile()
