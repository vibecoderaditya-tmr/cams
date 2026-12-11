# TMR Esports – Team & Player Camera Management System

Web-based team management, player camera registration, and private 2×2 team camera dashboard for **TMR Esports**.

## Features

- **Admin-Managed Teams (`/admin`)**:
  - Secured with **Firebase Authentication** (`ADMIN_EMAILS` / `ADMIN_UIDS` allowlist).
  - Create teams (auto-generates unique case-insensitive **Team Codes**, max **4 players** per team).
  - Edit team names, copy Team Codes, inspect team rosters (`LIVE` / `OFFLINE` status, Push/View links), assign unassigned players, move players between teams, or delete teams (preserving player registrations and camera records as `Unassigned`).
  - Live **Active Links** counter (2-second polling), search, player CRUD, legacy player migration (`POST /api/admin/migrate-players`), and CSV export.
- **Team-Code Player Registration & UID Sign-In (`/`)**:
  - Players register with **Free Fire UID**, **In-Game Name**, admin-issued **Team Code**, and optional **Real Name** / **Contact**.
  - Enforces unique UIDs and atomic 4-player team capacity limits using Firebase RTDB transactions.
  - Returning players sign in using **UID + Team Code** (which also lets them join or switch to another team with open slots).
  - Issues an `HttpOnly` signed session cookie (`tmr_player_session`).
- **Private 2×2 Team Camera Dashboard (`/player-{uid}`)**:
  - Displays a 2×2 camera grid for the authenticated player's own team only (with `EMPTY SLOT` placeholders for unoccupied slots).
  - Loads the player's own Push feed (with `YOU` badge + bottom controls for `Camera`, `Mic`, `Speaker`, `Reconnect`, `Keep Awake`, `Fullscreen`, `Leave`) and teammates' authorized View feeds via short-lived signed `/api/player/feed/{token}` redirects—never exposing teammates' Push URLs or raw View URLs in API JSON.
  - Live/Offline status updates dynamically using the 10s heartbeat / 30s timeout system.
- **VDO.Ninja Integration**:
  - Uses Free Fire UID as `stream_id` (without `&label=`):
    - Push: `https://vdo.ninja/?push=<UID>&width=320&height=180&framerate=24&webcam&fullscreen&autostart&outboundvideobitrate=300&mute`
    - View: `https://vdo.ninja/?view=<UID>&cleanoutput&transparent&showlabels&cover&videobitrate=600&noaudio`
- **Firebase Realtime Database**:
  - `teams/{code}`: `{ team_name, created_at, created_by, members: { uid: true } }`
  - `players/{uid}`: `{ game_name, team, team_code, real_name, contact, stream_id, push_url, view_url, status, registered_at, updated_at, link_active, last_seen }`
  - `cams/{uid}`: `view_url`
  - Client read/write access remains completely locked (`firebase.database.rules.json`).
- **Deployment Ready**: Configured for **Vercel** (`vercel.json` + `api/index.py`) and **Coolify** (`Dockerfile`).

---

## Local Setup

1. Create a virtual environment and install dependencies:
   ```bash
   python -m venv .venv
   pip install -r requirements.txt
   ```
2. Copy `.env.example` to `.env` and fill in your Firebase project details (plus `PLAYER_SESSION_SECRET` for production).
   *(For quick local UI testing without Firebase, set `USE_IN_MEMORY_DB=true`.)*
3. Run the server:
   ```bash
   uvicorn app.main:app --reload
   ```
4. Open:
   - Registration / Sign-In page: `http://127.0.0.1:8000/`
   - Admin dashboard: `http://127.0.0.1:8000/admin`
   - Player team camera dashboard: `http://127.0.0.1:8000/player-<UID>`

## Firebase Setup

1. Enable **Realtime Database** in Firebase Console and deploy `firebase.database.rules.json` (`.read: false`, `.write: false`) so only your FastAPI backend can write to the database.
2. Enable **Authentication → Email/Password** and create your administrator user(s).
3. Add those administrator email(s) or UID(s) to `ADMIN_EMAILS` / `ADMIN_UIDS` in your environment variables.

## Legacy Data Migration

If you have existing players registered before teams were introduced:
- They appear in `/admin` with an **`Unassigned`** badge and can be assigned to any team via **Assign Team** (or inside a team's **View Members** modal).
- Admins can also call `POST /api/admin/migrate-players` to backfill missing `push_url` or `team_code: null` fields without modifying existing UIDs or camera URLs.

## Deployment

### Vercel
- Import the repository in Vercel (`vercel.json` and `api/index.py` are pre-configured).
- Add all environment variables from `.env.example` in Vercel Project Settings (including `FIREBASE_SERVICE_ACCOUNT_JSON` and `PLAYER_SESSION_SECRET`).

### Coolify
- Create a Dockerfile-based application pointing to this repository (`Dockerfile` exposes port `8000`).
- Configure environment variables from `.env.example` in Coolify (including `FIREBASE_SERVICE_ACCOUNT_JSON` and `PLAYER_SESSION_SECRET`).
- Add your live domain under **Firebase Console → Authentication → Settings → Authorized domains**.
