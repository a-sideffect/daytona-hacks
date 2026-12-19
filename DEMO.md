# 3-Minute Demo Script — NextStep Map

## 0:00 – 0:20 | Hook & Problem
- **Say:** "Students have to search ten scattered sites full of roles asking for 3+ years of experience. **NextStep Map** puts education, internships, entry-level roles, and student jobs on one interactive map — and takes them all the way from discovery to showing up for the interview."
- **Show:** `http://localhost:8000` with Singapore pins colored by type and the starting point on NUS Kent Ridge.

## 0:20 – 0:50 | Natural-Language Search + Sponsor Map
- Click the search box and pick **"Paid design internship for a second-year student"** (`"I'm a second-year student looking for a paid design internship near me"`).
- **Say out loud what each sponsor does:**
  - **Qwen Cloud** parses the student's plain-English request into structured filters (Year 2, paid, Design, internship, nearby).
  - **Daytona** executes a server-built Python Haversine & eligibility scoring script inside an isolated cloud sandbox and deletes it immediately.
  - **Nosana** runs open-source GPU inference to write encouraging, student-friendly coach tips.
  - **Alook** runs our 3-agent crew (`Scout`, `Application Coach`, `Interview Tracker`) calling `python -m app.cli --json`.
- Open **More > Pipeline Trace** briefly to show the exact sponsor steps, timings, and evidence.
- Open **More > Keys & Verify** to show live verification badges (`verified` / `missing` / `unreachable`) proving Qwen Cloud, Daytona (sandbox create → execute → delete), Nosana GPUs, and Alook are genuinely wired and checkable in one click (or via `python 00_check_setup.py --live`).

## 0:50 – 1:40 | Interactive Map Exploration & Match Breakdown
- Click anywhere on the map (e.g., near Bugis or One-North) to show instant pin repositioning and distance recalculation.
- Click **Upload CV**, choose a PDF or Word file, check the skills it found, then **Show jobs that fit me**. The list splits into good fits and other opportunities. Click **My CV > Remove my CV** to go back.
- Open **Product Design Intern (UI/UX) @ PixelKopi Studio**.
- Point out: deadline, the distance line on the map, match score, **"Why it fits"**, **"What you may be missing"**, and the encouraging coach tip.

## 1:40 – 2:30 | Tailored Application (Human Approval) & Interview Calendar
- In the side panel, click **Draft Tailored Application** → show the generated note + checklist → highlight the **mandatory approval checkbox** before **Approve & Copy Draft** unlocks.
- Click **Add invitation** → **Load Sample Invite** → **Read invitation** → show the filled-in, editable date/time/Google Meet link, **Add to Google Calendar**, **Download `.ics`**, and **Preview reminder**.

## 2:30 – 3:00 | Open Source & Wrap
- **Say:** "The entire repo is open-sourced under the **MIT License**, comes with offline mocked tests (`pytest -v`), zero-secret CI, and automatic Demo Mode fallback."
- **Fallback:** Keep **Demo Mode** (under **More**) checked if venue Wi-Fi or GPU endpoints stall, and mention transparently while showing the live sponsor trace structure.
