"""CLI entry point for Alook agents and terminal workflows.

Examples:
    python -m app.cli search "I'm a second-year student looking for a paid design internship near me" --demo --json
    python -m app.cli apply --opportunity-id opp-001 --profile "Year 2 HCI student with Figma projects" --demo --json
    python -m app.cli parse-interview --text "Interview with PixelKopi on 23 Dec 2026 at 2:30 PM via Google Meet" --demo --json
"""
from __future__ import annotations

import argparse
import json
import sys

from app.models import ApplyDraftRequest, InterviewParseRequest, SearchRequest
from app.pipeline import (
    generate_application_draft,
    parse_interview_invitation,
    run_opportunity_search,
)
from app.sponsors import verify_all_sponsors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="nextstep-map", description="NextStep Map CLI for Alook agents")
    sub = parser.add_subparsers(dest="command", required=True)

    p_search = sub.add_parser("search", help="Find and rank opportunities near a location")
    p_search.add_argument("query", help="Natural-language student query")
    p_search.add_argument("--lat", type=float, default=1.2966)
    p_search.add_argument("--lng", type=float, default=103.7764)
    p_search.add_argument("--max-distance-km", type=float, default=None)
    p_search.add_argument("--demo", action="store_true", help="Force deterministic Demo Mode")
    p_search.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON")

    p_apply = sub.add_parser("apply", help="Draft a tailored application (always requires human approval)")
    p_apply.add_argument("--opportunity-id", required=True)
    p_apply.add_argument("--name", default="")
    p_apply.add_argument("--profile", default="")
    p_apply.add_argument("--demo", action="store_true")
    p_apply.add_argument("--json", action="store_true", dest="as_json")

    p_iv = sub.add_parser("parse-interview", help="Extract interview details & Google Calendar link")
    p_iv.add_argument("--text", required=True)
    p_iv.add_argument("--demo", action="store_true")
    p_iv.add_argument("--json", action="store_true", dest="as_json")

    p_verify = sub.add_parser("verify", help="Verify live connectivity to all HackSprint SG sponsor products")
    p_verify.add_argument("--sponsors", default="qwen,daytona,nosana,alook", help="Comma-separated list")
    p_verify.add_argument("--alook-url", default=None)
    p_verify.add_argument("--json", action="store_true", dest="as_json")

    args = parser.parse_args(argv)

    if args.command == "search":
        res = run_opportunity_search(
            SearchRequest(
                query=args.query,
                lat=args.lat,
                lng=args.lng,
                max_distance_km=args.max_distance_km,
                demo_mode=args.demo,
            )
        )
        if args.as_json:
            print(json.dumps(res.model_dump(), indent=2))
        else:
            print(f"\nIntent: {res.intent.summary} ({res.total} matches)\n")
            for m in res.matches[:5]:
                print(f"  [{m.match_score}%] {m.title} — {m.organization} ({m.distance_km} km, {m.compensation})")
        return 0

    if args.command == "apply":
        res = generate_application_draft(
            ApplyDraftRequest(
                opportunity_id=args.opportunity_id,
                student_name=args.name,
                student_profile=args.profile,
                demo_mode=args.demo,
            )
        )
        if args.as_json:
            print(json.dumps(res.model_dump(), indent=2))
        else:
            print(f"\nSubject: {res.subject_line}\n\n{res.draft_message}\n")
            print("Requires human approval before sending.")
        return 0

    if args.command == "parse-interview":
        res = parse_interview_invitation(InterviewParseRequest(text=args.text, demo_mode=args.demo))
        if args.as_json:
            print(json.dumps(res.model_dump(), indent=2))
        else:
            print(f"\n{res.event.title}\n{res.event.date} {res.event.start_time}-{res.event.end_time} ({res.event.timezone})")
            print(f"Google Calendar: {res.google_calendar_url}\n")
        return 0

    if args.command == "verify":
        selected = [s.strip() for s in args.sponsors.split(",") if s.strip()]
        res = verify_all_sponsors(sponsors=selected, alook_url=args.alook_url)
        if args.as_json:
            print(json.dumps(res.model_dump(), indent=2))
        else:
            print(f"\nSponsor Verification ({res.verified_count}/{res.total} verified):\n")
            for item in res.results:
                print(f"  [{item.status.upper():<11}] {item.name:<11} {item.latency_ms:>4}ms  {item.message}")
                if item.proof:
                    print(f"                proof: {item.proof}")
                if item.fix_hint:
                    print(f"                hint:  {item.fix_hint}")
        return 0

    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
