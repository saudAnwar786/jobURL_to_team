from typing import Any, Dict, List, TypedDict


class AgentState(TypedDict, total=False):
    input_url: str
    supplied_description: str
    location_override: str
    resolved_url: str
    url_type: str
    platform: str
    job_id: str
    job_details: Dict[str, Any]
    team_research: Dict[str, Any]
    search_queries: Dict[str, List[str]]
    search_results: List[Dict[str, Any]]
    candidates: List[Dict[str, Any]]
    final_results: Dict[str, List[Dict[str, Any]]]
    warnings: List[str]
    errors: List[str]
    execution_status: str
    output_path: str
    report: Dict[str, Any]
