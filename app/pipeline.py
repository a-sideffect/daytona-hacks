"""Multi-sponsor orchestration pipeline for NextStep Map.

1. Qwen Cloud  -> understands natural-language student intent & drafts applications
2. Daytona     -> runs a server-built Python Haversine + eligibility scoring script in an isolated sandbox
3. Nosana GPUs -> generates encouraging fit explanations & parses interview invites
"""
from __future__ import annotations

import json
import re
import time
from datetime import date, datetime, timedelta
from typing import Any, Callable, Optional
from urllib.parse import quote

from app.cv import score_cv_fit
from app.data_store import (
    GAP_PENALTY,
    KNOWN_LOCATIONS,
    days_until,
    get_opportunity_by_id,
    haversine_km,
    load_opportunities,
    score_opportunity,
)
from app.models import (
    ApplyDraftRequest,
    ApplyDraftResponse,
    InterviewEvent,
    InterviewParseRequest,
    InterviewParseResponse,
    Opportunity,
    OpportunityMatch,
    OpportunityType,
    ParsedIntent,
    SearchRequest,
    SearchResponse,
    SponsorStepTrace,
    WorkMode,
)
from app.sponsors import (
    ask_nosana,
    ask_qwen,
    global_demo_mode,
    is_configured,
    run_daytona_code,
)


def _strip_json_fences(text: str) -> str:
    match = re.search(r"```(?:json)?\s*(.*?)```", text, re.S | re.I)
    if match:
        return match.group(1).strip()
    # Fallback: extract first {...} block
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        return text[start : end + 1]
    return text.strip()


def _parse_intent_locally(query: str) -> ParsedIntent:
    """Deterministic student-query intent parser used in Demo Mode / fallback."""
    q = query.strip()
    ql = q.lower()

    types: list[OpportunityType] = []
    if any(w in ql for w in ["intern", "internship", "industrial attachment"]):
        types.append("internship")
    if any(w in ql for w in ["course", "scholarship", "bootcamp", "fellowship", "grant", "workshop", "education", "study", "learn"]):
        types.append("education")
    if any(w in ql for w in ["entry", "junior", "graduate", "grad role", "full-time", "full time", "first job"]):
        types.append("entry_level")
    if any(w in ql for w in ["part-time", "part time", "student job", "weekend", "campus", "tutor", "flexible", "side job"]):
        types.append("student_job")

    fields: list[str] = []
    field_map = {
        "Design": ["design", "ux", "ui", "figma", "graphic", "brand", "creative", "product design"],
        "Tech": ["tech", "software", "coding", "code", "developer", "frontend", "backend", "ai", "data", "python", "cs", "computer"],
        "Business": ["business", "marketing", "product", "analyst", "finance", "fintech", "growth", "partnerships"],
        "Sustainability": ["sustainability", "climate", "green", "eco", "solar", "farm", "waste", "esg"],
        "Media": ["media", "video", "content", "social", "podcast", "audio", "storytelling", "film"],
        "Research": ["research", "lab", "urop", "study", "mobility", "qa"],
    }
    for field_name, keywords in field_map.items():
        if any(re.search(rf"\b{re.escape(kw)}\b", ql) for kw in keywords):
            fields.append(field_name)

    paid: Optional[bool] = None
    if re.search(r"\bunpaid\b", ql):
        paid = False
    elif re.search(r"\bpaid\b|\bsalary\b|\bstipend\b|\bmoney\b|\ballowance\b|\bearn\b", ql):
        paid = True

    work_modes: list[WorkMode] = []
    if "remote" in ql or "work from home" in ql or "wfh" in ql:
        work_modes.append("remote")
    if "hybrid" in ql:
        work_modes.append("hybrid")
    if "in person" in ql or "in-person" in ql or "onsite" in ql or "on-site" in ql:
        work_modes.append("in_person")

    education_level: Optional[str] = None
    if any(w in ql for w in ["high school", "jc ", "junior college", "secondary", "poly"]):
        education_level = "high_school"
    elif any(w in ql for w in ["master", "phd", "postgrad"]):
        education_level = "grad"
    elif any(w in ql for w in ["undergrad", "university", "uni", "year", "student", "second-year", "first-year", "third-year", "final-year"]):
        education_level = "undergrad"

    year: Optional[int] = None
    year_words = {"first": 1, "1st": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3, "fourth": 4, "4th": 4, "final": 4}
    for word, val in year_words.items():
        if re.search(rf"\b{word}[\s-]*year\b|\byear\s*{val}\b|\by{val}\b", ql):
            year = val
            break

    skills: list[str] = []
    for skill in ["figma", "python", "github", "sql", "excel", "portfolio", "react", "canva", "video"]:
        if skill in ql:
            skills.append(skill)

    location_hint: Optional[str] = None
    for place in KNOWN_LOCATIONS:
        if place in ql:
            location_hint = place
            break

    max_distance_km: Optional[float] = None
    dist_match = re.search(r"(?:within|under|less than)\s*(\d+(?:\.\d+)?)\s*km", ql)
    if dist_match:
        max_distance_km = float(dist_match.group(1))
    elif "near me" in ql or "nearby" in ql or "close" in ql:
        max_distance_km = 10.0

    parts = []
    if year:
        parts.append(f"Year {year}")
    if paid is True:
        parts.append("paid")
    elif paid is False:
        parts.append("unpaid")
    if fields:
        parts.append("/".join(fields))
    if types:
        parts.append(", ".join(t.replace("_", " ") for t in types))
    if location_hint:
        parts.append(f"near {location_hint.title()}")
    elif max_distance_km:
        parts.append(f"within {max_distance_km:g} km")

    summary = "Looking for " + " ".join(parts) if parts else (f"Exploring opportunities matching '{q}'" if q else "Showing all nearby student opportunities")
    return ParsedIntent(
        raw_query=q,
        types=types,
        fields=fields,
        paid=paid,
        work_modes=work_modes,
        education_level=education_level,
        year=year,
        skills=skills,
        location_hint=location_hint,
        max_distance_km=max_distance_km,
        summary=summary,
    )


