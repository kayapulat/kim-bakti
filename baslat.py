"""
KimBaktı - Sunum için TEK KOMUT

    python baslat.py                 (blokzincir: Sepolia, yüklüyse)
    python baslat.py --ag localhost  (yerel Hardhat ağı; önce npx hardhat node)

Bütün servisleri başlatır ve tarayıcıda kontrol panelini açar:
    http://127.0.0.1:8090

Panelden terminale dokunmadan yapılabilenler:
  - Bir aylık hastane trafiğini deftere yükleme
  - Tanık turu (3 tanık defteri kontrol edip eş imzalar)
  - Blokzincire çapalama (anchor.js'i çalıştırır)
  - Defter sunucusunu kapatıp açma ("önce kayıt" kuralını göstermek için)
  - Saldırı simülasyonu (yönetici kayıt siler) ve saldırı öncesine dönme
  - Denetçi raporu (personel risk tablosu)

Servisler:
  8001 defter · 8000 ağ geçidi · 8002 vatandaş · 8101-8103 tanıklar · 8090 panel
Durdurmak için bu pencerede Ctrl+C.
"""

import argparse
import csv
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

import requests
import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
LOG_DB = Path(os.environ.get("KIMBAKTI_LOG_DB", "log.db"))
BACKUP = LOG_DB.with_name(LOG_DB.name + ".saldiri-oncesi")
WITNESSES = {"tanik-1": 8101, "tanik-2": 8102, "tanik-3": 8103}

SERVICES = {
    "defter": ("ledger.server:app", 8001, {}),
    "ağ geçidi": ("gateway.app:app", 8000, {}),
    "vatandaş": ("citizen.server:app", 8002, {}),
    **{name: ("witness.server:app", port, {"WITNESS_NAME": name}) for name, port in WITNESSES.items()},
}
procs = {}
task = {"name": None, "running": False, "done": 0, "total": 0, "message": ""}
NET = "sepolia"


# ---------------------------------------------------------------------------
# Servis yönetimi
# ---------------------------------------------------------------------------
def is_up(port):
    try:
        requests.get(f"http://127.0.0.1:{port}/docs", timeout=0.5)
        return True
    except requests.RequestException:
        return False


def start(name):
    target, port, env = SERVICES[name]
    if is_up(port):
        return
    procs[name] = subprocess.Popen([sys.executable, "-m", "uvicorn", target, "--port", str(port),
                                    "--log-level", "warning"], env={**os.environ, **env})
    for _ in range(80):
        if is_up(port):
            return
        time.sleep(0.25)


def stop(name):
    p = procs.pop(name, None)
    if p:
        p.terminate()
        try:
            p.wait(10)
        except subprocess.TimeoutExpired:
            p.kill()
    port = SERVICES[name][1]
    for _ in range(40):
        if not is_up(port):
            return
        time.sleep(0.25)


def checkpoint():
    try:
        return requests.get("http://127.0.0.1:8001/checkpoint", timeout=2).json()
    except requests.RequestException:
        return None


def run_background(name, fn):
    if task["running"]:
        raise HTTPException(409, f"Şu an başka bir iş çalışıyor: {task['name']}")
    task.update(name=name, running=True, done=0, total=0, message="")

    def wrapper():
        try:
            fn()
        except Exception as e:      # Hata mesajı panelde görünsün
            task["message"] = f"Hata: {e}"
        finally:
            task["running"] = False
    threading.Thread(target=wrapper, daemon=True).start()
    return {"started": name}


# ---------------------------------------------------------------------------
# Kontrol paneli API'si
# ---------------------------------------------------------------------------
app = FastAPI(title="KimBaktı kontrol paneli")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.get("/")
def home():
    return RedirectResponse(f"/web/index.html?ag={NET}")


@app.get("/api/status")
def status():
    return {"network": NET,
            "deployed": (ROOT / "contracts" / "deployments" / f"{NET}.json").exists(),
            "services": [{"name": n, "port": SERVICES[n][1], "up": is_up(SERVICES[n][1])} for n in SERVICES],
            "checkpoint": checkpoint(), "attacked": BACKUP.exists(), "task": task}


@app.post("/api/replay")
def replay(limit: int = 0):
    """access_events.csv'deki erişimleri ağ geçidinden geçirir (replay.py ile aynı)."""
    cp = checkpoint()
    if cp is None:
        raise HTTPException(503, "Defter sunucusu kapalı")
    with open(ROOT / "data" / "access_events.csv", encoding="utf-8") as f:
        events = list(csv.DictReader(f))
    start_at = cp["size"]                       # Zaten yüklenenleri tekrar gönderme
    events = events[start_at: start_at + limit] if limit else events[start_at:]
    if not events:
        raise HTTPException(409, "Bütün trafik zaten defterde")

    def job():
        task["total"] = len(events)
        s = requests.Session()
        for e in events:
            body = {k: e[k] for k in ("staff_id", "tckn", "category", "purpose", "timestamp")}
            s.post("http://127.0.0.1:8000/access", json=body, headers={"X-Source-IP": e["source_ip"]}, timeout=10)
            task["done"] += 1
        task["message"] = f"{len(events)} erişim deftere yazıldı."
    return run_background("Trafik yükleniyor", job)


