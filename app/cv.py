"""Read a CV and score opportunities against it.

Privacy: everything here runs locally. The file and its text are never stored, logged or sent to
a sponsor API. Only the short profile (skills, fields, level, year) goes back to the browser.
"""
from __future__ import annotations

import io
import re
import zipfile
from datetime import date
from typing import Optional
from xml.etree import ElementTree

from app.models import CvProfile, Opportunity

MAX_CV_BYTES = 5 * 1024 * 1024
MAX_DOCX_XML_BYTES = 10 * 1024 * 1024
MAX_PDF_PAGES = 12
MAX_TEXT_CHARS = 60_000
NOT_ELIGIBLE_MAX_SCORE = 50  # below the 65 the page calls a good fit


class CvError(ValueError):
    """A problem with the uploaded file, worded for the student."""


# Skill name -> (pattern, field it points to). Patterns ignore case unless they start with (?-i:
SKILLS: dict[str, tuple[str, Optional[str]]] = {
    "Figma": (r"\bfig(?:ma|jam)\b", "Design"),
    "Illustrator": (r"\billustrator\b", "Design"),
    "Photoshop": (r"\bphotoshop\b", "Design"),
    "Canva": (r"\bcanva\b", "Design"),
    "Miro": (r"\bmiro\b", "Design"),
    "Wireframing": (r"\bwireframe?(?:s|ing)?\b", "Design"),
    "Prototyping": (r"\bprototyp(?:e|es|ing)\b", "Design"),
    "Portfolio": (r"\bportfolio\b", None),
    "User research": (r"\b(?:user|ux) (?:research|interviews?)\b|\busability test(?:s|ing)\b", "Design"),
    "Design systems": (r"\bdesign systems?\b|\bcomponent librar(?:y|ies)\b", "Design"),
    "Accessibility": (r"\bwcag\b|\bweb accessibility\b", "Design"),
    "Motion graphics": (r"\bmotion graphics\b|\bafter effects\b|\blottie\b", "Design"),
    "HTML": (r"\bhtml5?\b", "Tech"),
    "CSS": (r"\bcss3?\b", "Tech"),
    "JavaScript": (r"\bjavascript\b|\bnode\.?js\b", "Tech"),
    "TypeScript": (r"\btypescript\b", "Tech"),
    "React": (r"\breact(?:\.?js)?\b(?! to\b)", "Tech"),
    "Git": (r"\bgit(?:hub|lab)?\b", "Tech"),
    "Python": (r"\bpython\b", "Tech"),
    "Pandas": (r"\bpandas\b", "Tech"),
    "Java": (r"\bjava\b", "Tech"),
    "Go": (r"\bgolang\b|(?-i:\bGo\b)(?=\s*(?:,|/|\||$))", "Tech"),
    "C++": (r"\bc\+\+", "Tech"),
    "SQL": (r"\b(?:my|postgre)?sql\b", "Tech"),
    "APIs": (r"\bapis?\b", "Tech"),
    "Docker": (r"\bdocker\b", "Tech"),
    "Automated testing": (r"\b(?:automated|unit) test(?:s|ing)\b|\bpytest\b|\bjest\b", "Tech"),
    "Machine learning": (r"\bmachine learning\b|\bpytorch\b|\btensorflow\b", "Tech"),
    "Arduino": (r"\barduino\b", "Tech"),
    "Scratch": (r"(?-i:\bScratch\b)", "Tech"),
    "IT support": (r"\btroubleshoot(?:ing)?\b|\bhelp ?desk\b|\bit support\b", "Tech"),
    "Spreadsheets": (r"\bexcel\b(?! (?:in|at)\b)|\bgoogle sheets\b|\bspreadsheets?\b", "Business"),
    "Tableau / Power BI": (r"\btableau\b|\bpower ?bi\b", "Business"),
    "Finance": (r"\bfinanc(?:e|ial) (?:analysis|model(?:l?ing)?|accounting)\b|\baccounting\b", "Business"),
    "Marketing": (r"\bmarketing\b", "Business"),
    "Outreach": (r"\boutreach\b|\bpartnerships?\b", "Business"),
    "Notion": (r"\bnotion\b", None),
    "Presentations": (r"\bpowerpoint\b|\bgoogle slides\b|\bslide(?:s| decks?| summaries)\b|\bpresentations?\b", None),
    "Statistics": (r"\bstatistic(?:s|al)\b|\bregression\b|\bspss\b", "Research"),
    "R": (r"\brstudio\b|(?-i:\bR\b)(?=\s*(?:,|/|\||programming\b|$))", "Research"),
    "QGIS": (r"\bq?gis\b", "Research"),
    "Data visualization": (r"\bdata visuali[sz]ation\b", "Research"),
    "Surveys": (r"\bsurveys?\b|\bthematic (?:coding|analysis)\b", "Research"),
    "Research": (r"\bresearch\b", "Research"),
    "Video editing": (r"\bvideo edit(?:s|ing|or)?\b|\bcapcut\b|\bpremiere\b|\bdavinci\b|\bfinal cut\b|\bvertical clips\b|\bshort-form video\b", "Media"),
    "Photography": (r"\bphotograph(?:y|er)\b", "Media"),
    "Social media": (r"\bsocial media\b|\binstagram\b|\btiktok\b|\bsocial reels\b", "Media"),
    "Content writing": (r"\bcopywriting\b|\bcontent (?:writing|creation|samples)\b|\bstrong writing\b|\bjournalis[mt]\b", "Media"),
    "Sustainability": (r"\bsustainability\b|\besg\b|\bclimate\b|\bcircular economy\b|\bclean energy\b|\burban farming\b", "Sustainability"),
    "Tutoring": (r"\btutor(?:ing|ed)?\b|\bmentor(?:ing|ed)?\b|\bteaching assistant\b", None),
    "Volunteering": (r"\bvolunteer(?:ing|ed)?\b", None),
    "Leadership": (r"\bleadership\b|\bpresident\b|\b(?:team|project) lead(?:er)?\b|\bled a\b", None),
    "Communication": (r"\bcommunicat(?:ion|or)\b", None),
    "Teamwork": (r"\bteamwork\b|\bcollaborat(?:ed|ion|ive)\b", None),
}

