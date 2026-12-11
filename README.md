# TMR Esports – Player Registration System

Web-based player registration and VDO.Ninja camera onboarding system for **TMR Esports** (tournament-independent, unlimited player registrations).

## Features

- **Player Registration & Camera (`/`, `/player-{uid}`)**: Mobile-friendly TMR Esports registration and returning-player UID sign-in form (`Free Fire UID`, `In-Game Name`, `Team Name`, optional `Real Name` and `Contact`), redirecting to `/player-{uid}` with an embedded fullscreen **VDO.Ninja** camera stage and bottom overlay controls (`Camera`, `Mic`, `Speaker`, `Reconnect`, `Keep Awake`, `Fullscreen`, and `Leave`).
- **VDO.Ninja Integration**: Uses the player's Free Fire UID directly as the `stream_id`, generates Push (`&width=320&height=180&framerate=24&webcam&fullscreen&autostart&outboundvideobitrate=300&mute`) and View (`&cleanoutput&transparent&showlabels&cover&videobitrate=600&noaudio`) links without `&label=`.
- **Firebase Realtime Database**:
  - Stores player records under `players/{uid}` using atomic per-UID transactions to prevent duplicate registrations.
  - Stores `uid: view_url` pairs under `cams/{uid}`.
  - Keeps database rules locked (`firebase.database.rules.json`).
- **Admin Dashboard (`/admin`)**: Secured with **Firebase Authentication**, live **Active Links** counter (2-second auto-refresh via player heartbeat), search by UID/IGN/Team, Copy Push/View links, Edit/Delete player records, and CSV export.
- **Deployment Ready**: Configured for both **Vercel** (`vercel.json` + `api/index.py`) and **Coolify** (`Dockerfile`).

---

## Local Setup

1. Create a virtual environment and install dependencies:
   ```bash
   python -m venv .venv
   pip install -r requirements.txt
   ```
2. Copy `.env.example` to `.env` and fill in your Firebase project details:
   - `FIREBASE_DATABASE_URL`
   - `FIREBASE_SERVICE_ACCOUNT_JSON` (or `FIREBASE_SERVICE_ACCOUNT_PATH`)
   - `FIREBASE_WEB_API_KEY`, `FIREBASE_WEB_AUTH_DOMAIN`, `FIREBASE_WEB_PROJECT_ID`, `FIREBASE_WEB_APP_ID`
   - `ADMIN_EMAILS` / `ADMIN_UIDS`
   *(For quick local UI testing without Firebase, set `USE_IN_MEMORY_DB=true`.)*
3. Run the server:
   ```bash
   uvicorn app.main:app --reload
   ```
4. Open:
   - Registration page: `http://127.0.0.1:8000/`
   - Admin dashboard: `http://127.0.0.1:8000/admin`

## Firebase Setup

1. Enable **Realtime Database** in Firebase Console and deploy `firebase.database.rules.json` (`.read: false`, `.write: false`) so only your FastAPI backend can write to the database.
2. Enable **Authentication → Email/Password** and create your administrator user(s).
3. Add those administrator email(s) or UID(s) to `ADMIN_EMAILS` / `ADMIN_UIDS` in your environment variables.

## Deployment

### Vercel
- Import the repository in Vercel (`vercel.json` and `api/index.py` are pre-configured).
- Add all environment variables from `.env.example` in Vercel Project Settings (paste the service account JSON in `FIREBASE_SERVICE_ACCOUNT_JSON`).

### Coolify
- Create a new Dockerfile-based application pointing to this repository (`Dockerfile` exposes port `8000`).
- Configure environment variables from `.env.example` in Coolify.

## Customizing Branding

- Replace `static/assets/tmr-logo.svg` with your official TMR Esports logo (or update the `<img>` path in `static/index.html` and `static/admin.html`).
- Adjust brand colors in `static/css/styles.css` under `:root`.
