import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import requests, platform, json, os, threading, time
from pathlib import Path

APP = "S.M.V-12 Agent"
CONFIG = Path.home() / ".smv12-agent.json"
POLL_SECONDS = 8

class Agent:
    def __init__(self, root):
        self.root=root; root.title(APP); root.geometry("560x430")
        root.configure(bg="#0b1220")
        self.session=requests.Session(); self.running=False
        self.base=tk.StringVar(); self.code=tk.StringVar(); self.name=tk.StringVar(value=platform.node() or "Repair device")
        self.status=tk.StringVar(value="Not paired")
        self.build_ui(); self.load_config()

    def build_ui(self):
        style=ttk.Style(); style.theme_use("clam")
        style.configure("TLabel",background="#0b1220",foreground="#e8f0ff")
        style.configure("TButton",padding=8)
        frame=ttk.Frame(self.root,padding=18); frame.pack(fill="both",expand=True)
        ttk.Label(frame,text="S.M.V-12 AGENT",font=("Arial",18,"bold")).pack(anchor="w")
        ttk.Label(frame,text="Visible, owner-approved selected-file backup").pack(anchor="w",pady=(0,14))
        for label,var,show in [("Backend URL",self.base,""),("Device name",self.name,""),("One-time pairing code",self.code,"")]:
            ttk.Label(frame,text=label).pack(anchor="w")
            ttk.Entry(frame,textvariable=var,show=show).pack(fill="x",pady=(3,9))
        ttk.Button(frame,text="Pair this device",command=self.pair).pack(anchor="w")
        ttk.Separator(frame).pack(fill="x",pady=14)
        ttk.Label(frame,textvariable=self.status,font=("Arial",11,"bold")).pack(anchor="w")
        ttk.Label(frame,text="Backup requests require local approval. You choose the files; nothing is scanned automatically.",
                  wraplength=500).pack(anchor="w",pady=10)
        row=ttk.Frame(frame); row.pack(anchor="w")
        ttk.Button(row,text="Start monitoring",command=self.start).pack(side="left",padx=(0,8))
        ttk.Button(row,text="Stop",command=self.stop).pack(side="left")
        self.log=tk.Text(frame,height=7,bg="#101d30",fg="#c7d9f5",insertbackground="white")
        self.log.pack(fill="both",expand=True,pady=(12,0))

    def write(self,s):
        self.root.after(0,lambda:(self.log.insert("end",s+"\n"),self.log.see("end")))

    def load_config(self):
        if CONFIG.exists():
            try:
                d=json.loads(CONFIG.read_text())
                self.base.set(d.get("base","")); self.token=d.get("token","")
                self.device_id=d.get("device_id",""); self.status.set("Paired: "+self.device_id)
            except Exception: pass

    def pair(self):
        try:
            b=self.base.get().rstrip("/")
            r=requests.post(b+"/api/devices/pair",json={"code":self.code.get().strip(),
                "name":self.name.get().strip(),"os":platform.system()},timeout=10)
            r.raise_for_status(); d=r.json()
            self.token=d["device_token"]; self.device_id=d["device_id"]
            CONFIG.write_text(json.dumps({"base":b,"token":self.token,"device_id":self.device_id}))
            try: os.chmod(CONFIG,0o600)
            except Exception: pass
            self.status.set("Paired: "+self.device_id)
            self.write("Pairing successful. Device token saved locally.")
            messagebox.showinfo(APP,"Device paired successfully.")
        except Exception as e: messagebox.showerror(APP,"Pairing failed: "+str(e))

    def headers(self):
        return {"Authorization":"Bearer "+self.token}

    def start(self):
        if not getattr(self,"token",None):
            messagebox.showwarning(APP,"Pair this device first."); return
        if self.running:return
        self.running=True; self.status.set("Monitoring — visible and active")
        threading.Thread(target=self.loop,daemon=True).start()

    def stop(self):
        self.running=False; self.status.set("Stopped by device owner")

    def loop(self):
        while self.running:
            try:
                r=self.session.get(self.base.get().rstrip("/")+"/api/agent/jobs",
                                  headers=self.headers(),timeout=10)
                if r.status_code==401:
                    self.write("Device access revoked or token invalid."); self.stop(); break
                r.raise_for_status()
                for job in r.json():
                    if job["status"]=="pending_owner_approval":
                        self.root.after(0,lambda j=job:self.approve_and_backup(j))
            except Exception as e: self.write("Connection: "+str(e))
            time.sleep(POLL_SECONDS)

    def approve_and_backup(self,job):
        if not self.running:return
        ok=messagebox.askyesno(APP,
            "A backup request was received.\n\nJob: "+job["id"]+
            "\n\nDo you approve selecting files to back up now?")
        if not ok:
            self.write("Request declined by device owner: "+job["id"]); return
        paths=filedialog.askopenfilenames(title="Select only the files you authorize")
        if not paths:
            self.write("No files selected; nothing uploaded."); return
        threading.Thread(target=self.upload_files,args=(job["id"],paths),daemon=True).start()

    def upload_files(self,job_id,paths):
        url=self.base.get().rstrip("/")+"/api/agent/jobs/"+job_id+"/upload"
        for p in paths:
            try:
                with open(p,"rb") as f:
                    r=self.session.post(url,headers=self.headers(),
                        files={"file":(Path(p).name,f,"application/octet-stream")},timeout=180)
                r.raise_for_status(); self.write("Uploaded with owner approval: "+Path(p).name)
            except Exception as e:self.write("Upload failed: "+Path(p).name+" — "+str(e))
        try:
            r=self.session.post(self.base.get().rstrip("/")+"/api/agent/jobs/"+job_id+"/complete",
                                headers=self.headers(),timeout=15); r.raise_for_status()
            self.write("Backup job completed: "+job_id)
        except Exception as e:self.write("Completion report failed: "+str(e))

if __name__=="__main__":
    root=tk.Tk(); Agent(root); root.mainloop()
