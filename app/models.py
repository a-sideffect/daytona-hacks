"""Pydantic data contracts for NextStep Map."""
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field

OpportunityType = Literal["education", "internship", "entry_level", "student_job"]
WorkMode = Literal["in_person", "hybrid", "remote"]
TraceMode = Literal["live", "demo", "skipped", "fallback"]


class Opportunity(BaseModel):
    id: str
    title: str
    organization: str
    type: OpportunityType
    field: str
    lat: float
    lng: float
    neighborhood: str
    work_mode: WorkMode
    paid: bool
    compensation: str
    education_levels: list[str]
    min_year: Optional[int] = None
    summary: str
    who_for: str
    requirements: list[str] = Field(default_factory=list)
    nice_to_have: list[str] = Field(default_factory=list)
    deadline: str
    how_to_apply: str
    apply_url: str


class ParsedIntent(BaseModel):
    raw_query: str = ""
    types: list[OpportunityType] = Field(default_factory=list)
    fields: list[str] = Field(default_factory=list)
    paid: Optional[bool] = None
    work_modes: list[WorkMode] = Field(default_factory=list)
    education_level: Optional[str] = None
    year: Optional[int] = None
    skills: list[str] = Field(default_factory=list)
    location_hint: Optional[str] = None
    max_distance_km: Optional[float] = None
    summary: str = ""


class OpportunityMatch(Opportunity):
    distance_km: float
    days_left: int
    match_score: int = Field(ge=0, le=100)
    why_it_fits: list[str] = Field(default_factory=list)
    missing_requirements: list[str] = Field(default_factory=list)
    coach_tip: str = ""


class SponsorStepTrace(BaseModel):
    sponsor: str
    action: str
    mode: TraceMode
    latency_ms: int = 0
    summary: str
    evidence: Optional[Any] = None


class CvProfile(BaseModel):
    """What we keep from a CV. It lives in the student's browser and never includes the CV text."""

    skills: list[str] = Field(default_factory=list, max_length=80)
    fields: list[str] = Field(default_factory=list, max_length=6)
    education_level: Optional[Literal["high_school", "undergrad", "grad"]] = None
    year: Optional[int] = Field(default=None, ge=1, le=4)


class SearchRequest(BaseModel):
    query: str = ""
    lat: float = 1.2966
    lng: float = 103.7764
    max_distance_km: Optional[float] = None
    types: list[OpportunityType] = Field(default_factory=list)
    fields: list[str] = Field(default_factory=list)
    paid: Optional[bool] = None
    work_modes: list[WorkMode] = Field(default_factory=list)
    sort_by: Literal["match", "distance", "deadline"] = "match"
    cv: Optional[CvProfile] = None
    demo_mode: bool = False


class SearchResponse(BaseModel):
    intent: ParsedIntent
    matches: list[OpportunityMatch]
    total: int
    demo_mode_active: bool
    traces: list[SponsorStepTrace] = Field(default_factory=list)


class ApplyDraftRequest(BaseModel):
    opportunity_id: str
    student_name: str = ""
    student_profile: str = ""
    demo_mode: bool = False


class ApplyDraftResponse(BaseModel):
    opportunity_id: str
    opportunity_title: str
    organization: str
    subject_line: str
    draft_message: str
    highlights: list[str] = Field(default_factory=list)
    checklist: list[str] = Field(default_factory=list)
    requires_human_approval: bool = True
    approved: bool = False
    traces: list[SponsorStepTrace] = Field(default_factory=list)


class InterviewParseRequest(BaseModel):
    text: str
    demo_mode: bool = False


class InterviewEvent(BaseModel):
    title: str
    company: str
    role: str
    date: str
    start_time: str
    end_time: str
    timezone: str = "Asia/Singapore"
    location_or_link: str
    prep_tips: list[str] = Field(default_factory=list)
    # Fields the invitation did not state, so their values are placeholders the student must fill in
    needs_check: list[str] = Field(default_factory=list)


class InterviewParseResponse(BaseModel):
    event: InterviewEvent
    google_calendar_url: str
    ics_content: str
    notification_preview: str
    traces: list[SponsorStepTrace] = Field(default_factory=list)


class SponsorKeyConfigRequest(BaseModel):
    qwen_api_key: Optional[str] = None
    qwen_model: Optional[str] = None
    qwen_base_url: Optional[str] = None
    daytona_api_key: Optional[str] = None
    nosana_api_key: Optional[str] = None
    nosana_model: Optional[str] = None
    nosana_base_url: Optional[str] = None
    alook_url: Optional[str] = None
    persist_to_env: bool = True


class SponsorVerificationItem(BaseModel):
    sponsor: Literal["qwen", "daytona", "nosana", "alook"]
    name: str
    status: Literal["verified", "missing", "error", "unreachable"]
    latency_ms: int = 0
    message: str
    proof: Optional[str] = None
    fix_hint: Optional[str] = None


class SponsorVerifyRequest(BaseModel):
    sponsors: Optional[list[str]] = None
    alook_url: Optional[str] = None


class SponsorVerifyResponse(BaseModel):
    verified_count: int
    total: int
    results: list[SponsorVerificationItem]
    sponsors: dict[str, Any]

