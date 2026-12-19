"""HackSprint SG sponsor client wrappers, key management, and live verification.

- Qwen Cloud: OpenAI-compatible API via DashScope international endpoint.
- Daytona: v0 SDK sandbox execution with mandatory try/finally delete().
- Nosana: OpenAI-compatible decentralized GPU inference (graceful skip when unset).
- Alook: Local multi-agent web/channel app health check.
"""
from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any, Callable, Optional

from dotenv import load_dotenv

from app.models import SponsorVerificationItem, SponsorVerifyResponse

load_dotenv()

DEFAULT_QWEN_BASE_URL = "https://dashscope-intl.aliyuncs.com/compatible-mode/v1"
DEFAULT_QWEN_MODEL = "qwen-plus"
DEFAULT_NOSANA_BASE_URL = "https://inference.nosana.com/v1"
DEFAULT_ALOOK_URL = "http://localhost:15210"
DEFAULT_ENV_PATH = Path(__file__).resolve().parent.parent / ".env"


def is_configured(name: str) -> bool:
    """Return True if an env var is set to a non-placeholder value."""
    value = os.getenv(name, "").strip()
    return bool(value) and not value.startswith("paste-")


def mask_key(name: str) -> Optional[str]:
    """Return a masked preview (****1234) without ever exposing plaintext secrets."""
    if not is_configured(name):
        return None
    val = os.getenv(name, "").strip()
    if len(val) <= 4:
        return "****"
    return f"****{val[-4:]}"


def get_qwen_model() -> str:
    return os.getenv("QWEN_MODEL", DEFAULT_QWEN_MODEL).strip() or DEFAULT_QWEN_MODEL


def get_qwen_base_url() -> str:
    return os.getenv("QWEN_BASE_URL", DEFAULT_QWEN_BASE_URL).strip() or DEFAULT_QWEN_BASE_URL


def get_nosana_model() -> str:
    return os.getenv("NOSANA_MODEL", "").strip()


def get_nosana_base_url() -> str:
    return os.getenv("NOSANA_BASE_URL", DEFAULT_NOSANA_BASE_URL).strip() or DEFAULT_NOSANA_BASE_URL


def get_alook_url() -> str:
    return os.getenv("ALOOK_URL", DEFAULT_ALOOK_URL).strip() or DEFAULT_ALOOK_URL


def global_demo_mode() -> bool:
    return os.getenv("DEMO_MODE", "false").strip().lower() in {"1", "true", "yes", "on"}


def sponsor_status() -> dict[str, dict[str, Any]]:
    qwen_ready = is_configured("QWEN_API_KEY")
    daytona_ready = is_configured("DAYTONA_API_KEY")
    nosana_ready = is_configured("NOSANA_API_KEY") and is_configured("NOSANA_MODEL")
    return {
        "qwen": {
            "name": "Qwen Cloud",
            "ready": qwen_ready,
            "model": get_qwen_model(),
            "base_url": get_qwen_base_url(),
            "masked_key": mask_key("QWEN_API_KEY"),
            "role": "Intent understanding & application drafting",
        },
        "daytona": {
            "name": "Daytona",
            "ready": daytona_ready,
            "masked_key": mask_key("DAYTONA_API_KEY"),
            "role": "Sandboxed geo-distance & eligibility scoring",
        },
        "nosana": {
            "name": "Nosana",
            "ready": nosana_ready,
            "model": get_nosana_model() or None,
            "base_url": get_nosana_base_url(),
            "masked_key": mask_key("NOSANA_API_KEY"),
            "role": "Open-model fit coaching & interview parsing",
        },
        "alook": {
            "name": "Alook",
            "ready": True,
            "endpoint": get_alook_url(),
            "role": "Local multi-agent team calling app.cli --json",
        },
    }


def apply_sponsor_keys(
    updates: dict[str, Optional[str]],
    persist_to_env: bool = True,
    env_path: Optional[Path] = None,
) -> dict[str, dict[str, Any]]:
    """Apply sponsor config updates to process env and optionally persist to .env.

    Ignores None, blank strings, and `paste-...` placeholders so updating one key
    never clears another. Returns masked sponsor_status() with zero plaintext secrets.
    """
    allowed = {
        "QWEN_API_KEY",
        "QWEN_MODEL",
        "QWEN_BASE_URL",
        "DAYTONA_API_KEY",
        "NOSANA_API_KEY",
        "NOSANA_MODEL",
        "NOSANA_BASE_URL",
        "ALOOK_URL",
    }
    clean_updates: dict[str, str] = {}
    for k, v in updates.items():
        if k not in allowed or v is None:
            continue
        stripped = v.strip()
        if not stripped or stripped.startswith("paste-"):
            continue
        clean_updates[k] = stripped
        os.environ[k] = stripped

    if persist_to_env and clean_updates:
        target = env_path or DEFAULT_ENV_PATH
        existing_lines: list[str] = []
        if target.exists():
            existing_lines = target.read_text(encoding="utf-8").splitlines()

        updated_keys: set[str] = set()
        new_lines: list[str] = []
        for line in existing_lines:
            stripped_line = line.strip()
            if stripped_line and not stripped_line.startswith("#") and "=" in line:
                key_part = line.split("=", 1)[0].strip()
                if key_part in clean_updates:
                    new_lines.append(f"{key_part}={clean_updates[key_part]}")
                    updated_keys.add(key_part)
                    continue
            new_lines.append(line)

        for key_name, key_val in clean_updates.items():
            if key_name not in updated_keys:
                new_lines.append(f"{key_name}={key_val}")

        target.write_text("\n".join(new_lines) + "\n", encoding="utf-8")

    return sponsor_status()


