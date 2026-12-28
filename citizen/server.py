"""
KimBaktı - Adım 8: Vatandaş servisi ("e-Devlet" taklidi)

Vatandaş sayfasının (web/citizen.html) arkasındaki küçük servis. Gerçek
hayatta bu, kimliği doğrulayan bağımsız bir kurumdur (ör. e-Devlet).
Prototipte "giriş" sadece T.C. numarasının kontrol hanelerine bakar.

Bu servis kayıtları KENDİSİ göstermez ve doğrulamaz: Sayfa kayıtları
doğrudan defterden alır ve Merkle kanıtlarını tarayıcıda kendisi kontrol
eder. Bu servisin üç işi var:
  POST /login            T.C. numarası -> takma ad (anahtar sadece burada)
  GET  /staff            Personel rehberi: "S017" yerine ad, rol, hastane
  GET  /alerts/{takma}   Bu kişinin kayıtları için kural tabanlı alarmlar (canlı:
                         defter her değiştiğinde kurallar yeniden çalıştırılır)
  GET  /demo-examples    SADECE DEMO: sunumda kullanılacak örnek kişiler

Çalıştırma:  uvicorn citizen.server:app --port 8002   (run_all.py de başlatır)
"""

import csv
import json
import os
import threading
from pathlib import Path

import requests
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from data.generate import is_valid_tckn
from detect.rules import RULES, detect
from privacy.pseudonym import load_or_create_secret, pseudonym

DATA = Path(__file__).resolve().parent.parent / "data"
LOG_URL = os.environ.get("KIMBAKTI_LOG_URL", "http://127.0.0.1:8001")
ROLES = {"doctor": "Doktor", "nurse": "Hemşire", "secretary": "Sekreter"}

app = FastAPI(title="KimBaktı vatandaş servisi")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
SECRET = load_or_create_secret()


def load_csv(name):
    with open(DATA / name, encoding="utf-8") as f:
        return list(csv.DictReader(f))


# Kuralların bağlamı: tuzak kimliklerin ve randevuların takma adları
DECOYS = {pseudonym(SECRET, t) for t in json.loads((DATA / "decoys.json").read_text(encoding="utf-8"))}
CARE = {(pseudonym(SECRET, a["tckn"]), a["hospital"], a["date"]) for a in load_csv("appointments.csv")}

STAFF = {s["staff_id"]: {"name": f'{s["first_name"]} {s["last_name"]}',
                         "role": ROLES.get(s["role"], s["role"]), "hospital": s["hospital"]}
         for s in load_csv("staff.csv")}


class Login(BaseModel):
    tckn: str


@app.post("/login")
def login(req: Login):
    tckn = req.tckn.strip()
    if not is_valid_tckn(tckn):
        raise HTTPException(400, "Geçersiz T.C. kimlik numarası")
    return {"subject": pseudonym(SECRET, tckn), "masked": tckn[:3] + "******" + tckn[-2:]}


@app.get("/staff")
def staff():
    return STAFF


_cache = {"key": None, "alerts": []}
_lock = threading.Lock()


def log_entries():
    """Defterin tamamı [(kayıt_no, kayıt)]. Önbellek anahtarı (boyut, kök):
    defter değişince (yeni kayıt ya da kurcalama) kurallar yeniden çalışır."""
    s = requests.Session()
    cp = s.get(f"{LOG_URL}/checkpoint", timeout=5).json()
    raw = []
    while len(raw) < cp["size"]:
        r = s.get(f"{LOG_URL}/entries", params={"start": len(raw), "limit": 5000}, timeout=30).json()
        if not r["entries"]:
            break
        raw += r["entries"]
    return (cp["size"], cp["root"]), [(i, json.loads(d)) for i, d in enumerate(raw)]


def current_alerts():
    with _lock:
        try:
            key, entries = log_entries()
        except requests.RequestException:
            return None
        if key != _cache["key"]:
            entries = [(i, e) for i, e in entries if "subject" in e]
            _cache.update(key=key, alerts=detect(entries, DECOYS, CARE))
        return _cache["alerts"]


@app.get("/alerts/{subject}")
def alerts(subject: str):
    """{kayıt_no: [kural, ...]} ve kural açıklamaları."""
    all_alerts = current_alerts()
    if all_alerts is None:
        return {"available": False, "alerts": {}, "rules": {}}
    found = {}
    for a in all_alerts:
        if a["subject"] == subject:
            found.setdefault(str(a["index"]), []).append(a["rule"])
    return {"available": True, "alerts": found,
            "rules": {k: {"level": v[0], "text": v[2]} for k, v in RULES.items()}}


@app.get("/demo-examples")
def demo_examples():
    """Sunumda tek tıkla denemek için her senaryodan bir kişi (sadece sahte veri)."""
    events = load_csv("access_events.csv")
    decoys = set(json.loads((DATA / "decoys.json").read_text(encoding="utf-8")))
    labels = {}
    for e in events:
        labels.setdefault(e["tckn"], set()).add(e["label"])
    pick = {}
    for tckn, ls in labels.items():
        if tckn in decoys:
            continue
        for label in ("curiosity", "bulk", "credential"):
            if label in ls and label not in pick:
                pick[label] = tckn
        if ls == {"legit"} and "legit" not in pick:
            pick["legit"] = tckn
    names = {"legit": "Normal hasta", "curiosity": "Merakla bakılan kişi",
             "bulk": "Toplu veri çekmeye uğrayan", "credential": "Şifresi paylaşılan doktorun hastası"}
    return [{"label": names[k], "tckn": pick[k]} for k in ("legit", "curiosity", "bulk", "credential") if k in pick]
