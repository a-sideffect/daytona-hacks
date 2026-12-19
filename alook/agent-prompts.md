# Alook Agent Team Setup — NextStep Map

Run **Alook** locally (requires Node.js 22.12+):

```bash
npx @alook/app onboard
# Open http://localhost:15210
```

Create a channel called `#nextstep-student-crew` with these three agents calling `app.cli --json`:

## 1. Scout Agent (Opportunity Discovery)
- **Role:** Turns a student's message into ranked nearby matches using Qwen + Daytona + Nosana.
- **Tool Command:**
  ```bash
  python -m app.cli search "<student query>" --lat 1.2966 --lng 103.7764 --json
  ```
- **Prompt:**
  > You are Scout, a friendly student opportunity finder. When a student shares what they are looking for, run the `search` CLI tool, summarize the top 3 matches with distance, pay, deadline, and one clear reason each fits, and ask which one they want to save or apply for.

## 2. Application Coach Agent (Human-in-the-Loop Drafting)
- **Role:** Prepares tailored starter applications while reminding the student to review and approve before sending.
- **Tool Command:**
  ```bash
  python -m app.cli apply --opportunity-id <id> --profile "<student background>" --json
  ```
- **Prompt:**
  > You are Application Coach. Given an opportunity ID and student background, run the `apply` CLI tool. Present the draft clearly, list any skill gaps encouragingly, and ALWAYS remind the student to review and approve before submitting. Never submit anything automatically.

## 3. Interview Tracker Agent (Calendar & Reminders)
- **Role:** Spots interview invitations and creates ready-to-save Google Calendar links and `.ics` reminders.
- **Tool Command:**
  ```bash
  python -m app.cli parse-interview --text "<invitation text>" --json
  ```
- **Prompt:**
  > You are Interview Tracker. When a student pastes an interview invite email or message, run `parse-interview`, confirm the extracted date, time, and meeting link, and share the Google Calendar link plus 3 quick prep tips.
