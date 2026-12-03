import re
from dataclasses import dataclass
from typing import Optional


def _normalized(value: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", value.casefold()))


@dataclass(frozen=True)
class LocationScope:
    raw: str
    city: Optional[str]
    country: Optional[str]


def parse_location_scope(value: Optional[str]) -> LocationScope:
    raw = (value or "").strip()
    parts = [part.strip() for part in re.split(r"[,|]", raw) if part.strip()]
    if len(parts) >= 2:
        return LocationScope(raw=raw, city=parts[0], country=parts[-1])
    return LocationScope(raw=raw, city=parts[0] if parts else None, country=None)


def classify_candidate_location(
    candidate_location: Optional[str], evidence_text: str, target: LocationScope
) -> str:
    candidate = _normalized(candidate_location or "")
    evidence = _normalized(evidence_text)
    if not candidate or candidate not in evidence:
        return "unknown"

    city = _normalized(target.city or "")
    country = _normalized(target.country or "")
    if city and city in candidate:
        return "city"
    if country and country in candidate:
        return "country"
    return "other"


LOCATION_PRIORITY = {"city": 0, "country": 1, "other": 2, "unknown": 3}
