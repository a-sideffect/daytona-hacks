"""Offline unit tests for geospatial helpers, filters, and deterministic scoring."""
from datetime import date

from app.data_store import (
    days_until,
    filter_opportunities,
    haversine_km,
    load_opportunities,
    score_opportunity,
)
from app.models import ParsedIntent


def test_dataset_loads_all_four_types():
    opps = load_opportunities()
    assert len(opps) >= 24
    types = {o.type for o in opps}
    assert types == {"education", "internship", "entry_level", "student_job"}


def test_haversine_distance_sanity():
    # NUS Kent Ridge to One-North is roughly 1.2 - 1.5 km
    dist = haversine_km(1.2966, 103.7764, 1.2994, 103.7874)
    assert 1.0 <= dist <= 1.8
    assert haversine_km(1.2966, 103.7764, 1.2966, 103.7764) == 0.0


def test_days_until_calculation():
    assert days_until("2026-12-25", today=date(2026, 12, 19)) == 6
    assert days_until("2026-12-10", today=date(2026, 12, 19)) == -9


def test_filter_opportunities_by_type_field_paid_and_distance():
    opps = load_opportunities()
    matches = filter_opportunities(
        opps,
        lat=1.2966,
        lng=103.7764,
        max_distance_km=12.0,
        types=["internship"],
        fields=["Design"],
        paid=True,
        sort_by="distance",
        today=date(2026, 12, 19),
    )
    assert len(matches) >= 2
    assert all(m.type == "internship" for m in matches)
    assert all(m.field == "Design" for m in matches)
    assert all(m.paid is True for m in matches)
    assert matches[0].distance_km <= matches[-1].distance_km


def test_score_opportunity_favors_matching_role_and_flags_gaps():
    opps = load_opportunities()
    target = next(o for o in opps if o.id == "opp-001")  # Paid Design Intern, Year 2+
    intent = ParsedIntent(
        raw_query="second-year paid design internship",
        types=["internship"],
        fields=["Design"],
        paid=True,
        education_level="undergrad",
        year=2,
        skills=[],
    )
    score, why, missing, tip = score_opportunity(target, intent, distance_km=1.3, days_left=17)
    assert score >= 85
    assert any("Design" in line for line in why)
    assert len(missing) >= 1  # portfolio/figma gap surfaced encouragingly
    assert tip