def _build_daytona_scoring_script(
    candidates: list[Opportunity],
    intent: ParsedIntent,
    lat: float,
    lng: float,
) -> str:
    payload = {
        "lat": lat,
        "lng": lng,
        "today": date.today().isoformat(),
        "gap_penalty": GAP_PENALTY,
        "intent": intent.model_dump(),
        "candidates": [
            {
                "id": c.id,
                "lat": c.lat,
                "lng": c.lng,
                "type": c.type,
                "field": c.field,
                "paid": c.paid,
                "work_mode": c.work_mode,
                "education_levels": c.education_levels,
                "min_year": c.min_year,
                "deadline": c.deadline,
                "requirements": c.requirements,
            }
            for c in candidates
        ],
    }
    encoded = json.dumps(payload)
    return (
        "import json, math\n"
        "from datetime import datetime\n"
        f"data = json.loads({encoded!r})\n"
        "def haversine(lat1, lng1, lat2, lng2):\n"
        "    r = 6371.0\n"
        "    p1, p2 = math.radians(lat1), math.radians(lat2)\n"
        "    dp, dl = math.radians(lat2 - lat1), math.radians(lng2 - lng1)\n"
        "    a = math.sin(dp/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2\n"
        "    return round(2 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1 - a))), 2)\n"
        "today = datetime.strptime(data['today'], '%Y-%m-%d').date()\n"
        "intent = data['intent']\n"
        "out = []\n"
        "for c in data['candidates']:\n"
        "    d = haversine(data['lat'], data['lng'], c['lat'], c['lng'])\n"
        "    days_left = (datetime.strptime(c['deadline'], '%Y-%m-%d').date() - today).days\n"
        "    earned, possible, gaps = 0, 0, 0\n"
        "    if intent['types']:\n"
        "        possible += 20; earned += 20 if c['type'] in intent['types'] else 0\n"
        "    if intent['fields']:\n"
        "        possible += 20; earned += 20 if c['field'].lower() in [f.lower() for f in intent['fields']] else 0\n"
        "    if intent['paid'] is not None:\n"
        "        possible += 10\n"
        "        if c['paid'] is intent['paid']: earned += 10\n"
        "        else: gaps += 1\n"
        "    if intent['work_modes']:\n"
        "        possible += 8; earned += 8 if c['work_mode'] in intent['work_modes'] else 0\n"
        "    if intent['education_level']:\n"
        "        possible += 6\n"
        "        if intent['education_level'] in c['education_levels']: earned += 6\n"
        "        else: gaps += 1\n"
        "    if intent['year'] is not None and c['min_year'] is not None:\n"
        "        possible += 6\n"
        "        if intent['year'] >= c['min_year']: earned += 6\n"
        "        else: gaps += 1\n"
        "    possible += 10\n"
        "    if c['work_mode'] == 'remote': earned += 4\n"
        "    elif d <= 3.0: earned += 10\n"
        "    elif d <= 8.0: earned += 6\n"
        "    elif d <= 14.0: earned += 2\n"
        "    skills = {x.lower() for x in intent['skills']}\n"
        "    seen = set()\n"
        "    for req in c['requirements']:\n"
        "        r = req.lower()\n"
        "        for kw in ('portfolio', 'figma', 'github', 'python', 'sql', 'excel'):\n"
        "            if kw in r and kw not in skills:\n"
        "                if kw not in seen: seen.add(kw); gaps += 1\n"
        "                break\n"
        "    s = round(100 * (earned - data['gap_penalty'] * gaps) / possible)\n"
        "    out.append({'id': c['id'], 'distance_km': d, 'days_left': days_left, 'match_score': max(18, min(99, s))})\n"
        "print(json.dumps(out))\n"
    )


