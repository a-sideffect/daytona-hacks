# NextStep Map 🗺️

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
![Qwen Cloud](https://img.shields.io/badge/LLM-Qwen%20Cloud-6F42C1)
![Daytona](https://img.shields.io/badge/Sandbox-Daytona-00A8E8)
![Nosana](https://img.shields.io/badge/GPU-Nosana-10B981)
![Alook](https://img.shields.io/badge/Agents-Alook-F59E0B)

> An interactive city map that gives students and young people one place to discover nearby education, internships, entry-level jobs, and student jobs — and move from discovering an opportunity to showing up for the interview.

Built for **Daytona HackSprint Singapore: End of Year Hack**.

## Problem & Solution

- **Problem:** Students have to jump across scattered job boards, scholarship portals, and club announcements. Roles ask for years of experience, making it hard to see what is nearby, what they actually qualify for, and which deadlines are coming up.
- **Solution:** **NextStep Map** feels like exploring a city, not filling out forms. Drop a pin (or pick a neighborhood), describe what you want in plain English, see nearby opportunities with transparent match breakdowns and gaps, draft a tailored application **with mandatory human approval**, and convert interview invitations straight into Google Calendar events with reminders.

## Sponsor Tools Usage

| Sponsor | Role in NextStep Map | Where It's Used | Env Vars |
|---|---|---|---|
| **Qwen Cloud** | Parses natural-language student requests into structured search filters & drafts tailored applications (`qwen-plus` via DashScope intl) | [`app/sponsors.py`](app/sponsors.py), [`app/pipeline.py`](app/pipeline.py) | `QWEN_API_KEY`, `QWEN_MODEL`, `QWEN_BASE_URL` |
| **Daytona** | Runs a server-built Python Haversine distance & eligibility scoring script (candidate data embedded at request time) inside an isolated cloud sandbox (`v0-sdk`) with guaranteed `finally: delete()` cleanup | [`app/sponsors.py`](app/sponsors.py), [`app/pipeline.py`](app/pipeline.py) | `DAYTONA_API_KEY` |
| **Nosana** | Runs open-source GPU inference for encouraging student fit coaching tips and interview invitation parsing (with graceful fallback when unset) | [`app/sponsors.py`](app/sponsors.py), [`app/pipeline.py`](app/pipeline.py) | `NOSANA_API_KEY`, `NOSANA_MODEL`, `NOSANA_BASE_URL` |
| **Alook** | Local multi-agent crew (`Scout`, `Application Coach`, `Interview Tracker`) invoking the structured CLI tool | [`app/cli.py`](app/cli.py), [`alook/agent-prompts.md`](alook/agent-prompts.md) | Runs locally on `http://localhost:15210` |

## Architecture

```mermaid
flowchart LR
    U["Student on Leaflet Map"] --> API["FastAPI Backend (app/main.py)"]
    AL["Alook Agents (Scout / Coach / Tracker)"] --> CLI["app/cli.py --json"]
    CLI --> P["Orchestration Pipeline (app/pipeline.py)"]
    API --> P
    P --> Q["Qwen Cloud (Intent & App Drafting)"]
    Q --> D["Daytona Sandbox (Geo + Eligibility Scoring)"]
    D --> N["Nosana GPUs (Coach Tips & Invite Parsing)"]
    N --> UI["Map Pins, Fit Cards, Approved Draft & Google Calendar"]
```

## Quickstart (5 Minutes)

### Prerequisites
- Python 3.10+ (3.12 recommended) and Git
- `uv` (or standard `python -m venv`)
- Node.js 22.12+ (optional, for Alook local agent team)

### Setup

```bash
git clone <your-repo-url>
cd nextstep-map

# Option A: uv (fast)
uv venv --python 3.12
uv pip install -r requirements.txt

# Option B: standard venv
python -m venv .venv
# Windows:      .venv\Scripts\activate
# Mac / Linux:  source .venv/bin/activate
python -m pip install -r requirements.txt

# Optional: enable live sponsor APIs (works out of the box in Demo Mode without keys)
cp .env.example .env   # Windows: copy .env.example .env
```

> **Automatic Demo Mode:** Even before adding API keys, the app runs smoothly with deterministic fallbacks so you can explore every feature offline. Flip the **Demo Mode** toggle off once your `.env` keys are added.

### Verify & Run

```bash
# Fast offline check of configured sponsor keys (zero credits)
python 00_check_setup.py

# Live end-to-end verification probe across Qwen Cloud, Daytona, Nosana, and Alook
python 00_check_setup.py --live
# or via CLI:
python -m app.cli verify --json

# Run offline unit & API tests (zero API credits used)
pytest -v

# Start the interactive map app
uvicorn app.main:app --reload --port 8000
# Open http://localhost:8000
```

> **In-App Keys & Verification:** Open **More > Keys & Verify** in the top bar to paste your sponsor API keys directly into the app (saved locally to gitignored `.env`, never echoed back in plaintext) and run live probes with latency and proof output for each sponsor product.

### Use with Alook Agent Team (Optional)

```bash
npx @alook/app onboard
# Open http://localhost:15210 and configure prompts from alook/agent-prompts.md

# Example CLI tool calls used by Alook agents:
python -m app.cli search "I'm a second-year student looking for a paid design internship near me" --demo --json
python -m app.cli apply --opportunity-id opp-001 --profile "Year 2 HCI student with Figma projects" --demo --json
python -m app.cli parse-interview --text "Interview with PixelKopi Studio on 23 Dec 2026 at 2:30 PM via Google Meet" --demo --json
```

## Features at a Glance

- **City-Map Discovery:** 28 curated Singapore opportunities across **Education**, **Internships**, **Entry-level**, and **Student jobs**, each with its own icon and color. Nearby pins group together until you zoom in. Click anywhere on the map (or drag your pin) to move your starting point, and set a distance under **Filters**. The map uses [OpenFreeMap](https://openfreemap.org) and needs no API key.
- **Natural-Language Search:** Type what you want in your own words and inspect both the parsed intent and the **Pipeline Trace** (**See how this search ran**, below the results).
- **CV Matching:** Upload a PDF or Word CV and every opportunity is ranked by how well it fits your skills, studies, and year, with what matches and what is missing. You can correct what was found. The file is read on the app server without any AI service and never stored; only the skills, fields, studies, and year are kept, in your browser. A short summary of them pre-fills the application draft, which goes to Qwen Cloud only when you press **Draft Tailored Application** with Demo Mode off.
- **Transparent Match Breakdown:** Shows match score, distance, deadline urgency, why it fits, what you may be missing, and an encouraging coach tip.
- **Human-in-the-Loop Application Helper:** Generates a tailored starter application draft and checklist — requires explicit checkbox review & approval before copying.
- **Interview Invite → Google Calendar:** Paste an interview email to extract date/time/link (or type them), check and edit the details, open a prefilled Google Calendar event, download an `.ics` file with a 30-minute reminder, and trigger a browser notification preview.

## Demo Script

See [DEMO.md](DEMO.md) for the 3-minute judging walkthrough and explicit sponsor callouts.

## License

This project is licensed under the [MIT License](LICENSE).
