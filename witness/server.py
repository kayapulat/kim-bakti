"""
KimBaktı - Adım 5: Tanık sunucusu

Her tanık ayrı bir süreçte, kendi anahtarı ve kendi hafızasıyla çalışır.
Gerçekte farklı kurumların farklı bilgisayarlarında durur.

Uç noktalar:
  GET  /public-key   Tanığın açık anahtarı
  POST /update       Defterden en son kontrol noktasını çek, kontrol et,
                     uygunsa eş imzala (uygun değilse 409 + sebep)
  GET  /latest       En son eş imzalanan kontrol noktası

Çalıştırma (örnek, üç tanık için üç pencere):
  $env:WITNESS_NAME="tanik-1"; uvicorn witness.server:app --port 8101
  $env:WITNESS_NAME="tanik-2"; uvicorn witness.server:app --port 8102
  $env:WITNESS_NAME="tanik-3"; uvicorn witness.server:app --port 8103
"""

import os

import requests
from fastapi import FastAPI, HTTPException

from witness.witness import Witness, WitnessError

NAME = os.environ.get("WITNESS_NAME", "tanik-1")
LOG_URL = os.environ.get("KIMBAKTI_LOG_URL", "http://127.0.0.1:8001").rstrip("/")
KEY_PATH = os.environ.get("WITNESS_KEY", f"keys/{NAME}.key")
STATE_PATH = os.environ.get("WITNESS_STATE", f"witness_state/{NAME}.json")

app = FastAPI(title=f"KimBaktı tanık: {NAME}")

# Tarayıcıdaki sayfaların (web/) bu sunucuyu okuyabilmesi için (yerel geliştirme)
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
_http = requests.Session()
_witness = None
_last_error = None      # Son reddin sebebi (tanık ekranında ALARM göstermek için)


def witness() -> Witness:
    """Tanığı ilk istekte oluştur (defterin açık anahtarını o an öğrenir)."""
    global _witness
    if _witness is None:
        log_pk = _http.get(f"{LOG_URL}/public-key", timeout=5).json()["public_key"]
        _witness = Witness(NAME, KEY_PATH, STATE_PATH, log_pk)
    return _witness


def consistency_from_log(old: int, new: int):
    r = _http.get(f"{LOG_URL}/proof/consistency", params={"old": old, "new": new}, timeout=10)
    r.raise_for_status()
    return r.json()["proof"]


@app.get("/public-key")
def public_key():
    return {"witness": NAME, "public_key": witness().public_key}


@app.post("/update")
def update():
    global _last_error
    cp = _http.get(f"{LOG_URL}/checkpoint", timeout=5).json()
    try:
        cosig = witness().cosign(cp, consistency_from_log)
        _last_error = None
        return cosig
    except WitnessError as e:
        _last_error = {"witness": NAME, "reason": e.reason, "detail": str(e)}
        raise HTTPException(409, _last_error)


@app.get("/status")
def status():
    """Son eş imza ve (varsa) son kontrolde neden reddettiği."""
    return {"witness": NAME, "cosignature": witness().latest_cosignature, "last_error": _last_error}


@app.get("/latest")
def latest():
    """En son eş imza. Diskteki hafızadan okunur, yeniden başlatmada kaybolmaz."""
    cosig = witness().latest_cosignature
    if cosig is None:
        raise HTTPException(404, "henüz eş imza yok: önce python witness/round.py çalıştırın")
    return cosig
