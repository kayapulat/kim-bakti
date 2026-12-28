"""
KimBaktı - Ağ geçidini, vatandaş servisini ve 3 tanığı tek komutla başlatır.

Defter sunucusu bilerek AYRI bir pencerede çalışır (saldırı denemesinde onu
kapatıp açacağız):
    Pencere 1:  uvicorn ledger.server:app --port 8001
    Pencere 2:  python run_all.py
Durdurmak için Pencere 2'de Ctrl+C.
"""

import os
import subprocess
import sys
import time

import requests

SERVICES = [
    ("ağ geçidi", "gateway.app:app", 8000, {}),
    ("vatandaş", "citizen.server:app", 8002, {}),
    ("tanik-1", "witness.server:app", 8101, {"WITNESS_NAME": "tanik-1"}),
    ("tanik-2", "witness.server:app", 8102, {"WITNESS_NAME": "tanik-2"}),
    ("tanik-3", "witness.server:app", 8103, {"WITNESS_NAME": "tanik-3"}),
]


def main():
    try:
        requests.get("http://127.0.0.1:8001/public-key", timeout=2)
    except requests.RequestException:
        print("Önce defter sunucusunu başlatın:  uvicorn ledger.server:app --port 8001")
        sys.exit(1)

    procs = []
    for name, target, port, env in SERVICES:
        p = subprocess.Popen([sys.executable, "-m", "uvicorn", target, "--port", str(port),
                              "--log-level", "warning"], env={**os.environ, **env})
        procs.append((name, port, p))

    for name, port, _ in procs:
        for _ in range(60):
            try:
                requests.get(f"http://127.0.0.1:{port}/docs", timeout=1)
                print(f"  {name:10s} http://127.0.0.1:{port}  hazır")
                break
            except requests.RequestException:
                time.sleep(0.25)

    print("\nHepsi çalışıyor. Durdurmak için Ctrl+C.")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nKapatılıyor...")
    finally:
        for _, _, p in procs:
            p.terminate()


if __name__ == "__main__":
    main()