def run_opportunity_search(
    req: SearchRequest,
    *,
    qwen_fn: Callable[[str, str], str] = ask_qwen,
    daytona_fn: Callable[[str], str] = run_daytona_code,
    nosana_fn: Callable[[str, str], Optional[str]] = ask_nosana,
    opportunities: Optional[list[Opportunity]] = None,
) -> SearchResponse:
    """Execute the full Qwen -> Daytona -> Nosana opportunity discovery pipeline."""
    demo_active = req.demo_mode or global_demo_mode()
    all_opps = opportunities if opportunities is not None else load_opportunities()
    traces: list[SponsorStepTrace] = []

    # ── Stage 1: Qwen Cloud (Intent Understanding) ───────────────────────────
    t0 = time.perf_counter()
    if req.query.strip() and not demo_active and (qwen_fn is not ask_qwen or is_configured("QWEN_API_KEY")):
        system_prompt = (
            "Extract a student's opportunity search intent as strict JSON with keys: "
            "types (subset of ['education','internship','entry_level','student_job']), "
            "fields (subset of ['Design','Tech','Business','Sustainability','Media','Research']), "
            "paid (true/false/null), work_modes (subset of ['in_person','hybrid','remote']), "
            "education_level ('high_school'/'undergrad'/'grad'/null), year (int or null), "
            "skills (list of lowercase strings), location_hint (string or null), "
            "max_distance_km (number or null), summary (short friendly sentence). "
            "Reply ONLY with JSON."
        )
        try:
            raw = qwen_fn(req.query, system_prompt)
            data = json.loads(_strip_json_fences(raw))
            intent = ParsedIntent(raw_query=req.query, **data)
            traces.append(
                SponsorStepTrace(
                    sponsor="Qwen Cloud",
                    action="Parse student intent",
                    mode="live",
                    latency_ms=int((time.perf_counter() - t0) * 1000),
                    summary=intent.summary or "Extracted structured search filters from natural language.",
                    evidence=intent.model_dump(exclude_none=True),
                )
            )
        except Exception as exc:
            intent = _parse_intent_locally(req.query)
            traces.append(
                SponsorStepTrace(
                    sponsor="Qwen Cloud",
                    action="Parse student intent",
                    mode="fallback",
                    latency_ms=int((time.perf_counter() - t0) * 1000),
                    summary=f"Fell back to local parser ({exc.__class__.__name__}): {intent.summary}",
                    evidence=intent.model_dump(exclude_none=True),
                )
            )
    else:
        intent = _parse_intent_locally(req.query)
        mode = "demo" if req.query.strip() else "skipped"
        traces.append(
            SponsorStepTrace(
                sponsor="Qwen Cloud",
                action="Parse student intent",
                mode=mode,
                latency_ms=int((time.perf_counter() - t0) * 1000),
                summary=intent.summary,
                evidence=intent.model_dump(exclude_none=True),
            )
        )

    # Merge explicit UI filters (UI controls always win over inferred intent)
    active_types = req.types or intent.types
    active_fields = req.fields or intent.fields
    active_paid = req.paid if req.paid is not None else intent.paid
    active_modes = req.work_modes or intent.work_modes
    active_distance = req.max_distance_km if req.max_distance_km is not None else intent.max_distance_km

    # Update origin if query explicitly mentions a known SG hub and user left default coords
    search_lat, search_lng = req.lat, req.lng
    if intent.location_hint and intent.location_hint.lower() in KNOWN_LOCATIONS:
        if abs(req.lat - 1.2966) < 0.001 and abs(req.lng - 103.7764) < 0.001:
            search_lat, search_lng = KNOWN_LOCATIONS[intent.location_hint.lower()]

    # Filter candidates deterministically first so Daytona scores the relevant slice
    candidates: list[Opportunity] = []
    for opp in all_opps:
        if active_types and opp.type not in active_types:
            continue
        if active_fields and opp.field not in active_fields:
            continue
        if active_paid is not None and opp.paid is not active_paid:
            continue
        if active_modes and opp.work_mode not in active_modes:
            continue
        if active_distance is not None and opp.work_mode != "remote":
            if haversine_km(search_lat, search_lng, opp.lat, opp.lng) > active_distance:
                continue
        candidates.append(opp)

    # ── Stage 2: Daytona Sandbox (Safe Geo + Eligibility Scoring) ────────────
    scoring_script = _build_daytona_scoring_script(candidates, intent, search_lat, search_lng)
    daytona_metrics: dict[str, dict[str, Any]] = {}
    t1 = time.perf_counter()
    if candidates and not demo_active and (daytona_fn is not run_daytona_code or is_configured("DAYTONA_API_KEY")):
        try:
            output = daytona_fn(scoring_script)
            parsed = json.loads(output)
            for row in parsed:
                daytona_metrics[row["id"]] = row
            traces.append(
                SponsorStepTrace(
                    sponsor="Daytona",
                    action="Sandboxed geo-match scoring",
                    mode="live",
                    latency_ms=int((time.perf_counter() - t1) * 1000),
                    summary=f"Scored {len(parsed)} opportunities in an isolated Daytona sandbox and deleted it.",
                    evidence={
                        "script_lines": len(scoring_script.splitlines()),
                        "script_preview": scoring_script[:420] + "...",
                        "sample_output": parsed[:3],
                    },
                )
            )
        except Exception as exc:
            traces.append(
                SponsorStepTrace(
                    sponsor="Daytona",
                    action="Sandboxed geo-match scoring",
                    mode="fallback",
                    latency_ms=int((time.perf_counter() - t1) * 1000),
                    summary=f"Used local scorer ({exc.__class__.__name__}) for {len(candidates)} opportunities.",
                    evidence={"script_lines": len(scoring_script.splitlines())},
                )
            )
    else:
        traces.append(
            SponsorStepTrace(
                sponsor="Daytona",
                action="Sandboxed geo-match scoring",
                mode="demo" if candidates else "skipped",
                latency_ms=int((time.perf_counter() - t1) * 1000),
                summary=f"Computed Haversine distances & match scores for {len(candidates)} opportunities (demo mode).",
                evidence={"script_lines": len(scoring_script.splitlines()), "script_preview": scoring_script[:420] + "..."},
            )
        )

    matches: list[OpportunityMatch] = []
    for opp in candidates:
        dist = haversine_km(search_lat, search_lng, opp.lat, opp.lng)
        left = days_until(opp.deadline)
        det_score, why, missing, coach_tip = score_opportunity(opp, intent, dist, left)
        if opp.id in daytona_metrics:
            dm = daytona_metrics[opp.id]
            dist = float(dm.get("distance_km", dist))
            left = int(dm.get("days_left", left))
            det_score = int(dm.get("match_score", det_score))
        if req.cv:
            cv_score, cv_why, missing, coach_tip = score_cv_fit(opp, req.cv)
            nearby = opp.work_mode == "remote" or dist <= 5
            if nearby:
                cv_why.append("Remote" if opp.work_mode == "remote" else f"Close to you ({dist:.1f} km)")
            # With a typed search too, the CV and the request each count for half
            det_score = round((cv_score + det_score) / 2) if req.query.strip() else cv_score + (4 if nearby else 0)
            det_score = max(5, min(99, det_score))
            why = cv_why[:4] or [f"{opp.field} opportunity in {opp.neighborhood}"]
        matches.append(
            OpportunityMatch(
                **opp.model_dump(),
                distance_km=dist,
                days_left=left,
                match_score=det_score,
                why_it_fits=why,
                missing_requirements=missing,
                coach_tip=coach_tip,
            )
        )

    if req.sort_by == "distance":
        matches.sort(key=lambda m: (m.distance_km, -m.match_score))
    elif req.sort_by == "deadline":
        matches.sort(key=lambda m: (m.days_left < 0, m.days_left, -m.match_score))
    else:
        matches.sort(key=lambda m: (-m.match_score, m.distance_km))

    # ── Stage 3: Nosana GPUs (Encouraging Open-Model Coach Tips) ─────────────
    t2 = time.perf_counter()
    top = matches[:3]
    # Gaps found in a CV stay on this server, so CV-based tips are written locally and not by Nosana
    if top and not req.cv and not demo_active and (nosana_fn is not ask_nosana or (is_configured("NOSANA_API_KEY") and is_configured("NOSANA_MODEL"))):
        try:
            brief = json.dumps(
                [{"id": m.id, "title": m.title, "org": m.organization, "missing": m.missing_requirements} for m in top]
            )
            reply = nosana_fn(
                f"Student request: {req.query or 'Exploring nearby options'}\nTop matches: {brief}\n"
                "Return strict JSON mapping each opportunity id to a single encouraging 1-sentence coach_tip.",
                "You are a warm, practical mentor for students with little work experience. Reply ONLY with JSON.",
            )
            if reply:
                tips = json.loads(_strip_json_fences(reply))
                for m in top:
                    if isinstance(tips.get(m.id), str) and tips[m.id].strip():
                        m.coach_tip = tips[m.id].strip()
                traces.append(
                    SponsorStepTrace(
                        sponsor="Nosana",
                        action="Open-model fit coaching",
                        mode="live",
                        latency_ms=int((time.perf_counter() - t2) * 1000),
                        summary=f"Generated personalized encouraging tips for top {len(top)} matches on Nosana GPUs.",
                        evidence=tips,
                    )
                )
            else:
                traces.append(
                    SponsorStepTrace(
                        sponsor="Nosana",
                        action="Open-model fit coaching",
                        mode="skipped",
                        latency_ms=int((time.perf_counter() - t2) * 1000),
                        summary="Nosana skipped (set NOSANA_API_KEY and NOSANA_MODEL to enable live GPU coaching).",
                    )
                )
        except Exception as exc:
            traces.append(
                SponsorStepTrace(
                    sponsor="Nosana",
                    action="Open-model fit coaching",
                    mode="fallback",
                    latency_ms=int((time.perf_counter() - t2) * 1000),
                    summary=f"Used built-in coach guidance ({exc.__class__.__name__}).",
                )
            )
    else:
        traces.append(
            SponsorStepTrace(
                sponsor="Nosana",
                action="Open-model fit coaching",
                mode="skipped" if req.cv or not top else "demo",
                latency_ms=int((time.perf_counter() - t2) * 1000),
                summary=(
                    "Not used: tips based on your CV are written on this server."
                    if req.cv
                    else f"Prepared encouraging coach tips for top {len(top)} matches (demo mode)."
                ),
            )
        )

    return SearchResponse(
        intent=intent,
        matches=matches,
        total=len(matches),
        demo_mode_active=demo_active,
        traces=traces,
    )


