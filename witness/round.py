"""
KimBaktı - Adım 5: Tanık turu

Bütün tanıklara "defteri kontrol et ve imzala" der, sonra sonucu yazar:
kaç tanık imzaladı, kaçı reddetti, kontrol noktası güvenilir mi (yeter
sayıda tanık aynı kökü imzaladı mı?).

Gerçek bir sistemde bu tur birkaç dakikada bir otomatik çalışır.

Çalıştırma:  python witness/round.py
"""

import argparse
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).parent.parent))
from witness.witness import is_witnessed   # noqa: E402

WITNESSES = ["http://127.0.0.1:8101", "http://127.0.0.1:8102", "http://127.0.0.1:8103"]
QUORUM = 2   # 3 tanıktan en az 2'si


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", default="http://127.0.0.1:8001")
    args = ap.parse_args()

    s = requests.Session()
    cp = s.get(f"{args.log}/checkpoint", timeout=5).json()
    print(f"Defterin kontrol noktası: {cp['size']} kayıt, kök {cp['root'][:16]}...")

    keys, cosigs = {}, []
    for url in WITNESSES:
        info = s.get(f"{url}/public-key", timeout=5).json()
        keys[info["witness"]] = info["public_key"]
        r = s.post(f"{url}/update", timeout=30)
        if r.status_code == 200:
            cosigs.append(r.json())
            print(f"  {info['witness']}: İMZALADI")
        else:
            d = r.json()["detail"]
            print(f"  {info['witness']}: REDDETTİ ({d['reason']}) - {d['detail']}")

    ok = is_witnessed(cp["size"], cp["root"], cosigs, keys, QUORUM)
    print(f"\n{len(cosigs)}/{len(WITNESSES)} tanık imzaladı. "
          + ("Kontrol noktası GÜVENİLİR." if ok
             else f"Kontrol noktası GÜVENİLMEZ (en az {QUORUM} imza gerekli) -> ALARM"))


if __name__ == "__main__":
    main()
