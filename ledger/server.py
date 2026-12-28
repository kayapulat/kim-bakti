"""
KimBaktı - Adım 4: Defter sunucusu (log server)

Adım 3'teki defteri ağ üzerinden erişilebilir yapar. Gerçek hayatta bu
sunucu HASTANENİN DIŞINDA, ayrı bir kurum tarafından işletilir. Hastane
buraya sadece kayıt EKLEYEBİLİR; silme ya da değiştirme uç noktası yoktur.

Uç noktalar:
  GET  /public-key                     Defterin imza doğrulama anahtarı
  POST /entries                        Kayıt ekle -> imzalı "kaydettim" fişi
  GET  /entries/{index}                Bir kaydı oku
  GET  /entries?start=&limit=          Kayıtları toplu oku (denetçi için)
  GET  /checkpoint                     İmzalı kontrol noktası (boyut + kök)
  GET  /proof/inclusion?index=&size=   Dahil etme kanıtı
  GET  /proof/consistency?old=&new=    Tutarlılık kanıtı

Çalıştırma:  uvicorn ledger.server:app --port 8001
"""

import os
from datetime import datetime, timezone

from fastapi import Body, FastAPI, HTTPException

from ledger.ledger import Ledger
from ledger.merkle import leaf_hash
from ledger.signing import canonical, load_or_create_key, sign

LOG_DB = os.environ.get("KIMBAKTI_LOG_DB", "log.db")
LOG_KEY = os.environ.get("KIMBAKTI_LOG_KEY", "keys/log.key")

app = FastAPI(title="KimBaktı defter sunucusu")

# Tarayıcıdaki sayfaların (web/) bu sunucuyu okuyabilmesi için (yerel geliştirme)
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
ledger = Ledger(LOG_DB)
key = load_or_create_key(LOG_KEY)
PUBLIC_KEY = key.verify_key.encode().hex()


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@app.get("/public-key")
def public_key():
    return {"public_key": PUBLIC_KEY}


@app.post("/entries")
def add_entry(entry: dict = Body(...)):
    """Kaydı defterin sonuna ekler ve imzalı bir fiş döndürür.

    Fiş, Sertifika Şeffaflığındaki SCT'nin (Signed Certificate Timestamp)
    karşılığıdır: "Bu kaydı aldım, şu numaraya yazdım." Defter daha sonra
    bu kaydı yok sayarsa, ağ geçidinin elindeki imzalı fiş onu ele verir.
    """
    data = canonical(entry)
    index = ledger.append(data)
    receipt = {"index": index, "leaf_hash": leaf_hash(data).hex(), "timestamp": now()}
    receipt["signature"] = sign(key, receipt)
    return receipt


@app.get("/entries")
def list_entries(start: int = 0, limit: int = 1000):
    """Denetçinin defteri parça parça indirmesi için (en fazla 5000 kayıt)."""
    end = min(ledger.size, start + min(limit, 5000))
    return {"start": start, "size": ledger.size,
            "entries": [ledger.get(i).decode("utf-8") for i in range(start, end)]}


@app.get("/entries/{index}")
def get_entry(index: int):
    try:
        return {"index": index, "data": ledger.get(index).decode("utf-8")}
    except KeyError:
        raise HTTPException(404, "kayıt yok")


@app.get("/checkpoint")
def checkpoint():
    """Defterin o anki imzalı mührü. Adım 5'te tanıklar bunu eş imzalayacak."""
    cp = ledger.checkpoint().to_dict()
    cp["timestamp"] = now()
    cp["signature"] = sign(key, cp)
    return cp


@app.get("/proof/inclusion")
def inclusion(index: int, size: int):
    try:
        return {"index": index, "size": size,
                "proof": [h.hex() for h in ledger.inclusion_proof(index, size)]}
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/proof/consistency")
def consistency(old: int, new: int):
    try:
        return {"old": old, "new": new,
                "proof": [h.hex() for h in ledger.consistency_proof(old, new)]}
    except ValueError as e:
        raise HTTPException(400, str(e))
