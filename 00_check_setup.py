"""Check which HackSprint SG sponsor keys are configured for NextStep Map.

Usage:
    python 00_check_setup.py          # fast offline .env check (zero credits)
    python 00_check_setup.py --live   # live verification probes for all 4 sponsors
"""
import os
import sys

from dotenv import load_dotenv

load_dotenv()


def _is_set(name: str) -> bool:
    val = os.getenv(name, "").strip()
    return bool(val) and not val.startswith("paste-")


if "--live" in sys.argv:
    from app.sponsors import verify_all_sponsors

    print(f"NextStep Map LIVE sponsor verification (Python {sys.version.split()[0]})\n")
    res = verify_all_sponsors()
    for item in res.results:
        print(f"  [{item.status.upper():<11}] {item.name:<11} {item.latency_ms:>4}ms  {item.message}")
        if item.proof:
            print(f"                proof: {item.proof}")
        if item.fix_hint:
            print(f"                hint:  {item.fix_hint}")
    print(f"\nVerified {res.verified_count}/{res.total} sponsor products.")
    sys.exit(0)

checks = {
    "Qwen Cloud": ["QWEN_API_KEY"],
    "Daytona": ["DAYTONA_API_KEY"],
    "Nosana": ["NOSANA_API_KEY", "NOSANA_MODEL"],
}

print(f"NextStep Map setup check (Python {sys.version.split()[0]})")
if not os.path.exists(".env"):
    print("  [info] No .env file found yet. App will run in automatic Demo Mode.")
    print("         Copy .env.example to .env (or use 'Keys & Verify' in the web UI).")

for sponsor, names in checks.items():
    missing = [n for n in names if not _is_set(n)]
    status = "ready (live)" if not missing else "fallback/demo (missing " + ", ".join(missing) + ")"
    print(f"  {sponsor:<12} {status}")

print("  Alook        local agent team via `npx @alook/app onboard` -> http://localhost:15210")
print("               CLI tool entry point: python -m app.cli --help")
print("\nRun live probes: python 00_check_setup.py --live")
print("Start server:    uvicorn app.main:app --reload --port 8000")