def generate_application_draft(
    req: ApplyDraftRequest,
    *,
    qwen_fn: Callable[[str, str], str] = ask_qwen,
) -> ApplyDraftResponse:
    """Draft a tailored student application note that always requires human approval."""
    opp = get_opportunity_by_id(req.opportunity_id)
    if opp is None:
        raise ValueError(f"Opportunity not found: {req.opportunity_id}")

    demo_active = req.demo_mode or global_demo_mode()
    name = req.student_name.strip() or "[Your Name]"
    profile = req.student_profile.strip() or "Second-year student eager to learn through hands-on projects."
    traces: list[SponsorStepTrace] = []
    t0 = time.perf_counter()

    if not demo_active and (qwen_fn is not ask_qwen or is_configured("QWEN_API_KEY")):
        prompt = (
            f"Opportunity: {opp.title} at {opp.organization} ({opp.type}, {opp.field}, {opp.compensation})\n"
            f"Summary: {opp.summary}\nRequirements: {opp.requirements}\n"
            f"Student name: {name}\nStudent background: {profile}\n"
            "Return strict JSON with keys: subject_line, draft_message (warm, concise 120-160 words), "
            "highlights (list of 3 short bullets tying student strengths to the role), "
            "checklist (list of 3 concrete items to verify before sending)."
        )
        try:
            raw = qwen_fn(prompt, "You help students write honest, enthusiastic applications. Reply ONLY with JSON.")
            data = json.loads(_strip_json_fences(raw))
            traces.append(
                SponsorStepTrace(
                    sponsor="Qwen Cloud",
                    action="Draft tailored application",
                    mode="live",
                    latency_ms=int((time.perf_counter() - t0) * 1000),
                    summary=f"Drafted tailored note for {opp.title} at {opp.organization}.",
                )
            )
            return ApplyDraftResponse(
                opportunity_id=opp.id,
                opportunity_title=opp.title,
                organization=opp.organization,
                subject_line=data.get("subject_line", f"Application: {opp.title} — {name}"),
                draft_message=data.get("draft_message", ""),
                highlights=data.get("highlights", [])[:4],
                checklist=data.get("checklist", [])[:4],
                requires_human_approval=True,
                approved=False,
                traces=traces,
            )
        except Exception as exc:
            traces.append(
                SponsorStepTrace(
                    sponsor="Qwen Cloud",
                    action="Draft tailored application",
                    mode="fallback",
                    latency_ms=int((time.perf_counter() - t0) * 1000),
                    summary=f"Used template drafter ({exc.__class__.__name__}).",
                )
            )
    else:
        traces.append(
            SponsorStepTrace(
                sponsor="Qwen Cloud",
                action="Draft tailored application",
                mode="demo",
                latency_ms=int((time.perf_counter() - t0) * 1000),
                summary=f"Prepared tailored starter draft for {opp.title} (demo mode).",
            )
        )

    highlights = [
        f"Directly aligned with your interest in {opp.field} ({opp.type.replace('_', ' ')}).",
        f"Frames your background honestly: {profile[:95]}",
        f"References {opp.organization}'s focus on {opp.summary.split('.')[0].lower()}.",
    ]
    checklist = [
        f"Confirm you meet: {opp.requirements[0]}" if opp.requirements else "Review role eligibility.",
        "Attach your CV and link 1–2 relevant class or personal projects.",
        f"Double-check the deadline ({opp.deadline}) and review every line before sending.",
    ]
    draft = (
        f"Hi {opp.organization} team,\n\n"
        f"I'm {name}, and I'm excited to apply for the {opp.title} opportunity. "
        f"{profile} Your work — {opp.summary} — really resonated with what I want to learn next.\n\n"
        f"I'd love to contribute energy, curiosity, and rapid learning while supporting your team. "
        f"I've included my latest work samples and would be happy to share more context.\n\n"
        f"Warm regards,\n{name}"
    )
    return ApplyDraftResponse(
        opportunity_id=opp.id,
        opportunity_title=opp.title,
        organization=opp.organization,
        subject_line=f"Application: {opp.title} — {name}",
        draft_message=draft,
        highlights=highlights,
        checklist=checklist,
        requires_human_approval=True,
        approved=False,
        traces=traces,
    )


