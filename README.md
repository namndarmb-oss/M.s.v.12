# S.M.V-12 — Consent-based Device Backup (MVP)

A security-first repair-shop backup system. This repository contains a working
FastAPI backend, a browser-based control panel, and a desktop agent for Windows
and Linux. The desktop agent can upload **only files explicitly selected by
the device owner**, and asks for local confirmation for every backup request.

## Important scope and limitations

This is a professional MVP source package, not a finished universal installer.
Android and iOS have different permission, signing, sandbox, and distribution
requirements. Native mobile projects are documented in `mobile/`; this package
does not claim that an iOS app can read SMS, call history, notifications, or
other apps' private data. Those data sources are not available to ordinary
third-party apps through public platform APIs.

There is no stealth mode, persistence, remote shell, arbitrary command
execution, hidden file collection, SMS/call extraction, or silent upload.

## Components

- `backend/`: FastAPI API, SQLite metadata store, local backup storage.
- `control/`: browser dashboard for pairing devices and requesting backups.
- `desktop-agent/`: Windows/Linux Python + Tkinter agent. User starts it and
  selects files locally after approving a request.
- `mobile/`: platform integration notes for future native Android/iOS apps.
- `scripts/`: setup helpers.

## Requirements

- Python 3.10+
- Internet/LAN connectivity between the agent and server
- Optional: an ntfy topic on a trusted ntfy server for status notifications

## Quick start (local network)

### 1. Start the backend

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Set a long random ADMIN_API_KEY in .env
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Open `http://127.0.0.1:8000/docs` to inspect the API.

### 2. Open the control panel

Open `control/index.html` in a browser. Enter the backend URL and the
`ADMIN_API_KEY` from `.env`. Create a pairing code and give it to the device
owner to enter in the desktop agent.

### 3. Start the desktop agent

```bash
cd desktop-agent
pip install -r requirements.txt
python agent.py
```

The device owner enters the backend URL and pairing code. After pairing, the
agent remains visible. When a backup request arrives, the owner chooses the
files in a native file picker and confirms the upload.

### 4. Optional ntfy notifications

Set `NTFY_BASE_URL` and `NTFY_TOPIC` in backend `.env`. Use a private,
unguessable topic and protect it with ntfy access controls if supported by your
server. Do not put admin or device secrets in the topic name.

## Security deployment checklist

- Use HTTPS in production; do not expose the development server directly.
- Generate a unique, high-entropy `ADMIN_API_KEY`.
- Restrict access to the control panel and backend.
- Use a private ntfy topic and server-side credentials where supported.
- Backups contain customer personal data: obtain documented consent, define
  retention/deletion periods, and protect the storage disk.
- Keep the server and dependencies updated.
- Never commit `.env`, tokens, customer backups, or private keys.
- Revoke a device from the dashboard when the repair session ends.
- Delete customer backups according to the customer's instructions and your
  applicable legal obligations.

## API overview

- `POST /api/pairing-codes` — admin creates a one-time pairing code.
- `POST /api/devices/pair` — desktop agent redeems the code.
- `GET /api/devices` — admin lists paired devices.
- `POST /api/devices/{id}/revoke` — admin revokes a device.
- `POST /api/devices/{id}/backup-jobs` — admin requests a backup.
- `GET /api/agent/jobs` — agent polls for jobs.
- `POST /api/agent/jobs/{id}/complete` — agent reports completion.
- `POST /api/agent/jobs/{id}/upload` — agent uploads owner-selected files.

Only backup jobs are supported. No general-purpose command channel exists.
