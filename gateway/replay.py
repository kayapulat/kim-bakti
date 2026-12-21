"""
KimBaktı - Adım 4: Bir aylık hastane trafiğini ağ geçidinden geçirir.

access_events.csv'deki her erişim, sanki personel o an dosyayı açıyormuş
gibi ağ geçidine gönderilir. Böylece bütün erişimler gerçek akıştan geçip
deftere yazılır. Sonda ortalama süreyi ve defterin son durumunu yazar.

Çalıştırma (iki sunucu da açıkken):
    python gateway/replay.py            # tüm erişimler
    python gateway/replay.py --limit 500
    python gateway/replay.py --skip 5000      # ilk 5000'i atla, kalanları gönder
"""

import argparse
import csv
import statistics
import time
from pathlib import Path

import requests

DATA = Path(__file__).parent.parent / "data" / "access_events.csv"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gateway", default="http://127.0.0.1:8000")
    ap.add_argument("--log", default="http://127.0.0.1:8001")
    ap.add_argument("--skip", type=int, default=0)
    ap.add_argument("--limit", type=int, default=None)
    args = ap.parse_args()

    with open(DATA, encoding="utf-8") as f:
        events = list(csv.DictReader(f))[args.skip:]
    events = events[: args.limit]

    s = requests.Session()
    times, codes = [], {}
    for i, e in enumerate(events, 1):
        body = {k: e[k] for k in ("staff_id", "tckn", "category", "purpose", "timestamp")}
        t0 = time.perf_counter()
        r = s.post(f"{args.gateway}/access", json=body,
                   headers={"X-Source-IP": e["source_ip"]}, timeout=10)
        times.append((time.perf_counter() - t0) * 1000)
        codes[r.status_code] = codes.get(r.status_code, 0) + 1
        if i % 1000 == 0:
            print(f"  {i}/{len(events)} erişim gönderildi")

    cp = s.get(f"{args.log}/checkpoint", timeout=5).json()
    print(f"\nGönderilen erişim: {len(events)}   Yanıt kodları: {codes}")
    print(f"Erişim başına süre: ortalama {statistics.mean(times):.1f} ms, "
          f"medyan {statistics.median(times):.1f} ms")
    print(f"Defter: {cp['size']} kayıt, kök {cp['root'][:32]}...")


if __name__ == "__main__":
    main()
