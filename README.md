# DreamJob Studio (MVP - Phase 1)

Monorepo with **web/** (Next.js) and **api/** (FastAPI).

## Quick Start (Mac)

### 1) Backend (FastAPI)
```bash
cd api
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload --host 127.0.0.1 --port 8000
```
You should see logs like `Uvicorn running on http://127.0.0.1:8000`.

Open http://127.0.0.1:8000/health → should return `{"status":"ok"}`.

> If you get a port-in-use error, change the port: `uvicorn main:app --reload --host 127.0.0.1 --port 8010` and then update `web/.env.local` to match.

### 2) Frontend (Next.js)
Open a new Terminal tab:
```bash
cd web
# If npm not found, install Node from https://nodejs.org (LTS).
npm install
npm run dev
```
Visit http://localhost:3000 — the Home page shows API health and links.

If the API port is not 8000, edit **web/.env.local**:
```
NEXT_PUBLIC_API_URL=http://127.0.0.1:8010
```

### Common Fixes
- **zsh: command not found: python3** → Install Xcode CLT: `xcode-select --install` then install Python or use `python`.
- **Module not found** when running Next.js → run `npm install` inside `web/`.
- **CORS or API not reachable** → Ensure the backend is running; check `.env.local` URL; reload the frontend page.

## Smoke Tests

1. **API Health**
   - Go to http://127.0.0.1:8000/health → see `{"status":"ok"}`.

2. **Job Tracker**
   - Open http://localhost:3000/job-tracker
   - Fill the form (Company/Title/etc.) → **Add Job**
   - Expected: new row appears in table with your job.
   - Click **Edit**, change Status to *Applied*, **Update Job** → row updates.
   - Click **Delete** → row disappears.

3. **Resume Matcher**
   - Open http://localhost:3000/resume-match
   - Choose role, paste a JD that includes some keywords (e.g., "Windows 11, Intune, ServiceNow").
   - Click **Match Keywords**.
   - Expected: Lists show **Found** and **Missing** keywords. Bullet suggestions appear.

## Structure
```
DreamJobStudio/
  api/
    data/
      jobs.json
      progress.json
      roles_keywords.json
    main.py
    requirements.txt
  web/
    pages/
      _app.tsx
      index.tsx
      job-tracker.tsx
      resume-match.tsx
    .env.local
    next.config.js
    next-env.d.ts
    package.json
    tsconfig.json
    styles.css
  README.md
```

## Next (Phase 2)
- /quests and /dashboard pages
- Local JSON for progress/streaks
- Simple XP stub
