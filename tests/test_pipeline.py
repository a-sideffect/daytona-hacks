"""Offline tests for the Qwen -> Daytona -> Nosana pipeline, drafting, and interview parsing."""
import json

from app.models import ApplyDraftRequest, InterviewParseRequest, SearchRequest
from app.pipeline import (
    generate_application_draft,
    parse_interview_invitation,
    run_opportunity_search,
)


def test_search_demo_mode_matches_example_query():
    res = run_opportunity_search(
        SearchRequest(
            query="I'm a second-year student looking for a paid design internship near me",
            lat=1.2966,
            lng=103.7764,
            demo_mode=True,
        )
    )
    assert res.demo_mode_active is True
    assert res.intent.year == 2
    assert res.intent.paid is True
    assert "Design" in res.intent.fields
    assert "internship" in res.intent.types
    assert res.total >= 2
    assert res.matches[0].field == "Design"
    assert res.matches[0].paid is True
    assert {t.sponsor for t in res.traces} == {"Qwen Cloud", "Daytona", "Nosana"}


def test_search_live_orchestration_with_mocked_sponsors():
    def fake_qwen(prompt, system):
        return json.dumps(
            {
                "types": ["internship"],
                "fields": ["Design"],
                "paid": True,
                "work_modes": [],
                "education_level": "undergrad",
                "year": 2,
                "skills": ["figma"],
                "location_hint": None,
                "max_distance_km": 12,
                "summary": "Year 2 paid design internship nearby",
            }
        )

    def fake_daytona(code):
        return json.dumps(
            [
                {"id": "opp-001", "distance_km": 1.25, "days_left": 17, "match_score": 97},
                {"id": "opp-002", "distance_km": 8.4, "days_left": 24, "match_score": 90},
                {"id": "opp-003", "distance_km": 0.4, "days_left": 10, "match_score": 93},
            ]
        )

    def fake_nosana(prompt, system):
        return json.dumps({"opp-001": "Your Figma skills make you a standout pick!"})

    res = run_opportunity_search(
        SearchRequest(query="paid design internship year 2 figma", demo_mode=False),
        qwen_fn=fake_qwen,
        daytona_fn=fake_daytona,
        nosana_fn=fake_nosana,
    )
    assert res.matches[0].id == "opp-001"
    assert res.matches[0].match_score == 97
    assert res.matches[0].coach_tip == "Your Figma skills make you a standout pick!"
    modes = {t.sponsor: t.mode for t in res.traces}
    assert modes == {"Qwen Cloud": "live", "Daytona": "live", "Nosana": "live"}


def test_application_draft_requires_human_approval():
    res = generate_application_draft(
        ApplyDraftRequest(
            opportunity_id="opp-001",
            student_name="Avery",
            student_profile="Year 2 HCI student with 2 Figma prototypes.",
            demo_mode=True,
        )
    )
    assert res.requires_human_approval is True
    assert res.approved is False
    assert "PixelKopi" in res.draft_message
    assert len(res.checklist) >= 2


def test_parse_interview_generates_gcal_and_ics():
    text = (
        "Hi! We would like to invite you to an interview with PixelKopi Studio "
        "for the Product Design Intern role on 23 December 2026 at 2:30 PM SGT "
        "via Google Meet: https://meet.google.com/abc-defg-hij"
    )
    res = parse_interview_invitation(InterviewParseRequest(text=text, demo_mode=True))
    assert res.event.date == "2026-12-23"
    assert res.event.start_time == "14:30"
    assert "calendar.google.com/calendar/render" in res.google_calendar_url
    assert "BEGIN:VCALENDAR" in res.ics_content
    assert "BEGIN:VALARM" in res.ics_content
    assert "meet.google.com" in res.event.location_or_link


def test_interview_without_date_or_time_is_flagged():
    res = parse_interview_invitation(
        InterviewParseRequest(text="We would love to interview you soon!", demo_mode=True)
    )
    assert res.event.needs_check == ["date", "start_time"]


def test_interview_date_without_year_uses_next_occurrence():
    from datetime import date

    from app.pipeline import _find_interview_date

    today = date(2026, 12, 19)
    assert _find_interview_date("Interview on 5 January at 3pm", today) == "2027-01-05"
    assert _find_interview_date("Interview on Dec 23rd at 3pm", today) == "2026-12-23"
    assert _find_interview_date("Interview on 31 February", today) is None