# Worth mentioning as a strength, but not worth telling a student they lack
SOFT_SKILLS = {"Communication", "Teamwork", "Leadership", "Volunteering", "Research", "Presentations", "Sustainability"}

FIELD_WORDS = {
    "Design": r"\b(?:designer|graphic design|product design|interaction design|industrial design|architecture|hci|ux|ui)\b",
    "Tech": r"\b(?:computer science|computing|software|information systems|data science|computer engineering|developer|hackathon)\b",
    "Business": r"\b(?:business|economics|finance|accountancy|accounting|marketing|management|entrepreneurship|consulting)\b",
    "Sustainability": r"\b(?:sustainability|environmental|climate|renewable|esg)\b",
    "Media": r"\b(?:media|journalism|communications|film|podcast|content creat(?:or|ion))\b",
    "Research": r"\b(?:research assistant|laborator(?:y|ies)|psychology|sociology|statistics|thesis|publication)\b",
}

_COMPILED = {name: re.compile(pattern, re.I | re.M) for name, (pattern, _) in SKILLS.items()}


def find_skills(text: str) -> list[str]:
    return [name for name, pattern in _COMPILED.items() if pattern.search(text)]


# ── Reading the file ─────────────────────────────────────────────────────────


def _read_pdf(data: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted and not reader.decrypt(""):
        raise CvError("This PDF is password protected. Please upload a version without a password.")
    parts: list[str] = []
    for page in reader.pages[:MAX_PDF_PAGES]:
        parts.append(page.extract_text() or "")
    return "\n".join(parts)


def _read_docx(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        try:
            info = archive.getinfo("word/document.xml")
        except KeyError:
            raise CvError("This file is not a Word document. Please upload a PDF or .docx file.") from None
        if info.file_size > MAX_DOCX_XML_BYTES:
            raise CvError("This document is too large to read. Please upload a shorter CV.")
        xml = archive.read(info)
    # Word never writes a DOCTYPE, and refusing one blocks entity-expansion attacks
    if b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:
        raise CvError("This document could not be read. Please upload it as a PDF.")
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    lines = []
    for paragraph in ElementTree.fromstring(xml).iter(f"{w}p"):
        pieces = []
        for node in paragraph.iter():
            if node.tag == f"{w}t":
                pieces.append(node.text or "")
            elif node.tag in (f"{w}tab", f"{w}br"):
                pieces.append(" ")
        lines.append("".join(pieces))
    return "\n".join(lines)


def extract_cv_text(data: bytes) -> str:
    """Return the text of a PDF or .docx file, going by its content and not its name."""
    if not data:
        raise CvError("This file is empty. Please choose another one.")
    if len(data) > MAX_CV_BYTES:
        raise CvError("This file is larger than 5 MB. Please upload a smaller one.")
    try:
        if b"%PDF-" in data[:1024]:
            text = _read_pdf(data)
        elif data[:4] == b"PK\x03\x04":
            text = _read_docx(data)
        else:
            raise CvError("Please upload your CV as a PDF or Word (.docx) file.")
    except CvError:
        raise
    except Exception:
        raise CvError("This file could not be read. Try saving your CV as a new PDF.") from None
    if len(re.findall(r"[^\W\d_]{2,}", text)) < 20:
        raise CvError("We found no readable text. If your CV is a scan or an image, please export it as a text PDF.")
    return text[:MAX_TEXT_CHARS]


# ── Building the profile ─────────────────────────────────────────────────────


def _find_level(text: str) -> Optional[str]:
    if re.search(r"\bmaster(?:'s|’s|s)? (?:of|degree|in|student|programme|program)\b|\bM\.?Sc\b|\bMBA\b|\bPh\.?D\b|\bpostgraduate\b", text, re.I):
        return "grad"
    if re.search(r"\bbachelor|\bB\.?(?:Sc|Eng|Comp|Des|BA|A)\b\.?(?= |,|\()|\bundergrad|\buniversity\b", text, re.I):
        return "undergrad"
    if re.search(r"\bpolytechnic\b|\bjunior college\b|\bhigh school\b|\bsecondary school\b|\ba[- ]levels?\b", text, re.I):
        return "high_school"
    return None


def _find_year(text: str, level: Optional[str], today: date) -> Optional[int]:
    if level == "grad":
        return 4
    if level != "undergrad":
        return None
    stated = re.search(r"\byear ([1-4])\b|\b([1-4])(?:st|nd|rd|th)[- ]year\b|\b(first|second|third|fourth|final|penultimate)[- ]year\b", text, re.I)
    if stated:
        digit = stated.group(1) or stated.group(2)
        words = {"first": 1, "second": 2, "third": 3, "penultimate": 3, "fourth": 4, "final": 4}
        return int(digit) if digit else words[stated.group(3).lower()]
    # Otherwise estimate from the graduation date, assuming a four-year degree. The student can correct it.
    grad = re.search(r"(?:expected|graduat\w*|class of|anticipated)[^\n]{0,30}?\b(20\d{2})\b", text, re.I)
    if not grad:
        return None
    academic_year_end = today.year + 1 if today.month >= 8 else today.year
    return max(1, min(4, 4 - (int(grad.group(1)) - academic_year_end)))


def build_cv_profile(text: str, today: Optional[date] = None) -> CvProfile:
    skills = find_skills(text)
    points = {name: 0.0 for name in FIELD_WORDS}
    for skill in skills:
        field = SKILLS[skill][1]
        if field:
            points[field] += 0.5 if skill in SOFT_SKILLS else 1
    for field, pattern in FIELD_WORDS.items():
        points[field] += min(4, len(re.findall(pattern, text, re.I)))
    top = max(points.values())
    ranked = sorted((f for f in points if points[f] >= max(2, top * 0.5)), key=lambda f: -points[f])
    level = _find_level(text)
    return CvProfile(
        skills=skills,
        fields=ranked[:3],
        education_level=level,
        year=_find_year(text, level, today or date.today()),
    )


# ── Scoring ──────────────────────────────────────────────────────────────────


def _requirement_fit(line: str, have: set[str]) -> Optional[tuple[float, list[str], list[str]]]:
    """How far one requirement is met: (share, matched skills, missing skills). None if it names no skill."""
    wanted = find_skills(line)
    if not wanted:
        return None
    matched = [s for s in wanted if s in have]
    missing = [s for s in wanted if s not in have and s not in SOFT_SKILLS]
    if re.search(r"\bor\b|/", line):  # "Figma, Illustrator, or Canva" needs just one of them
        if matched:
            return 1.0, matched, []
        return 0.0, [], [" or ".join(missing)] if missing else []
    return len(matched) / len(wanted), matched, missing


def score_cv_fit(opp: Opportunity, cv: CvProfile) -> tuple[int, list[str], list[str], str]:
    """Return (score, why it fits, what is missing, coach tip) for one opportunity and CV."""
    have = set(cv.skills)
    score = 35.0
    why: list[str] = []
    missing: list[str] = []
    eligible = True

    if opp.field in cv.fields:
        score += 22 if cv.fields[0] == opp.field else 16
        why.append(f"Matches your {opp.field.lower()} background")
    elif cv.fields:
        score -= 5

    required = [fit for fit in (_requirement_fit(r, have) for r in opp.requirements) if fit]
    extra = [fit for fit in (_requirement_fit(r, have) for r in opp.nice_to_have) if fit]
    if required:
        score += 25 * sum(share for share, _, _ in required) / len(required)
    else:
        score += 12  # no specific skill is asked for, so neither a strength nor a gap
    if any(share for share, _, _ in extra):
        score += 6

    matched = list(dict.fromkeys(s for _, hits, _ in required + extra for s in hits))
    gaps = list(dict.fromkeys(s for _, _, lacks in required for s in lacks))
    if matched:
        why.insert(0, f"On your CV: {', '.join(matched[:4])}")
    if gaps:
        missing.append(f"Not on your CV: {', '.join(gaps[:3])}")

    if cv.education_level:
        if cv.education_level in opp.education_levels:
            score += 8
        else:
            eligible = False
            score -= 20
            names = {"high_school": "pre-university", "undergrad": "undergraduate", "grad": "postgraduate"}
            missing.insert(0, f"Open to {' and '.join(names[x] for x in opp.education_levels if x in names)} students")
    if cv.year and opp.min_year:
        if cv.year >= opp.min_year:
            score += 5
            why.append(f"You meet the Year {opp.min_year}+ requirement")
        else:
            eligible = False
            score -= 20
            missing.insert(0, f"Asks for Year {opp.min_year} or above, and you are in Year {cv.year}")

    if gaps:
        tip = f"If you have used {gaps[0]}, add it to your CV. If not, mention a class project where you learned something similar."
    elif matched:
        tip = f"Lead with a project that shows your {matched[0]} experience."
    else:
        tip = "Use your application to explain why this interests you, with one concrete example."
    if not eligible:
        score = min(score, NOT_ELIGIBLE_MAX_SCORE)
        tip = "Check with the organizer before applying, because you may not be eligible yet."
    return round(score), why, missing, tip
