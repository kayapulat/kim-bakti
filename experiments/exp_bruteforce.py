"""
KimBaktı - Adım 9, Deney 2: Düz SHA-256 neden yetmez, HMAC neden dayanır?

Senaryo: Defter herkese açık. Biz T.C. numarasını anahtarsız SHA-256 ile
özetleyip yazsaydık, bir saldırgan defterdeki özetleri geri çevirebilir miydi?

Geçerli T.C. numarası sayısı sadece 9 x 10^8 = 900 milyon (son iki hane,
ilk dokuzdan hesaplanan kontrol hanesi). Saldırgan hepsini sırayla deneyip
özetini defterdeki özetlerle karşılaştırır.

Çıktı:
  1. Bu bilgisayarın hızı (deneme/saniye, tüm çekirdekler)
  2. Tüm uzayı taramanın tahmini süresi
  3. Gerçek kırma: ilk hanesi verilen dilimde (100 milyon numara) sahte
     hastaların özetlerini GERÇEKTEN geri çevirir (--dilim ile seçilir)
     --tam ile 900 milyonun hepsini tarar ve bütün hastaları çevirir.
  4. Aynı saldırı HMAC takma adlara karşı: anahtar olmadan sıfır başarı.

Çalıştırma:  python experiments/exp_bruteforce.py            (birkaç dakika)
             python experiments/exp_bruteforce.py --tam      (tüm uzay)
"""

import argparse
import csv
import hashlib
import json
import os
import sys
import time
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from privacy.pseudonym import pseudonym  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "experiments" / "results"

# Son dört hane (6.-9.) için önceden hesaplanmış parçalar
SUFFIX = []
for d6 in range(10):
    for d7 in range(10):
        for d8 in range(10):
            for d9 in range(10):
                SUFFIX.append((f"{d6}{d7}{d8}{d9}", d7 + d9, d6 + d8, d6 + d7 + d8 + d9))

_targets = set()


def _init(targets):
    global _targets
    _targets = targets


def scan_prefix2(p2: int):
    """İlk iki hanesi p2 olan (10 milyon) geçerli numarayı tarar."""
    sha = hashlib.sha256
    found = []
    d1, d2 = divmod(p2, 10)
    for d3 in range(10):
        for d4 in range(10):
            for d5 in range(10):
                pre = f"{d1}{d2}{d3}{d4}{d5}"
                o, e, t = d1 + d3 + d5, d2 + d4, d1 + d2 + d3 + d4 + d5
                for sfx, so, se, st in SUFFIX:
                    d10 = ((o + so) * 7 - (e + se)) % 10
                    d11 = (t + st + d10) % 10
                    s = f"{pre}{sfx}{d10}{d11}"
                    if sha(s.encode()).digest() in _targets:
                        found.append(s)
    return found


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dilim", type=int, default=8, help="Gerçekten taranacak ilk hane (1-9)")
    ap.add_argument("--tam", action="store_true", help="900 milyonun hepsini tara")
    ap.add_argument("--cekirdek", type=int, default=os.cpu_count())
    args = ap.parse_args()

    with open(ROOT / "data" / "patients.csv", encoding="utf-8") as f:
        patients = [p["tckn"] for p in csv.DictReader(f)]
    # Saldırganın elindeki: defterde düz SHA-256 olarak duran özetler
    leaked = {hashlib.sha256(t.encode()).digest() for t in patients}

    prefixes = list(range(10, 100)) if args.tam else list(range(args.dilim * 10, args.dilim * 10 + 10))
    space = len(prefixes) * 10_000_000
    in_slice = sum(1 for t in patients if int(t[:2]) in prefixes)
    print(f"Saldırganın elinde {len(leaked)} SHA-256 özeti var. {args.cekirdek} çekirdek kullanılıyor.")
    print(f"Taranan uzay: {space:,} geçerli T.C. numarası "
          f"({'tamamı' if args.tam else f'ilk hanesi {args.dilim} olanlar'}); bu dilimde {in_slice} hasta var.\n")

    t0 = time.perf_counter()
    with Pool(args.cekirdek, initializer=_init, initargs=(leaked,)) as pool:
        found = [s for part in pool.imap_unordered(scan_prefix2, prefixes) for s in part]
    elapsed = time.perf_counter() - t0
    rate = space / elapsed
    full_est = 900_000_000 / rate

    print(f"Süre: {elapsed:.1f} sn  ->  hız: {rate / 1e6:.2f} milyon deneme/sn")
    print(f"Geri çevrilen T.C. numarası: {len(found)} / {in_slice}  (örnek: {sorted(found)[:3]})")
    print(f"Tüm uzay (900 milyon) için tahmini süre bu bilgisayarda: {full_est:.0f} sn ({full_est / 60:.1f} dk)")
    gpu_rate = 20e9   # Yaklaşık: tek bir güncel oyun ekran kartında hashcat SHA-256 hızı (ölçülmedi)
    print(f"Tahmin, tek bir güncel ekran kartıyla (~20 milyar/sn, hashcat): {900e6 / gpu_rate:.2f} sn")

    # Aynı saldırı HMAC'e karşı: saldırgan anahtarı bilmiyor, kendi tahmin ettiği
    # anahtarla deniyor. Doğru anahtarı bulma şansı 1 / 2^256.
    real_key = os.urandom(32)
    hmac_leaked = {pseudonym(real_key, t) for t in patients}
    guess_key = os.urandom(32)
    hits = sum(1 for t in patients if pseudonym(guess_key, t) in hmac_leaked)
    print(f"\nHMAC takma adlara karşı aynı saldırı (yanlış anahtarla, hasta listesinin tamamı denenerek): "
          f"{hits} / {len(patients)} eşleşme")
    print("Anahtarı bulmak için 2^256 olasılık denenmeli: pratikte imkânsız. "
          "Ama anahtar ÇALINIRSA saldırı yine 900 milyon denemeye iner (bu yüzden gelecek çalışma: eşikli OPRF).")

    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "kaba_kuvvet.json").write_text(json.dumps({
        "cores": args.cekirdek, "space_scanned": space, "seconds": round(elapsed, 2),
        "rate_per_sec": round(rate), "recovered": len(found), "patients_in_slice": in_slice,
        "full_space_estimate_sec": round(full_est, 1), "gpu_estimate_sec": round(900e6 / gpu_rate, 3),
        "hmac_hits_without_key": hits}, indent=2), encoding="utf-8")
    print(f"\nSonuç: {RESULTS / 'kaba_kuvvet.json'}")


if __name__ == "__main__":
    main()