def _require_env(name: str) -> str:
    if not is_configured(name):
        raise RuntimeError(f"Missing environment variable: {name}")
    return os.getenv(name, "").strip()


def qwen_client() -> Any:
    from openai import OpenAI

    return OpenAI(
        api_key=_require_env("QWEN_API_KEY"),
        base_url=get_qwen_base_url(),
        timeout=25.0,
    )


def nosana_client() -> Any:
    from openai import OpenAI

    return OpenAI(
        api_key=_require_env("NOSANA_API_KEY"),
        base_url=get_nosana_base_url(),
        timeout=25.0,
    )


def daytona_client() -> Any:
    from daytona import Daytona, DaytonaConfig

    return Daytona(DaytonaConfig(api_key=_require_env("DAYTONA_API_KEY")))


def ask_qwen(
    prompt: str,
    system: str = "You are a concise, encouraging student career assistant.",
    client_factory: Optional[Callable[[], Any]] = None,
) -> str:
    client = (client_factory or qwen_client)()
    reply = client.chat.completions.create(
        model=get_qwen_model(),
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
    )
    return (reply.choices[0].message.content or "").strip()


def ask_nosana(
    prompt: str,
    system: str = "You are a concise, encouraging student career coach.",
    client_factory: Optional[Callable[[], Any]] = None,
) -> Optional[str]:
    """Query an open-source model on Nosana GPUs; returns None if unconfigured."""
    model = get_nosana_model()
    if client_factory is None and (not is_configured("NOSANA_API_KEY") or not model):
        return None
    if not model:
        return None
    client = (client_factory or nosana_client)()
    reply = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
    )
    return (reply.choices[0].message.content or "").strip()


def run_daytona_code(
    code: str,
    client_factory: Optional[Callable[[], Any]] = None,
) -> str:
    """Execute Python code inside an isolated Daytona v0 sandbox with guaranteed cleanup."""
    daytona = (client_factory or daytona_client)()
    sandbox = daytona.v0.create()
    try:
        response = sandbox.process.code_run(code)
        return (getattr(response, "result", "") or "").strip()
    finally:
        # Always tear down the sandbox so failed runs never leak credits.
        daytona.v0.delete(sandbox)


# ── Live Sponsor Product Verification ─────────────────────────────────────────

def verify_qwen(
    client_factory: Optional[Callable[[], Any]] = None,
) -> SponsorVerificationItem:
    if client_factory is None and not is_configured("QWEN_API_KEY"):
        return SponsorVerificationItem(
            sponsor="qwen",
            name="Qwen Cloud",
            status="missing",
            message="QWEN_API_KEY is not set yet.",
            fix_hint="Get your key from home.qwencloud.com -> API Keys and paste it above or into .env.",
        )
    t0 = time.perf_counter()
    try:
        reply = ask_qwen(
            "Reply with exactly: QWEN_OK",
            system="Reply briefly with exact text only.",
            client_factory=client_factory,
        )
        return SponsorVerificationItem(
            sponsor="qwen",
            name="Qwen Cloud",
            status="verified",
            latency_ms=int((time.perf_counter() - t0) * 1000),
            message=f"Connected to {get_qwen_model()} via DashScope compatible API.",
            proof=reply[:120],
        )
    except Exception as exc:
        return SponsorVerificationItem(
            sponsor="qwen",
            name="Qwen Cloud",
            status="error",
            latency_ms=int((time.perf_counter() - t0) * 1000),
            message=f"Verification failed: {exc.__class__.__name__}: {str(exc)[:140]}",
            fix_hint="Check QWEN_API_KEY, redeemed credits, QWEN_MODEL, and QWEN_BASE_URL (Singapore intl endpoint).",
        )


