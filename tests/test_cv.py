"""Offline tests for CV reading, matching and the upload endpoint."""
import io
import zipfile
from datetime import date

from fastapi.testclient import TestClient

from app.cv import MAX_CV_BYTES, build_cv_profile, score_cv_fit
from app.data_store import get_opportunity_by_id
from app.main import app
from app.models import CvProfile, SearchRequest
from app.pipeline import run_opportunity_search

client = TestClient(app)

DESIGN_CV = """Sample Student
Bachelor of Arts in Industrial Design, National University of Singapore, expected May 2029
UX volunteer: ran user interviews, built wireframes and prototypes in Figma
Graphic design lead, posters in Illustrator and Canva
Portfolio: example.org
"""


def make_docx(text: str, prefix: str = "") -> bytes:
    body = "".join(f"<w:p><w:r><w:t>{line}</w:t></w:r></w:p>" for line in text.splitlines())
    xml = (
        f'<?xml version="1.0"?>{prefix}<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{body}</w:body></w:document>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", xml)
    return buf.getvalue()


def test_profile_reads_skills_level_and_estimated_year():
    cv = build_cv_profile(DESIGN_CV, today=date(2026, 12, 19))
    assert {"Figma", "Illustrator", "Canva", "Wireframing", "Portfolio"} <= set(cv.skills)
    assert cv.fields[0] == "Design"
    assert cv.education_level == "undergrad"
    assert cv.year == 2


def test_lookalike_words_are_not_skills():
    skills = build_cv_profile("I excel in teamwork and react to change. I go to class. Built from scratch.").skills
    assert not {"Spreadsheets", "React", "Go", "R", "Scratch"} & set(skills)


def test_cv_ranks_fitting_jobs_first_and_explains_gaps():
    cv = CvProfile(skills=["Python", "SQL", "Pandas", "APIs"], fields=["Tech"], education_level="undergrad", year=4)
    res = run_opportunity_search(SearchRequest(cv=cv, demo_mode=True))
    assert all(m.field == "Tech" for m in res.matches[:4])
    score, _, missing, _ = score_cv_fit(get_opportunity_by_id("opp-001"), cv)
    assert score < 65
    assert "Figma" in missing[0]


def test_one_of_several_alternative_skills_is_enough():
    _, _, missing, _ = score_cv_fit(get_opportunity_by_id("opp-003"), CvProfile(skills=["Canva"]))
    assert missing == []


def test_ineligible_year_is_never_a_good_fit():
    cv = CvProfile(skills=["Figma", "Prototyping", "Portfolio"], fields=["Design"], education_level="undergrad", year=1)
    score, _, missing, _ = score_cv_fit(get_opportunity_by_id("opp-017"), cv)
    assert score <= 50
    assert "Year 3" in missing[0]


def test_upload_endpoint_returns_profile_without_the_text():
    resp = client.post("/api/cv", content=make_docx(DESIGN_CV))
    assert resp.status_code == 200
    assert set(resp.json()) == {"skills", "fields", "education_level", "year"}
    assert "Sample Student" not in resp.text


def test_upload_rejects_bad_files():
    assert client.post("/api/cv", content=b"").status_code == 422
    assert client.post("/api/cv", content=b"just some text").status_code == 422
    assert client.post("/api/cv", content=b"%PDF-1.4 broken").status_code == 422
    assert client.post("/api/cv", content=make_docx(DESIGN_CV, "<!DOCTYPE x>")).status_code == 422
    assert client.post("/api/cv", content=b"x" * (MAX_CV_BYTES + 1)).status_code == 413


def test_cv_gaps_are_not_sent_to_sponsors():
    sent = []

    def spy(prompt, *_):
        sent.append(prompt)
        return "{}"

    # A made-up skill: "Figma" itself appears in the public listings the Daytona script scores
    cv = CvProfile(skills=["Figma", "Qxzmarker"], fields=["Design"], year=2)
    run_opportunity_search(SearchRequest(query="design internship", cv=cv), qwen_fn=spy, daytona_fn=lambda s: sent.append(s) or "[]", nosana_fn=spy)
    assert sent and not any("Qxzmarker" in p or "your CV" in p for p in sent)
