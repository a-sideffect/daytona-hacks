"""FastAPI web server for NextStep Map."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from app.cv import MAX_CV_BYTES, SKILLS, CvError, build_cv_profile, extract_cv_text
from app.data_store import filter_opportunities, load_opportunities
from app.models import (
    ApplyDraftRequest,
    ApplyDraftResponse,
    CvProfile,
    InterviewEvent,
    InterviewParseRequest,
    InterviewParseResponse,
    SearchRequest,
    SearchResponse,
    SponsorKeyConfigRequest,
    SponsorVerifyRequest,
    SponsorVerifyResponse,
)
from app.pipeline import (
    build_ics_content,
    generate_application_draft,
    parse_interview_invitation,
    run_opportunity_search,
)
from app.sponsors import (
    apply_sponsor_keys,
    global_demo_mode,
    sponsor_status,
    verify_all_sponsors,
)

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

app = FastAPI(
    title="NextStep Map API",
    description="Interactive student opportunity map powered by Qwen Cloud, Daytona, Nosana, and Alook.",
    version="1.0.0",
)

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/", include_in_schema=False)
def serve_index() -> FileResponse:
    index_file = STATIC_DIR / "index.html"
    if not index_file.exists():
        raise HTTPException(status_code=404, detail="Frontend static/index.html not found.")
    # Always revalidate the page, so a new release's ?v= asset links are picked up
    return FileResponse(index_file, headers={"Cache-Control": "no-cache"})


@app.get("/api/health")
def api_health() -> dict:
    return {
        "status": "ok",
        "version": app.version,
        "opportunity_count": len(load_opportunities()),
        "demo_mode_default": global_demo_mode(),
        "sponsors": sponsor_status(),
    }


@app.get("/api/opportunities")
def api_opportunities(
    lat: float = Query(1.2966),
    lng: float = Query(103.7764),
    max_distance_km: Optional[float] = Query(None),
    types: Optional[str] = Query(None, description="Comma-separated opportunity types"),
    fields: Optional[str] = Query(None, description="Comma-separated fields"),
    paid: Optional[bool] = Query(None),
    work_modes: Optional[str] = Query(None, description="Comma-separated work modes"),
    sort_by: str = Query("distance"),
) -> dict:
    type_list = [t.strip() for t in types.split(",") if t.strip()] if types else None
    field_list = [f.strip() for f in fields.split(",") if f.strip()] if fields else None
    mode_list = [m.strip() for m in work_modes.split(",") if m.strip()] if work_modes else None
    matches = filter_opportunities(
        load_opportunities(),
        lat=lat,
        lng=lng,
        max_distance_km=max_distance_km,
        types=type_list,
        fields=field_list,
        paid=paid,
        work_modes=mode_list,
        sort_by=sort_by,
    )
    return {"matches": [m.model_dump() for m in matches], "total": len(matches)}


@app.post("/api/search", response_model=SearchResponse)
def api_search(req: SearchRequest) -> SearchResponse:
    return run_opportunity_search(req)


@app.get("/api/cv/skills")
def api_cv_skills() -> list[str]:
    return sorted(SKILLS, key=str.lower)


@app.post("/api/cv", response_model=CvProfile)
async def api_read_cv(request: Request) -> CvProfile:
    """Turn an uploaded PDF or .docx (sent as the raw request body) into a short profile. Nothing is stored."""
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > MAX_CV_BYTES:
            raise HTTPException(status_code=413, detail="This file is larger than 5 MB. Please upload a smaller one.")
    try:
        text = await run_in_threadpool(extract_cv_text, bytes(data))
    except CvError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return build_cv_profile(text)


@app.post("/api/apply-draft", response_model=ApplyDraftResponse)
def api_apply_draft(req: ApplyDraftRequest) -> ApplyDraftResponse:
    try:
        return generate_application_draft(req)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/parse-interview", response_model=InterviewParseResponse)
def api_parse_interview(req: InterviewParseRequest) -> InterviewParseResponse:
    if not req.text.strip():
        raise HTTPException(status_code=400, detail="Please paste an interview invitation message.")
    return parse_interview_invitation(req)


@app.post("/api/calendar.ics")
def api_calendar_ics(event: InterviewEvent) -> Response:
    ics = build_ics_content(event)
    return Response(
        content=ics,
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="nextstep-interview.ics"'},
    )


@app.post("/api/sponsors/config")
def api_sponsors_config(req: SponsorKeyConfigRequest) -> dict:
    updated = apply_sponsor_keys(
        {
            "QWEN_API_KEY": req.qwen_api_key,
            "QWEN_MODEL": req.qwen_model,
            "QWEN_BASE_URL": req.qwen_base_url,
            "DAYTONA_API_KEY": req.daytona_api_key,
            "NOSANA_API_KEY": req.nosana_api_key,
            "NOSANA_MODEL": req.nosana_model,
            "NOSANA_BASE_URL": req.nosana_base_url,
            "ALOOK_URL": req.alook_url,
        },
        persist_to_env=req.persist_to_env,
    )
    any_live = bool(updated["qwen"]["ready"] or updated["daytona"]["ready"] or updated["nosana"]["ready"])
    return {
        "status": "ok",
        "persisted_to_env": req.persist_to_env,
        "any_live": any_live,
        "sponsors": updated,
    }


@app.post("/api/sponsors/verify", response_model=SponsorVerifyResponse)
def api_sponsors_verify(req: Optional[SponsorVerifyRequest] = None) -> SponsorVerifyResponse:
    body = req or SponsorVerifyRequest()
    return verify_all_sponsors(sponsors=body.sponsors, alook_url=body.alook_url)

