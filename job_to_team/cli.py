import argparse
import sys

from dotenv import load_dotenv

from job_to_team.report import render_report
from job_to_team.workflow import create_workflow


def _read_pasted_description() -> str:
    print("Paste the full job description, including blank lines. Enter END on its own line when finished:")
    lines = []
    while True:
        try:
            line = input()
        except EOFError:
            break
        if line.strip().casefold() == "end":
            break
        lines.append(line)
    return "\n".join(lines).strip()


def main() -> None:
    load_dotenv()
    parser = argparse.ArgumentParser(description="Find evidence-backed people related to a job posting.")
    parser.add_argument("url", nargs="?", help="Public job posting URL")
    parser.add_argument("--description", help="Job description text, used if the posting cannot be retrieved")
    parser.add_argument("--location", help="Override or provide the job location, e.g. 'Hyderabad, India'")
    parser.add_argument("--output", default="output/report.json", help="Path for the JSON report")
    args = parser.parse_args()
    input_url = args.url or input("Job posting URL: ").strip()
    app = create_workflow()
    initial = {
        "input_url": input_url,
        "supplied_description": args.description or "",
        "location_override": args.location or "",
        "output_path": args.output,
        "warnings": [],
        "errors": [],
        "execution_status": "starting",
    }
    result = app.invoke(initial)
    if result.get("execution_status") == "needs_job_description" and not args.description and sys.stdin.isatty():
        description = _read_pasted_description()
        if not description.strip():
            print("No description entered; no report was generated.", file=sys.stderr)
            print("Add TAVILY_API_KEY to .env or rerun with --description.", file=sys.stderr)
            raise SystemExit(2)
        initial["supplied_description"] = description
        initial["warnings"] = result.get("warnings", [])
        initial["errors"] = []
        result = app.invoke(initial)
    if result.get("execution_status") == "needs_location" and not args.location and sys.stdin.isatty():
        location = input("Job location (city, country), e.g. Hyderabad, India: ").strip()
        if not location:
            print("No location entered; no people search was run.", file=sys.stderr)
            print("Rerun with --location 'City, Country'.", file=sys.stderr)
            raise SystemExit(2)
        initial["location_override"] = location
        initial["job_details"] = result.get("job_details", {})
        initial["warnings"] = result.get("warnings", [])
        initial["errors"] = []
        result = app.invoke(initial)
    report = result.get("report")
    if report:
        print(render_report(report))
        if result.get("output_path"):
            print(f"\nJSON report: {result['output_path']}")
    else:
        messages = result.get("warnings", []) + result.get("errors", [])
        print("\n".join(messages or ["Workflow ended without a report."]), file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
