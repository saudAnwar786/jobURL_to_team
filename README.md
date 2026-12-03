# Job-to-Team

A local command-line research assistant. Give it a public job URL; it researches the role and searches public web results for relevant employees, recruiters, managers, and people who posted about hiring. It uses LangGraph for workflow state, Groq for extraction and verification, and Tavily for web search. It does not sign in to LinkedIn or automate messaging.

## 1. Install

Install `uv` if you do not already have it: https://docs.astral.sh/uv/getting-started/installation/

Open the project folder in Terminal (macOS/Linux) or PowerShell (Windows). The folder should contain `pyproject.toml`. Then run:

```sh
uv python install 3.12
uv sync
```

`uv sync` creates `.venv` and installs the project dependencies. You do not need to activate the virtual environment; use `uv run` for the commands below.

## 2. Add API keys

Create your private `.env` file from the example.

macOS/Linux:

```sh
cp .env.example .env
```

Windows PowerShell:

```powershell
Copy-Item .env.example .env
```

Open `.env` in VS Code and add your keys:

```dotenv
GROQ_API_KEY=your_groq_key
GROQ_MODEL=openai/gpt-oss-20b
TAVILY_API_KEY=your_tavily_key
```

Keep `.env` private. Never push it to GitHub. `.env.example` has blank keys and is safe to commit.

## 3. Run a job search

Start with a public job URL:

```sh
uv run job-to-team "https://jobs.apple.com/en-us/details/200696143/software-engineer-ai-data-platforms"
```

If the page does not include enough job details, paste the description at the prompt. Blank lines are okay. When finished, type `END` by itself on a new line and press Enter. If the location is missing, enter it as `City, Country`, for example `Hyderabad, India`.

You can provide the location and description as command options instead:

```sh
uv run job-to-team "JOB_POSTING_URL" --location "Hyderabad, India" --description "Paste the job description here"
```

The agent searches the city first, then the rest of the country, then the broader team for people in other offices. A candidate in another country needs evidence connecting them to the same team or hiring need. Unknown locations are labeled as unknown.

The terminal report is also saved to `output/report.json`. To change the JSON path:

```sh
uv run job-to-team "JOB_POSTING_URL" --location "Hyderabad, India" --output "output/my-report.json"
```

## 4. Common issues

- `GROQ_API_KEY is not set`: check that `.env` exists in the project root and contains your key.
- `TAVILY_API_KEY is not set`: add a Tavily key. Without it, the agent cannot search for people.
- Groq `413` or input-tokens-per-minute error: the request is too large for the model's current per-minute limit. Wait for the limit window to reset, use a shorter job description, or choose another available Groq model by changing `GROQ_MODEL` in `.env`.
- Groq `429` or tokens-per-day error: wait for the quota reset or use another model with available quota. Creating another key in the same Groq organization does not reset its quota.
- No candidates: this means no candidates passed the evidence checks, or an API limit interrupted verification. Check the `NOTES` in the terminal report before interpreting an empty list.


## 5. Run tests

```sh
uv run pytest
```
