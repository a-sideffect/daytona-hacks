# Project Team & Mini-Sandbox Configuration

## Project Overview
- **Name**: `nextstep-map`
- **Stack / Runtime**: Python 3.12 + `uv` + FastAPI + Uvicorn + Leaflet.js (zero-build SPA)
- **Notes**: Interactive opportunity map for students with all 4 Daytona HackSprint SG sponsors (Qwen Cloud, Daytona, Nosana, Alook) and automatic Demo Mode fallback.

## Per-Project Skills
- **Cherry-picked skills**: `hacksprint-sg-sponsors`, `ai-usecase-engineering`, `hackathon-shipping`, `demo-ui-polish`, `github-open-source-ready`

## Execution Target / Sandbox Mode
- **Target**: `local`

## Git Workflow Policy (Main Head)
- **Auto-init new repos + `.gitignore`**: `true`
- **Commit policy**: `after-audit`
- **Branch strategy**: `current`
- **Auto-push to remote**: `false`

## Verification Commands (`unit-tester`)
- **Unit tests**: `.venv\Scripts\python.exe -m pytest -v`
- **Setup check**: `.venv\Scripts\python.exe 00_check_setup.py`
- **CLI smoke**: `.venv\Scripts\python.exe -m app.cli search "I'm a second-year student looking for a paid design internship near me" --demo --json`
