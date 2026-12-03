from argparse import Namespace

import pytest

from job_to_team import cli


def test_empty_pasted_description_cancels_with_setup_guidance(monkeypatch, capsys, tmp_path):
    class StubApp:
        def invoke(self, state):
            return {
                "execution_status": "needs_job_description",
                "warnings": ["TAVILY_API_KEY is not set."],
                "errors": ["Could not retrieve enough job details."],
            }

    monkeypatch.setattr(cli, "load_dotenv", lambda: None)
    monkeypatch.setattr(
        cli.argparse.ArgumentParser,
        "parse_args",
        lambda self: Namespace(url="https://jobs.example.com/job/123", description=None, location=None, output=str(tmp_path / "report.json")),
    )
    monkeypatch.setattr(cli, "create_workflow", lambda: StubApp())
    monkeypatch.setattr(cli, "_read_pasted_description", lambda: "")
    monkeypatch.setattr(cli.sys, "stdin", type("InteractiveStdin", (), {"isatty": lambda self: True})())

    with pytest.raises(SystemExit) as error:
        cli.main()

    assert error.value.code == 2
    assert "No description entered; no report was generated." in capsys.readouterr().err


def test_pasted_description_keeps_blank_lines(monkeypatch):
    lines = iter(["Summary", "", "Description", "Build the platform.", "END"])
    monkeypatch.setattr("builtins.input", lambda: next(lines))

    assert cli._read_pasted_description() == "Summary\n\nDescription\nBuild the platform."


def test_missing_location_prompt_resumes_with_override(monkeypatch, capsys, tmp_path):
    calls = []

    class StubApp:
        def invoke(self, state):
            calls.append(dict(state))
            if len(calls) == 1:
                return {
                    "execution_status": "needs_location",
                    "job_details": {"company": "Apple", "title": "Engineer"},
                    "warnings": [],
                    "errors": ["Job location is missing."],
                }
            return {"report": {"job": {}}, "output_path": str(tmp_path / "report.json")}

    monkeypatch.setattr(cli, "load_dotenv", lambda: None)
    monkeypatch.setattr(
        cli.argparse.ArgumentParser,
        "parse_args",
        lambda self: Namespace(
            url="https://jobs.example.com/job/123",
            description="Job description text",
            location=None,
            output=str(tmp_path / "report.json"),
        ),
    )
    monkeypatch.setattr(cli, "create_workflow", lambda: StubApp())
    monkeypatch.setattr(cli, "render_report", lambda report: "Report generated")
    monkeypatch.setattr("builtins.input", lambda prompt="": "Hyderabad, India")
    monkeypatch.setattr(cli.sys, "stdin", type("InteractiveStdin", (), {"isatty": lambda self: True})())

    cli.main()

    assert len(calls) == 2
    assert calls[1]["location_override"] == "Hyderabad, India"
    assert calls[1]["job_details"]["company"] == "Apple"
    assert "Report generated" in capsys.readouterr().out