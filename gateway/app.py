"""
KimBaktı - Adım 4: Hastane erişim ağ geçidi ("önce kayıt, sonra veri")

Hastane personeli hasta dosyasına doğrudan değil, bu ağ geçidi üzerinden
erişir. Tek kural:

    Erişim, hastanenin DIŞINDAKİ deftere yazılıp imzalı fiş alınmadan
    hasta verisi personele GÖSTERİLMEZ.

Akış (POST /access):
  1. Personeli tanı (bilinmeyen personel -> 403).
  2. Erişim olayını hazırla: kim, kimin, hangi veri, hangi amaç, nereden, ne zaman.
  3. Olayı defter sunucusuna gönder, imzalı fişi al.
  4. Fişi doğrula: imza defterin mi, hash gönderdiğimiz kayda mı ait?
  5. Ancak şimdi hasta verisini döndür.
  Defter ulaşılamazsa ya da fiş geçersizse -> 503, VERİ YOK.

Adım 7: Deftere T.C. numarası DEĞİL, anahtarlı takma ad (subject) yazılır.
Defteri okuyan biri kimin dosyasına bakıldığını anlayamaz; vatandaş ise
kendi takma adıyla kendi kayıtlarını bulabilir (privacy/pseudonym.py).

Çalıştırma:  uvicorn gateway.app:app --port 8000
             (Önce defter sunucusu 8001 portunda çalışıyor olmalı.)
"""

import csv
import hashlib
import itertools
import os
from datetime import datetime
from pathlib import Path
from typing import Optional

import requests
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from ledger.merkle import leaf_hash
from ledger.signing import canonical, verify
from privacy.pseudonym import load_or_create_secret, pseudonym

DATA = Path(__file__).parent.parent / "data"
LOG_URL = os.environ.get("KIMBAKTI_LOG_URL", "http://127.0.0.1:8001")