_MONTH = (
    r"(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|"
    r"Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
)


def _find_interview_date(text: str, today: Optional[date] = None) -> Optional[str]:
    """Find YYYY-MM-DD, '23 December 2026' or 'Dec 23, 2026'. Without a year, pick the next such day."""
    ref = today or date.today()
    iso_m = re.search(r"\b(20\d{2})-(\d{2})-(\d{2})\b", text)
    dmy_m = re.search(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+{_MONTH}\b\s*,?\s*(20\d{{2}})?\b", text, re.I)
    mdy_m = re.search(rf"\b{_MONTH}\s+(\d{{1,2}})(?:st|nd|rd|th)?\b\s*,?\s*(20\d{{2}})?\b", text, re.I)
    try:
        if iso_m:
            return date(*(int(g) for g in iso_m.groups())).isoformat()
        if dmy_m:
            day, mon, yr = dmy_m.groups()
        elif mdy_m:
            mon, day, yr = mdy_m.groups()
        else:
            return None
        found = datetime.strptime(f"{day} {mon[:3].title()} {yr or ref.year}", "%d %b %Y").date()
        if not yr and found < ref:
            found = found.replace(year=ref.year + 1)
        return found.isoformat()
    except ValueError:
        return None


def _parse_interview_locally(text: str) -> InterviewEvent:
    """Deterministic fallback parser for common interview invitation emails."""
    clean = " ".join(text.split())
    company = "Hiring Team"
    role = "Student Interview"

    comp_match = re.search(r"(?:at|from|with)\s+([A-Z][A-Za-z0-9&\s]{2,28}?)(?:\s+for|\s+team|\s+on|\s+via|[.,!]|$)", text)
    if comp_match:
        company = comp_match.group(1).strip()

    role_match = re.search(r"(?:for the|for our|role:|position:)\s+([A-Za-z0-9/()&\s-]{3,45}?)(?:\s+role|\s+position|\s+on|[.,!]|$)", text, re.I)
    if role_match:
        role = role_match.group(1).strip()

    needs_check: list[str] = []
    parsed_date = _find_interview_date(text)
    if not parsed_date:
        needs_check.append("date")
        parsed_date = (date.today() + timedelta(days=3)).isoformat()

    # Time extraction (supports 2:30 PM, 14:30, 3pm)
    start_time = "14:00"
    end_time = "14:45"
    t_m = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", text, re.I)
    if t_m:
        hr = int(t_m.group(1))
        mn = int(t_m.group(2) or 0)
        ampm = t_m.group(3).lower()
        if ampm == "pm" and hr != 12:
            hr += 12
        if ampm == "am" and hr == 12:
            hr = 0
        dt_start = datetime.strptime(f"{parsed_date} {hr:02d}:{mn:02d}", "%Y-%m-%d %H:%M")
        dt_end = dt_start + timedelta(minutes=45)
        start_time = dt_start.strftime("%H:%M")
        end_time = dt_end.strftime("%H:%M")
    else:
        t24 = re.search(r"\b([01]?\d|2[0-3]):([0-5]\d)\b", text)
        if t24:
            dt_start = datetime.strptime(f"{parsed_date} {int(t24.group(1)):02d}:{t24.group(2)}", "%Y-%m-%d %H:%M")
            dt_end = dt_start + timedelta(minutes=45)
            start_time = dt_start.strftime("%H:%M")
            end_time = dt_end.strftime("%H:%M")
        else:
            needs_check.append("start_time")

    link_m = re.search(r"https?://\S+", text)
    if link_m:
        location = link_m.group(0).rstrip(".,)")
    elif "google meet" in clean.lower():
        location = "Google Meet (check email for link)"
    elif "zoom" in clean.lower():
        location = "Zoom (check email for link)"
    else:
        location = "Check invitation email for venue/link"

    return InterviewEvent(
        title=f"Interview: {role} @ {company}",
        company=company,
        role=role,
        date=parsed_date,
        start_time=start_time,
        end_time=end_time,
        timezone="Asia/Singapore",
        location_or_link=location,
        prep_tips=[
            "Keep 2 short project stories ready (problem, what you built, what you learned).",
            "Test your microphone/link 10 minutes early.",
            "Prepare 2 thoughtful questions to ask the interviewer.",
        ],
        needs_check=needs_check,
    )


def build_google_calendar_url(event: InterviewEvent) -> str:
    start_dt = datetime.strptime(f"{event.date} {event.start_time}", "%Y-%m-%d %H:%M")
    end_dt = datetime.strptime(f"{event.date} {event.end_time}", "%Y-%m-%d %H:%M")
    dates_param = f"{start_dt.strftime('%Y%m%dT%H%M%S')}/{end_dt.strftime('%Y%m%dT%H%M%S')}"
    details = "Prep tips:\n- " + "\n- ".join(event.prep_tips) if event.prep_tips else "Added via NextStep Map."
    return (
        "https://calendar.google.com/calendar/render?action=TEMPLATE"
        f"&text={quote(event.title)}"
        f"&dates={dates_param}"
        f"&ctz={quote(event.timezone)}"
        f"&details={quote(details)}"
        f"&location={quote(event.location_or_link)}"
    )


def build_ics_content(event: InterviewEvent) -> str:
    start_dt = datetime.strptime(f"{event.date} {event.start_time}", "%Y-%m-%d %H:%M")
    end_dt = datetime.strptime(f"{event.date} {event.end_time}", "%Y-%m-%d %H:%M")
    uid = f"{start_dt.strftime('%Y%m%dT%H%M%S')}-{re.sub(r'[^a-z0-9]', '', event.company.lower())}@nextstep-map"
    summary = event.title.replace("\n", " ")
    location = event.location_or_link.replace("\n", " ")
    desc = " | ".join(event.prep_tips).replace("\n", " ")
    return "\r\n".join(
        [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "PRODID:-//NextStep Map//Student Interview Calendar//EN",
            "CALSCALE:GREGORIAN",
            "METHOD:PUBLISH",
            "BEGIN:VEVENT",
            f"UID:{uid}",
            f"DTSTART;TZID={event.timezone}:{start_dt.strftime('%Y%m%dT%H%M%S')}",
            f"DTEND;TZID={event.timezone}:{end_dt.strftime('%Y%m%dT%H%M%S')}",
            f"SUMMARY:{summary}",
            f"LOCATION:{location}",
            f"DESCRIPTION:{desc}",
            "BEGIN:VALARM",
            "TRIGGER:-PT30M",
            "ACTION:DISPLAY",
            f"DESCRIPTION:Reminder: {summary} starts in 30 minutes!",
            "END:VALARM",
            "END:VEVENT",
            "END:VCALENDAR",
            "",
        ]
    )


def parse_interview_invitation(
    req: InterviewParseRequest,
    *,
    nosana_fn: Callable[[str, str], Optional[str]] = ask_nosana,
    qwen_fn: Callable[[str, str], str] = ask_qwen,
) -> InterviewParseResponse:
    """Recognize interview details and build Google Calendar + .ics reminder outputs."""
    demo_active = req.demo_mode or global_demo_mode()
    traces: list[SponsorStepTrace] = []
    event: Optional[InterviewEvent] = None

    extract_system = (
        "Extract interview invitation details as strict JSON with keys: "
        "title, company, role, date (YYYY-MM-DD), start_time (HH:MM 24h), end_time (HH:MM 24h), "
        "timezone ('Asia/Singapore'), location_or_link, prep_tips (list of 3 concise student tips). "
        "Reply ONLY with JSON."
    )

    if not demo_active:
        t0 = time.perf_counter()
        if nosana_fn is not ask_nosana or (is_configured("NOSANA_API_KEY") and is_configured("NOSANA_MODEL")):
            try:
                raw = nosana_fn(req.text, extract_system)
                if raw:
                    data = json.loads(_strip_json_fences(raw))
                    event = InterviewEvent(**data)
                    traces.append(
                        SponsorStepTrace(
                            sponsor="Nosana",
                            action="Recognize interview invite",
                            mode="live",
                            latency_ms=int((time.perf_counter() - t0) * 1000),
                            summary=f"Extracted {event.company} interview on {event.date} at {event.start_time}.",
                        )
                    )
            except Exception as exc:
                traces.append(
                    SponsorStepTrace(
                        sponsor="Nosana",
                        action="Recognize interview invite",
                        mode="fallback",
                        latency_ms=int((time.perf_counter() - t0) * 1000),
                        summary=f"Falling back ({exc.__class__.__name__}).",
                    )
                )

        if event is None and (qwen_fn is not ask_qwen or is_configured("QWEN_API_KEY")):
            t1 = time.perf_counter()
            try:
                raw = qwen_fn(req.text, extract_system)
                data = json.loads(_strip_json_fences(raw))
                event = InterviewEvent(**data)
                traces.append(
                    SponsorStepTrace(
                        sponsor="Qwen Cloud",
                        action="Recognize interview invite",
                        mode="live",
                        latency_ms=int((time.perf_counter() - t1) * 1000),
                        summary=f"Extracted {event.company} interview on {event.date} at {event.start_time}.",
                    )
                )
            except Exception as exc:
                traces.append(
                    SponsorStepTrace(
                        sponsor="Qwen Cloud",
                        action="Recognize interview invite",
                        mode="fallback",
                        latency_ms=int((time.perf_counter() - t1) * 1000),
                        summary=f"Used local date/time parser ({exc.__class__.__name__}).",
                    )
                )

    if event is None:
        t2 = time.perf_counter()
        event = _parse_interview_locally(req.text)
        traces.append(
            SponsorStepTrace(
                sponsor="Nosana",
                action="Recognize interview invite",
                mode="demo" if demo_active else "fallback",
                latency_ms=int((time.perf_counter() - t2) * 1000),
                summary=(
                    f"Extracted {event.company} interview on {event.date} at {event.start_time} "
                    + (
                        "with the offline parser (demo mode). Turn Demo Mode off to run this on Nosana GPUs."
                        if demo_active
                        else "with the offline parser because Nosana and Qwen were unavailable."
                    )
                ),
            )
        )

    return InterviewParseResponse(
        event=event,
        google_calendar_url=build_google_calendar_url(event),
        ics_content=build_ics_content(event),
        notification_preview=f"Reminder set: {event.title} on {event.date} at {event.start_time} ({event.timezone}).",
        traces=traces,
    )