@app.post("/api/round")
def witness_round():
    """Üç tanığa 'defteri kontrol et ve eş imzala' der (round.py ile aynı)."""
    out = {}
    for name, port in WITNESSES.items():
        try:
            r = requests.post(f"http://127.0.0.1:{port}/update", timeout=60)
            out[name] = {"ok": r.ok, **(r.json() if r.ok else {"reason": r.json().get("detail", {}).get("reason", r.text)})}
        except requests.RequestException as e:
            out[name] = {"ok": False, "reason": f"ulaşılamadı ({e.__class__.__name__})"}
    return out


@app.post("/api/anchor")
def anchor():
    """contracts/scripts/anchor.js'i çalıştırır (tanık anahtarlarıyla zincire onay)."""
    config = os.environ.get("KIMBAKTI_HARDHAT_CONFIG")
    cmd = f"npx hardhat {'--config ' + config + ' ' if config else ''}run scripts/anchor.js --network {NET}"

    def job():
        task["total"] = 1
        r = subprocess.run(cmd, shell=True, cwd=ROOT / "contracts", capture_output=True,
                           text=True, encoding="utf-8", errors="replace")
        task["message"] = (r.stdout + r.stderr).strip()
        task["done"] = 1
    return run_background("Blokzincire çapalanıyor", job)


@app.post("/api/log/{action}")
def log_server(action: str):
    if action == "stop":
        stop("defter")
    elif action == "start":
        start("defter")
    else:
        raise HTTPException(404)
    return {"up": is_up(8001)}


@app.post("/api/attack")
def attack():
    """Kötü niyetli yönetici: defter kapalıyken S017'nin gece izlerini siler ve
    boşluğu 400 sahte kayıtla doldurur. Öncesinin yedeği alınır."""
    stop("defter")
    if not BACKUP.exists():
        shutil.copy2(LOG_DB, BACKUP)
    r = subprocess.run([sys.executable, "ledger/attack.py", "--db", str(LOG_DB), "--pad", "400"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    start("defter")
    return {"message": (r.stdout + r.stderr).strip()}


@app.post("/api/restore")
def restore():
    if not BACKUP.exists():
        raise HTTPException(409, "Saldırı yedeği yok")
    stop("defter")
    shutil.copy2(BACKUP, LOG_DB)
    BACKUP.unlink()
    start("defter")
    return {"message": "Defter saldırı öncesine döndürüldü."}


@app.post("/api/audit")
def audit():
    """Denetçi: defteri indirip doğrular ve kuralları çalıştırır (detect/run.py)."""
    r = subprocess.run([sys.executable, "detect/run.py"], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode != 0 or not Path("alerts.json").exists():
        raise HTTPException(500, (r.stdout + r.stderr).strip()[-500:])
    data = json.loads(Path("alerts.json").read_text(encoding="utf-8"))
    return {"output": r.stdout.strip(), "staff": data["staff"]}


# Sayfalar ve sözleşme bilgisi aynı adresten sunulur (ayrı http.server gerekmez)
(ROOT / "contracts" / "deployments").mkdir(parents=True, exist_ok=True)
app.mount("/web", StaticFiles(directory=ROOT / "web", html=True), name="web")
app.mount("/contracts/deployments", StaticFiles(directory=ROOT / "contracts" / "deployments"), name="dep")


def main():
    global NET
    ap = argparse.ArgumentParser()
    ap.add_argument("--ag", choices=["sepolia", "localhost"], default=None)
    ap.add_argument("--tarayici-acma", action="store_true", help="Tarayıcıyı otomatik açma")
    args = ap.parse_args()
    NET = args.ag or ("sepolia" if (ROOT / "contracts" / "deployments" / "sepolia.json").exists() else "localhost")

    busy = [n for n, (_, port, _) in SERVICES.items() if is_up(port)]
    if busy:
        print(f"UYARI: Şu servisler zaten açık, onlar kullanılacak: {', '.join(busy)}")
        print("       (Eski run_all.py ya da uvicorn pencereleri açıksa kapatmanız önerilir.)\n")
    for name in SERVICES:
        start(name)
        print(f"  {name:<10} http://127.0.0.1:{SERVICES[name][1]}  {'hazır' if is_up(SERVICES[name][1]) else 'BAŞLAMADI'}")
    print(f"\nBlokzincir: {NET}\nKontrol paneli: http://127.0.0.1:8090   (Durdurmak için Ctrl+C)\n")
    if not args.tarayici_acma:
        threading.Timer(1.5, lambda: webbrowser.open("http://127.0.0.1:8090")).start()
    try:
        uvicorn.run(app, host="127.0.0.1", port=8090, log_level="warning")
    finally:
        print("Kapatılıyor...")
        for name in list(procs):
            stop(name)


if __name__ == "__main__":
    main()
