from typing import List, Literal, Optional

from pydantic import BaseModel, Field, field_validator


class JobDetails(BaseModel):
    company: Optional[str] = None
    title: Optional[str] = None
    job_id: Optional[str] = None
    location: Optional[str] = None
    description: Optional[str] = ""
    responsibilities: Optional[List[str]] = Field(default_factory=list)
    required_skills: Optional[List[str]] = Field(default_factory=list)
    department: Optional[str] = None
    team: Optional[str] = None
    source_url: str

    @field_validator("job_id", mode="before")
    @classmethod
    def normalize_job_id(cls, value):
        return None if value is None else str(value)

    @field_validator("description", mode="before")
    @classmethod
    def default_description(cls, value):
        return value or ""

    @field_validator("responsibilities", "required_skills", mode="before")
    @classmethod
    def default_job_lists(cls, value):
        return value or []


class TeamResearch(BaseModel):
    department: Optional[str] = None
    team: Optional[str] = None
    summary: Optional[str] = ""
    confidence: Literal["high", "medium", "low"] = "low"
    evidence_urls: Optional[List[str]] = Field(default_factory=list)

    @field_validator("summary", mode="before")
    @classmethod
    def default_summary(cls, value):
        return value or ""

    @field_validator("evidence_urls", mode="before")
    @classmethod
    def default_evidence_urls(cls, value):
        return value or []


class SearchPlan(BaseModel):
    engineers: Optional[List[str]] = Field(default_factory=list)
    managers: Optional[List[str]] = Field(default_factory=list)
    recruiters: Optional[List[str]] = Field(default_factory=list)
    job_posters: Optional[List[str]] = Field(default_factory=list)

    @field_validator("engineers", "managers", "recruiters", "job_posters", mode="before")
    @classmethod
    def default_queries(cls, value):
        return value or []


class CandidateAssessment(BaseModel):
    name: str
    current_title: Optional[str] = None
    company: Optional[str] = None
    location: Optional[str] = None
    category: Literal["engineer", "manager", "recruiter", "job_poster"]
    linkedin_url: str
    relevance_reason: Optional[str] = ""
    employment_status: Literal["confirmed", "likely_current", "former", "unknown"]
    team_evidence: Optional[List[str]] = Field(default_factory=list)
    source_urls: Optional[List[str]] = Field(default_factory=list)
    role_relevance: Optional[int] = Field(default=0, ge=0, le=20)
    technical_relevance: Optional[int] = Field(default=0, ge=0, le=10)

    @field_validator("relevance_reason", mode="before")
    @classmethod
    def default_relevance_reason(cls, value):
        return value or ""

    @field_validator("team_evidence", "source_urls", mode="before")
    @classmethod
    def default_candidate_lists(cls, value):
        return value or []

    @field_validator("role_relevance", "technical_relevance", mode="before")
    @classmethod
    def default_scores(cls, value):
        return value or 0


class CandidateBatch(BaseModel):
    candidates: Optional[List[CandidateAssessment]] = Field(default_factory=list)

    @field_validator("candidates", mode="before")
    @classmethod
    def default_candidates(cls, value):
        return value or []
