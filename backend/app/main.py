import os, secrets, sqlite3, hashlib, shutil
from pathlib import Path
from datetime import datetime, timezone, timedelta
from typing import Optional
import urllib.request
from fastapi import FastAPI, Header, HTTPException, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from dotenv import load_dotenv

load_dotenv()
ADMIN_KEY = os.getenv("ADMIN_API_KEY", "")
DB = Path(os.getenv("DATABASE_PATH", "./smv12.db"))
STORAGE = Path(os.getenv("STORAGE_PATH", "./storage"))
STORAGE.mkdir(parents=True, exist_ok=True)

if len(ADMIN_KEY) < 32 or ADMIN_KEY == "CHANGE_ME_TO_A_LONG_RANDOM_SECRET":
    print("WARNING: Set a unique ADMIN_API_KEY (32+ chars) in backend/.env before use.")

app = FastAPI(title="S.M.V-12 Backup API", version="1.0.0",
              description="Consent-based selected-file backup. No remote shell or stealth features.")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"],
                   allow_headers=["*"])

def now():
    return datetime.now(timezone.utc).isoformat()

def db():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    return con

def init_db():
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS devices(
          id TEXT PRIMARY KEY, name TEXT NOT NULL, os TEXT NOT NULL,
          token_hash TEXT NOT NULL, created_at TEXT NOT NULL,
          last_seen TEXT, revoked INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS pairing(
          code_hash TEXT PRIMARY KEY, expires_at TEXT NOT NULL, used INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS jobs(
          id TEXT PRIMARY KEY, device_id TEXT NOT NULL, status TEXT NOT NULL,
          created_at TEXT NOT NULL, completed_at TEXT, uploaded_count INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS uploads(
          id INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT NOT NULL,
          filename TEXT NOT NULL, stored_path TEXT NOT NULL, size INTEGER NOT NULL,
          created_at TEXT NOT NULL);
        """)
init_db()

def admin(x_admin_key: Optional[str]):
    if not ADMIN_KEY or not secrets.compare_digest(x_admin_key or "", ADMIN_KEY):
        raise HTTPException(401, "Invalid admin key")

def agent_row(authorization: Optional[str]):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Device token required")
    token = authorization[7:]
    h = hashlib.sha256(token.encode()).hexdigest()
    with db() as c:
        row = c.execute("SELECT * FROM devices WHERE token_hash=? AND revoked=0", (h,)).fetchone()
    if not row:
        raise HTTPException(401, "Unknown or revoked device")
    with db() as c:
        c.execute("UPDATE devices SET last_seen=? WHERE id=?", (now(), row["id"]))
    return row

def notify(message: str):
    base, topic = os.getenv("NTFY_BASE_URL", "").rstrip("/"), os.getenv("NTFY_TOPIC", "")
    if not base or not topic:
        return
    try:
        req = urllib.request.Request(f"{base}/{topic}", data=message.encode(),
             headers={"Title": "S.M.V-12 status", "Content-Type": "text/plain; charset=utf-8"})
        urllib.request.urlopen(req, timeout=4).read()
    except Exception as e:
        print("ntfy notification failed:", e)

class PairRequest(BaseModel):
    code: str = Field(min_length=8, max_length=32)
    name: str = Field(min_length=1, max_length=80)
    os: str = Field(min_length=1, max_length=40)

class JobRequest(BaseModel):
    note: str = Field(default="Owner-approved selected-file backup", max_length=200)

@app.get("/")
def root():
    return {"service":"S.M.V-12 Backup API", "status":"online", "docs":"/docs"}

@app.post("/api/pairing-codes")
def create_pairing(x_admin_key: Optional[str] = Header(default=None)):
    admin(x_admin_key)
    code = secrets.token_urlsafe(9)
    code_hash = hashlib.sha256(code.encode()).hexdigest()
    expires = (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat()
    with db() as c:
        c.execute("INSERT INTO pairing(code_hash,expires_at) VALUES(?,?)", (code_hash, expires))
    return {"code":code, "expires_at":expires, "instruction":"Share with the device owner for one-time pairing."}

@app.post("/api/devices/pair")
def pair(req: PairRequest):
    h = hashlib.sha256(req.code.encode()).hexdigest()
    with db() as c:
        p = c.execute("SELECT * FROM pairing WHERE code_hash=? AND used=0", (h,)).fetchone()
        if not p or datetime.fromisoformat(p["expires_at"]) < datetime.now(timezone.utc):
            raise HTTPException(400, "Pairing code invalid or expired")
        c.execute("UPDATE pairing SET used=1 WHERE code_hash=?", (h,))
        device_id = "smv-" + secrets.token_hex(6)
        token = secrets.token_urlsafe(32)
        c.execute("INSERT INTO devices(id,name,os,token_hash,created_at,last_seen) VALUES(?,?,?,?,?,?)",
          (device_id, req.name, req.os, hashlib.sha256(token.encode()).hexdigest(), now(), now()))
    notify(f"Device paired: {req.name} ({req.os})")
    return {"device_id":device_id, "device_token":token,
            "message":"Save this token securely. It is shown only once."}

@app.get("/api/devices")
def list_devices(x_admin_key: Optional[str] = Header(default=None)):
    admin(x_admin_key)
    with db() as c:
        rows = c.execute("SELECT id,name,os,created_at,last_seen,revoked FROM devices ORDER BY created_at DESC").fetchall()
    return [dict(r) for r in rows]

@app.post("/api/devices/{device_id}/revoke")
def revoke(device_id: str, x_admin_key: Optional[str] = Header(default=None)):
    admin(x_admin_key)
    with db() as c:
        cur = c.execute("UPDATE devices SET revoked=1 WHERE id=?", (device_id,))
        if cur.rowcount == 0: raise HTTPException(404, "Device not found")
    notify(f"Device revoked: {device_id}")
    return {"ok":True, "device_id":device_id}

@app.post("/api/devices/{device_id}/backup-jobs")
def create_job(device_id: str, req: JobRequest, x_admin_key: Optional[str] = Header(default=None)):
    admin(x_admin_key)
    job_id = "job-" + secrets.token_hex(8)
    with db() as c:
        d = c.execute("SELECT id FROM devices WHERE id=? AND revoked=0", (device_id,)).fetchone()
        if not d: raise HTTPException(404, "Active device not found")
        c.execute("INSERT INTO jobs(id,device_id,status,created_at) VALUES(?,?,?,?)",
                  (job_id, device_id, "pending_owner_approval", now()))
    notify(f"Backup request created for {device_id}; owner approval required.")
    return {"job_id":job_id, "status":"pending_owner_approval", "note":req.note}

@app.get("/api/agent/jobs")
def agent_jobs(authorization: Optional[str] = Header(default=None)):
    d = agent_row(authorization)
    with db() as c:
        rows = c.execute("SELECT id,status,created_at FROM jobs WHERE device_id=? AND status IN ('pending_owner_approval','approved') ORDER BY created_at",
                         (d["id"],)).fetchall()
    return [dict(r) for r in rows]

@app.post("/api/agent/jobs/{job_id}/complete")
def complete_job(job_id: str, authorization: Optional[str] = Header(default=None)):
    d = agent_row(authorization)
    with db() as c:
        cur = c.execute("UPDATE jobs SET status='completed',completed_at=? WHERE id=? AND device_id=?",
                        (now(), job_id, d["id"]))
        if cur.rowcount == 0: raise HTTPException(404, "Job not found")
    notify(f"Backup completed: {job_id}")
    return {"ok":True}

@app.post("/api/agent/jobs/{job_id}/upload")
async def upload(job_id: str, file: UploadFile = File(...),
                 authorization: Optional[str] = Header(default=None)):
    d = agent_row(authorization)
    with db() as c:
        job = c.execute("SELECT * FROM jobs WHERE id=? AND device_id=?", (job_id,d["id"])).fetchone()
        if not job: raise HTTPException(404, "Job not found")
        if job["status"] not in ("pending_owner_approval","approved"):
            raise HTTPException(400, "Job is not accepting uploads")
    # Limit each file to 100 MiB. Names are normalized to avoid path traversal.
    safe_name = Path(file.filename or "upload.bin").name.replace("\x00","")[:180]
    dest_dir = STORAGE / d["id"] / job_id
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / (secrets.token_hex(6) + "_" + safe_name)
    size = 0
    try:
        with dest.open("wb") as out:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > 100 * 1024 * 1024:
                    raise HTTPException(413, "File exceeds 100 MiB limit")
                out.write(chunk)
    except Exception:
        dest.unlink(missing_ok=True)
        raise
    with db() as c:
        c.execute("INSERT INTO uploads(job_id,filename,stored_path,size,created_at) VALUES(?,?,?,?,?)",
                  (job_id,safe_name,str(dest),size,now()))
        c.execute("UPDATE jobs SET status='uploaded',uploaded_count=uploaded_count+1 WHERE id=?", (job_id,))
    notify(f"File received for {job_id}: {safe_name} ({size} bytes)")
    return {"ok":True,"filename":safe_name,"size":size}

@app.get("/api/jobs")
def list_jobs(x_admin_key: Optional[str] = Header(default=None)):
    admin(x_admin_key)
    with db() as c:
        rows = c.execute("""SELECT j.id,j.device_id,j.status,j.created_at,j.completed_at,j.uploaded_count
          FROM jobs j ORDER BY j.created_at DESC LIMIT 100""").fetchall()
    return [dict(r) for r in rows]