def verify_daytona(
    client_factory: Optional[Callable[[], Any]] = None,
) -> SponsorVerificationItem:
    if client_factory is None and not is_configured("DAYTONA_API_KEY"):
        return SponsorVerificationItem(
            sponsor="daytona",
            name="Daytona",
            status="missing",
            message="DAYTONA_API_KEY is not set yet.",
            fix_hint="Get your key from app.daytona.io -> API Keys -> Create API Key.",
        )
    t0 = time.perf_counter()
    try:
        probe = 'import platform; print("DAYTONA_OK", platform.system(), platform.release())'
        output = run_daytona_code(probe, client_factory=client_factory)
        return SponsorVerificationItem(
            sponsor="daytona",
            name="Daytona",
            status="verified",
            latency_ms=int((time.perf_counter() - t0) * 1000),
            message="Created sandbox, executed Python probe, and deleted sandbox cleanly.",
            proof=f"{output[:120]} (sandbox created & deleted)",
        )
    except Exception as exc:
        return SponsorVerificationItem(
            sponsor="daytona",
            name="Daytona",
            status="error",
            latency_ms=int((time.perf_counter() - t0) * 1000),
            message=f"Verification failed: {exc.__class__.__name__}: {str(exc)[:140]}",
            fix_hint="Verify DAYTONA_API_KEY at app.daytona.io and ensure your account has active credits.",
        )


def verify_nosana(
    client_factory: Optional[Callable[[], Any]] = None,
) -> SponsorVerificationItem:
    missing: list[str] = []
    if client_factory is None and not is_configured("NOSANA_API_KEY"):
        missing.append("NOSANA_API_KEY")
    if not get_nosana_model():
        missing.append("NOSANA_MODEL")
    if missing:
        return SponsorVerificationItem(
            sponsor="nosana",
            name="Nosana",
            status="missing",
            message=f"Missing {', '.join(missing)}.",
            fix_hint="Get key (nos_...) & exact model name from deploy.nosana.com dashboard.",
        )
    t0 = time.perf_counter()
    try:
        reply = ask_nosana(
            "Reply with exactly: NOSANA_OK",
            system="Reply briefly with exact text only.",
            client_factory=client_factory,
        )
        return SponsorVerificationItem(
            sponsor="nosana",
            name="Nosana",
            status="verified",
            latency_ms=int((time.perf_counter() - t0) * 1000),
            message=f"Connected to {get_nosana_model()} on Nosana GPUs.",
            proof=(reply or "")[:120],
        )
    except Exception as exc:
        return SponsorVerificationItem(
            sponsor="nosana",
            name="Nosana",
            status="error",
            latency_ms=int((time.perf_counter() - t0) * 1000),
            message=f"Verification failed: {exc.__class__.__name__}: {str(exc)[:140]}",
            fix_hint="Confirm NOSANA_API_KEY and that NOSANA_MODEL matches your active Nosana deployment name.",
        )


def verify_alook(
    url: Optional[str] = None,
    http_get: Optional[Callable[..., Any]] = None,
) -> SponsorVerificationItem:
    target_url = (url or get_alook_url()).strip() or DEFAULT_ALOOK_URL
    t0 = time.perf_counter()
    try:
        if http_get is None:
            import httpx

            resp = httpx.get(target_url, timeout=2.5)
        else:
            resp = http_get(target_url, timeout=2.5)
        status_code = getattr(resp, "status_code", 200)
        if status_code < 500:
            return SponsorVerificationItem(
                sponsor="alook",
                name="Alook",
                status="verified",
                latency_ms=int((time.perf_counter() - t0) * 1000),
                message=f"Local Alook server is reachable at {target_url}.",
                proof=f"HTTP {status_code} at {target_url} · CLI app.cli ready",
            )
        return SponsorVerificationItem(
            sponsor="alook",
            name="Alook",
            status="error",
            latency_ms=int((time.perf_counter() - t0) * 1000),
            message=f"Alook returned HTTP {status_code} at {target_url}.",
            fix_hint="Restart Alook with `npx @alook/app onboard` (Node.js 22.12+).",
        )
    except Exception:
        return SponsorVerificationItem(
            sponsor="alook",
            name="Alook",
            status="unreachable",
            latency_ms=int((time.perf_counter() - t0) * 1000),
            message=f"Alook is not currently running at {target_url}.",
            fix_hint="Run `npx @alook/app onboard` (Node 22.12+) to start Alook on http://localhost:15210.",
        )


def verify_all_sponsors(
    sponsors: Optional[list[str]] = None,
    alook_url: Optional[str] = None,
    qwen_factory: Optional[Callable[[], Any]] = None,
    daytona_factory: Optional[Callable[[], Any]] = None,
    nosana_factory: Optional[Callable[[], Any]] = None,
    http_get: Optional[Callable[..., Any]] = None,
) -> SponsorVerifyResponse:
    """Run live verification checks for requested HackSprint SG sponsors."""
    requested = [s.strip().lower() for s in (sponsors or ["qwen", "daytona", "nosana", "alook"]) if s.strip()]
    results: list[SponsorVerificationItem] = []

    for name in requested:
        if name == "qwen":
            results.append(verify_qwen(client_factory=qwen_factory))
        elif name == "daytona":
            results.append(verify_daytona(client_factory=daytona_factory))
        elif name == "nosana":
            results.append(verify_nosana(client_factory=nosana_factory))
        elif name == "alook":
            results.append(verify_alook(url=alook_url, http_get=http_get))

    verified_count = sum(1 for r in results if r.status == "verified")
    return SponsorVerifyResponse(
        verified_count=verified_count,
        total=len(results),
        results=results,
        sponsors=sponsor_status(),
    )
