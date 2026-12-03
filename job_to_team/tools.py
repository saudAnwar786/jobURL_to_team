import json
import os
from typing import Any, Dict, List

import httpx
from bs4 import BeautifulSoup


USER_AGENT = "JobToTeamResearch/0.1 (public job page retrieval)"


def fetch_page(url: str) -> Dict[str, Any]:
    try:
        response = httpx.get(
            url,
            headers={"User-Agent": USER_AGENT},
            follow_redirects=True,
            timeout=20,
        )
        response.raise_for_status()
    except httpx.HTTPError as error:
        return {"url": url, "text": "", "job_postings": [], "error": str(error)}

    soup = BeautifulSoup(response.text, "html.parser")
    job_postings: List[Dict[str, Any]] = []
    for script in soup.select('script[type="application/ld+json"]'):
        try:
            payload = json.loads(script.string or script.get_text())
        except (json.JSONDecodeError, TypeError):
            continue
        values = payload if isinstance(payload, list) else [payload]
        for value in values:
            if not isinstance(value, dict):
                continue
            graph = value.get("@graph", [])
            values_to_check = [value] + (graph if isinstance(graph, list) else [])
            for item in values_to_check:
                if isinstance(item, dict) and "JobPosting" in str(item.get("@type", "")):
                    job_postings.append(item)

    for element in soup(["script", "style", "noscript", "svg", "nav", "footer"]):
        element.decompose()
    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    text = " ".join(soup.stripped_strings)
    return {
        "url": str(response.url),
        "title": title,
        "text": text[:24000],
        "job_postings": job_postings[:3],
        "error": None,
    }


def web_search(query: str, max_results: int = 5) -> List[Dict[str, Any]]:
    api_key = os.getenv("TAVILY_API_KEY")
    if not api_key:
        raise RuntimeError("TAVILY_API_KEY is not set. Add it to your .env file.")

    response = httpx.post(
        "https://api.tavily.com/search",
        json={
            "api_key": api_key,
            "query": query,
            "max_results": max_results,
            "search_depth": "basic",
            "include_answer": False,
        },
        timeout=30,
    )
    response.raise_for_status()
    results = response.json().get("results", [])
    return [
        {
            "title": item.get("title", ""),
            "url": item.get("url", ""),
            "content": item.get("content", ""),
            "score": item.get("score"),
            "query": query,
        }
        for item in results
    ]