# ---------------------------------------------------------------------------
# Hastanenin kendi veritabanı (sahte)
# ---------------------------------------------------------------------------
def load_csv(name):
    with open(DATA / name, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def fake_medical_record(p: dict) -> dict:
    """T.C. numarasından her seferinde aynı çıkan sahte bir sağlık kaydı."""
    h = int(hashlib.sha256(p["tckn"].encode()).hexdigest(), 16)
    return {
        "tckn": p["tckn"], "name": f'{p["first_name"]} {p["last_name"]}',
        "district": p["district"],
        "blood_type": ["A+", "A-", "B+", "B-", "AB+", "0+", "0-"][h % 7],
        "last_lab": {"glucose": 70 + h % 60, "cholesterol": 150 + h % 90},
    }


PATIENTS = {p["tckn"]: fake_medical_record(p) for p in load_csv("patients.csv")}
STAFF = {s["staff_id"]: s for s in load_csv("staff.csv")}
APPOINTMENTS = load_csv("appointments.csv")
ROLES_TR = {"doctor": "Doktor", "nurse": "Hemşire", "secretary": "Sekreter"}
PSEUDO_SECRET = load_or_create_secret()


# ---------------------------------------------------------------------------
# Defter istemcisi
# ---------------------------------------------------------------------------
class LogClient:
    """Defter sunucusuyla konuşur. `session` gerçek bir requests.Session ya
    da testlerde FastAPI TestClient olabilir (ikisi de .get/.post sunar)."""

    def __init__(self, base_url: str, session=None):
        self.base_url = base_url.rstrip("/")
        self.session = session or requests.Session()
        # Gerçek ağda 5 sn'de cevap gelmezse vazgeç; testlerde zaman aşımı yok
        self.kw = {"timeout": 5} if session is None else {}
        self._public_key = None

    @property
    def public_key(self) -> str:
        if self._public_key is None:
            r = self.session.get(f"{self.base_url}/public-key", **self.kw)
            r.raise_for_status()
            self._public_key = r.json()["public_key"]
        return self._public_key

    def append(self, entry: dict) -> dict:
        r = self.session.post(f"{self.base_url}/entries", json=entry, **self.kw)
        r.raise_for_status()
        return r.json()


app = FastAPI(title="KimBaktı hastane ağ geçidi")
# Personel ekranı (web/staff.html) tarayıcıdan bu servise bağlanır
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.state.log = LogClient(LOG_URL)
_counter = itertools.count(1)


class AccessRequest(BaseModel):
    staff_id: str
    tckn: str
    category: str                    # lab, imaging, prescription, demographics
    purpose: str                     # treatment, registration, ...
    timestamp: Optional[str] = None  # Sadece simülasyon: geçmiş olayları yeniden oynatmak için


def receipt_is_valid(receipt: dict, entry: dict, public_key: str) -> bool:
    """Fiş gerçekten defterden mi geliyor ve gerçekten BU kayda mı ait?"""
    body = {k: receipt[k] for k in ("index", "leaf_hash", "timestamp")}
    return (verify(public_key, body, receipt["signature"])
            and receipt["leaf_hash"] == leaf_hash(canonical(entry)).hex())


@app.post("/access")
def access(req: AccessRequest, request: Request,
           x_source_ip: Optional[str] = Header(None)):
    staff = STAFF.get(req.staff_id)
    if staff is None:
        raise HTTPException(403, "bilinmeyen personel")

    entry = {
        "event_id": f"G{next(_counter):06d}",
        "timestamp": req.timestamp or datetime.now().isoformat(timespec="seconds"),
        "staff_id": req.staff_id,
        "subject": pseudonym(PSEUDO_SECRET, req.tckn),   # T.C. numarası deftere GİRMEZ
        "hospital": staff["hospital"],
        "category": req.category,
        "purpose": req.purpose,
        # Simülasyonda personelin adresi başlıkla verilir; gerçekte bağlantıdan okunur
        "source_ip": x_source_ip or (request.client.host if request.client else "?"),
    }

    # ---- ÖNCE KAYIT ----
    log: LogClient = app.state.log
    try:
        receipt = log.append(entry)
        ok = receipt_is_valid(receipt, entry, log.public_key)
    except Exception:
        ok = False
    if not ok:
        raise HTTPException(503, "erişim deftere yazılamadı; veri gösterilmiyor")

    # ---- SONRA VERİ ----
    record = PATIENTS.get(req.tckn)
    if record is None:
        # Olmayan birini aramak da kayda geçti (tarama girişimlerini görmek için)
        raise HTTPException(404, "hasta bulunamadı")
    return {"record": record, "receipt": receipt}


# ---------------------------------------------------------------------------
# Personel ekranı için yardımcı uç noktalar (hastanenin kendi bilgileri)
# ---------------------------------------------------------------------------
@app.get("/staff")
def staff_list():
    """Personel giriş ekranındaki liste (gerçekte hastanenin kimlik sistemi)."""
    return [{"staff_id": s["staff_id"], "name": f'{s["first_name"]} {s["last_name"]}',
             "role": ROLES_TR.get(s["role"], s["role"]), "hospital": s["hospital"],
             "home_ip": s["home_ip"]} for s in STAFF.values()]


@app.get("/staff/{staff_id}/patients")
def staff_patients(staff_id: str):
    """DEMO kolaylığı: personelin hastanesinde randevusu olan birkaç hasta ve
    hiçbir randevu ilişkisi olmayan birkaç hasta (merak senaryosu için)."""
    s = STAFF.get(staff_id)
    if s is None:
        raise HTTPException(404, "bilinmeyen personel")
    own = [a for a in APPOINTMENTS if a["hospital"] == s["hospital"]
           and (a["doctor_id"] == staff_id or s["role"] != "doctor")]
    with_appt, seen = [], set()
    for a in own:
        if a["tckn"] not in seen and len(with_appt) < 5:
            seen.add(a["tckn"])
            with_appt.append({"tckn": a["tckn"], "name": PATIENTS[a["tckn"]]["name"], "date": a["date"]})
    related = {a["tckn"] for a in APPOINTMENTS if a["hospital"] == s["hospital"]}
    elsewhere = {a["tckn"] for a in APPOINTMENTS} - related     # Başka hastanenin hastaları
    others = [{"tckn": t, "name": p["name"], "district": p["district"]}
              for t, p in PATIENTS.items() if t in elsewhere][:4]
    return {"with_appointment": with_appt, "without_appointment": others}


@app.get("/appointments/{tckn}")
def appointments(tckn: str):
    """Hastanın randevuları (hastane içi bilgi; erişimin bakım bağlamı için)."""
    return [a for a in APPOINTMENTS if a["tckn"] == tckn]
