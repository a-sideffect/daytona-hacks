"""Opportunity loader, geospatial distance, filtering, and deterministic scoring."""
from __future__ import annotations

import json
import math
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from typing import Iterable, Optional

from app.models import Opportunity, OpportunityMatch, ParsedIntent

DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "opportunities.json"

KNOWN_LOCATIONS: dict[str, tuple[float, float]] = {
    "nus": (1.2966, 103.7764),
    "kent ridge": (1.2966, 103.7764),
    "one-north": (1.2994, 103.7874),
    "one north": (1.2994, 103.7874),
    "buona vista": (1.3072, 103.7900),
    "bugis": (1.3008, 103.8555),
    "marina bay": (1.2816, 103.8520),
    "orchard": (1.3040, 103.8318),
    "paya lebar": (1.3177, 103.8925),
    "jurong east": (1.3332, 103.7436),
    "jurong": (1.3332, 103.7436),
    "tampines": (1.3532, 103.9452),
    "changi": (1.3345, 103.9645),
}


@lru_cache(maxsize=1)
def load_opportunities() -> list[Opportunity]:
    raw = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    return [Opportunity.model_validate(item) for item in raw]


def get_opportunity_by_id(opportunity_id: str) -> Optional[Opportunity]:
    for opp in load_opportunities():
        if opp.id == opportunity_id:
            return opp
    return None


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance in kilometers between two WGS84 coordinates."""
    radius_km = 6371.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = (
        math.sin(dphi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return round(radius_km * c, 2)


def days_until(deadline_iso: str, today: Optional[date] = None) -> int:
    ref = today or date.today()
    target = datetime.strptime(deadline_iso, "%Y-%m-%d").date()
    return (target - ref).days


def filter_opportunities(
    opportunities: Iterable[Opportunity],
    lat: float,
    lng: float,
    max_distance_km: Optional[float] = None,
    types: Optional[list[str]] = None,
    fields: Optional[list[str]] = None,
    paid: Optional[bool] = None,
    work_modes: Optional[list[str]] = None,
    sort_by: str = "distance",
    today: Optional[date] = None,
) -> list[OpportunityMatch]:
    """Filter opportunities by facets and return annotated matches."""
    type_set = {t.lower() for t in (types or []) if t}
    field_set = {f.lower() for f in (fields or []) if f}
    mode_set = {m.lower() for m in (work_modes or []) if m}

    results: list[OpportunityMatch] = []
    for opp in opportunities:
        if type_set and opp.type.lower() not in type_set:
            continue
        if field_set and opp.field.lower() not in field_set:
            continue
        if paid is not None and opp.paid is not paid:
            continue
        if mode_set and opp.work_mode.lower() not in mode_set:
            continue

        dist = haversine_km(lat, lng, opp.lat, opp.lng)
        if max_distance_km is not None and opp.work_mode != "remote" and dist > max_distance_km:
            continue

        left = days_until(opp.deadline, today=today)
        results.append(
            OpportunityMatch(
                **opp.model_dump(),
                distance_km=dist,
                days_left=left,
                match_score=72,
                why_it_fits=[
                    f"{opp.field} {opp.type.replace('_', ' ')} in {opp.neighborhood}",
                    opp.compensation,
                ],
                missing_requirements=[],
                coach_tip="Save this opportunity and review the checklist before applying.",
            )
        )

    if sort_by == "deadline":
        results.sort(key=lambda m: (m.days_left < 0, m.days_left, m.distance_km))
    elif sort_by == "match":
        results.sort(key=lambda m: (-m.match_score, m.distance_km))
    else:
        results.sort(key=lambda m: (m.distance_km, m.days_left))
    return results


GAP_PENALTY = 4


def score_opportunity(
    opp: Opportunity,
    intent: ParsedIntent,
    distance_km: float,
    days_left: int,
) -> tuple[int, list[str], list[str], str]:
    """Deterministic match scorer returning (score, why_it_fits, missing, coach_tip)."""
    # Score = share of the criteria the student actually specified that this role meets,
    # so scores stay spread out instead of piling up at the cap.
    earned = 0
    possible = 0
    why: list[str] = []
    missing: list[str] = []

    if intent.types:
        possible += 20
        if opp.type in intent.types:
            earned += 20
            why.append(f"Matches your goal: {opp.type.replace('_', ' ')}")

    if intent.fields:
        possible += 20
        if any(f.lower() == opp.field.lower() for f in intent.fields):
            earned += 20
            why.append(f"Directly in {opp.field}")

    if intent.paid is not None:
        possible += 10
        if opp.paid is intent.paid:
            earned += 10
            why.append(f"Pay preference matched ({opp.compensation})")
        else:
            missing.append("Unpaid role (credit/experience only)" if not opp.paid else "Paid role")

    if intent.work_modes:
        possible += 8
        if opp.work_mode in intent.work_modes:
            earned += 8
            why.append(f"Fits {opp.work_mode.replace('_', ' ')} preference")

    if intent.education_level:
        possible += 6
        if intent.education_level in opp.education_levels:
            earned += 6
            why.append(f"Open to {intent.education_level.replace('_', ' ')} students")
        else:
            missing.append(f"Primarily aimed at {', '.join(opp.education_levels)}")

    if intent.year is not None and opp.min_year is not None:
        possible += 6
        if intent.year >= opp.min_year:
            earned += 6
            why.append(f"Year {intent.year} meets Year {opp.min_year}+ requirement")
        else:
            missing.append(f"Prefers Year {opp.min_year}+ (you mentioned Year {intent.year})")

    possible += 10
    if opp.work_mode == "remote":
        earned += 4
        why.append("Remote-friendly - accessible from anywhere")
    elif distance_km <= 3.0:
        earned += 10
        why.append(f"Very close to your pin ({distance_km:.1f} km in {opp.neighborhood})")
    elif distance_km <= 8.0:
        earned += 6
        why.append(f"Short commute ({distance_km:.1f} km in {opp.neighborhood})")
    elif distance_km <= 14.0:
        earned += 2

    if 0 <= days_left <= 10:
        why.append(f"Deadline coming up soon ({days_left} days left)")
    elif days_left > 10:
        why.append(f"Time to prepare a strong application ({days_left} days left)")

    # Surface likely student gaps honestly & encouragingly
    skills_lower = {s.lower() for s in intent.skills}
    for req in opp.requirements:
        req_l = req.lower()
        if "portfolio" in req_l and "portfolio" not in skills_lower:
            missing.append("Link 1–3 class or personal projects as a starter portfolio")
        elif "figma" in req_l and "figma" not in skills_lower:
            missing.append("Show basic Figma wireframing / prototyping")
        elif "github" in req_l and "github" not in skills_lower:
            missing.append("Include a GitHub repo or hackathon project link")
        elif "python" in req_l and "python" not in skills_lower:
            missing.append("Highlight a small Python script or notebook")
        elif "sql" in req_l and "sql" not in skills_lower:
            missing.append("Brush up on basic SQL queries")
        elif "excel" in req_l and "excel" not in skills_lower:
            missing.append("Show spreadsheet / data summary comfort")

    # Each skill gap costs a few points, so roles you are closer to ready for rank higher
    gap_count = sum(1 for m in dict.fromkeys(missing))
    final_score = max(18, min(99, round(100 * (earned - GAP_PENALTY * gap_count) / possible)))

    # Deduplicate while preserving order
    why = list(dict.fromkeys(why))[:4]
    missing = list(dict.fromkeys(missing))[:3]

    if not why:
        why.append(f"Beginner-friendly {opp.field.lower()} opportunity in {opp.neighborhood}")

    if missing:
        coach_tip = f"Don't hold back! Quickest boost: {missing[0].lower()}."
    else:
        coach_tip = "Great fit — apply with 2 concrete project highlights before the deadline!"
    return final_score, why, missing, coach_tip
