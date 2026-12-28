"""
KimBaktı - Adım 9: Bütün deney sonuçlarını tek bir Markdown özetinde toplar.

Önce deneyleri çalıştırın (her biri experiments/results/ altına JSON yazar):
    python experiments/exp_tamper.py
    python experiments/exp_bruteforce.py
    python experiments/exp_latency.py
    python detect/run.py --degerlendir
    (contracts klasöründe)  npx hardhat run scripts/gas-report.js --network sepolia
Sonra:
    python experiments/summary.py      ->  experiments/results/OZET.md
"""

import json
import platform
from datetime import date
from pathlib import Path

R = Path(__file__).resolve().parent / "results"


def load(name):
    p = R / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def main():
    out = [f"# KimBaktı deney sonuçları\n", f"Tarih: {date.today().isoformat()} · Makine: {platform.platform()}, "
           f"{platform.processor() or platform.machine()}\n"]

    t = load("kurcalama.json")
    if t:
        out += ["## 1. Kurcalama tespiti (merkezi tablo ve KimBaktı)\n",
                "| Senaryo | Boyut | Merkezi tablo | KimBaktı (3 tanık) | Tanık cevapları |", "|---|---|---|---|---|"]
        for s in t["tamper"]:
            ok = "kabul (doğru)" if s["scenario"] == "S4" else None
            c = ok or ("TESPİT" if s["central_detected"] else "fark edilmedi")
            k = ("yanlış alarm" if s["kimbakti_detected"] else "kabul (doğru)") if ok else \
                ("TESPİT" if s["kimbakti_detected"] else "fark edilmedi")
            out.append(f"| {s['scenario']} {s['name']} | {s['size_before']} → {s['size_after']} | {c} | {k} | "
                       f"{', '.join(s['witness_answers'])} |")
        out += ["", "### Kanıt boyutu ve doğrulama süresi\n",
                "| Defter boyutu | Dahil etme kanıtı | Doğrulama | Tutarlılık kanıtı | Doğrulama |", "|---|---|---|---|---|"]
        for p in t["proofs"]:
            out.append(f"| {p['size']:,} | {p['inclusion_hashes']} hash ({p['inclusion_hashes'] * 32 / 1024:.2f} KB) | "
                       f"{p['inclusion_verify_us']:.0f} µs | {p['consistency_hashes']} hash "
                       f"({p['consistency_hashes'] * 32 / 1024:.2f} KB) | {p['consistency_verify_us']:.0f} µs |")
        out.append("")

    b = load("kaba_kuvvet.json")
    if b:
        out += ["## 2. Takma ad güvenliği (kaba kuvvet)\n", "| Ölçüm | Değer |", "|---|---|",
                f"| Taranan uzay | {b['space_scanned']:,} geçerli T.C. no ({b['cores']} çekirdek) |",
                f"| Süre / hız | {b['seconds']} sn / {b['rate_per_sec'] / 1e6:.2f} milyon deneme/sn |",
                f"| Düz SHA-256'dan geri çevrilen | {b['recovered']} / {b['patients_in_slice']} hasta |",
                f"| 900 milyonun tamamı (bu makine) | ~{b['full_space_estimate_sec'] / 60:.1f} dakika |",
                f"| 900 milyonun tamamı (tek ekran kartı, tahmin) | ~{b['gpu_estimate_sec']} sn |",
                f"| HMAC takma ad, anahtarsız | {b['hmac_hits_without_key']} eşleşme (anahtar uzayı 2^256) |", ""]

    l = load("gecikme.json")
    if l:
        out += ["## 3. \"Önce kayıt\" kuralının maliyeti\n", "| | Ortalama | Medyan | p95 |", "|---|---|---|---|",
                f"| Temel (deftersiz) | {l['baseline_ms']['mean']} ms | {l['baseline_ms']['median']} ms | {l['baseline_ms']['p95']} ms |",
                f"| KimBaktı | {l['kimbakti_ms']['mean']} ms | {l['kimbakti_ms']['median']} ms | {l['kimbakti_ms']['p95']} ms |",
                "", f"Erişim başına ek maliyet (medyan): **{l['overhead_median_ms']} ms** ({l['n']} erişim, tek süreç). "
                f"Parçalar: deftere ekleme {l['parts_ms']['ledger_append']['median']} ms, imza "
                f"{l['parts_ms']['sign']['median']} ms, doğrulama {l['parts_ms']['verify']['median']} ms.", ""]

    d = load("tespit.json")
    if d:
        names = {"bulk": "Toplu çekme", "credential": "Şifre paylaşımı", "curiosity": "Merak", "legit": "Meşru"}
        out += ["## 4. Kural tabanlı şüpheli erişim tespiti\n", "| Tür | Kayıt | İşaretlenen | Oran |", "|---|---|---|---|"]
        for k in ["bulk", "credential", "curiosity", "legit"]:
            if k in d["by_label"]:
                v = d["by_label"][k]
                out.append(f"| {names[k]} | {v['total']} | {v['flagged']} | {v['flagged'] / max(v['total'], 1):.1%} |")
        out += ["", f"Yakalama (recall): **{d['recall']:.1%}** · Doğruluk (precision): **{d['precision']:.1%}** · "
                f"Yanlış alarm: {d['false_positives']} / {d['legit_total']}. Not: veri sentetik ve kurallar senaryolar "
                f"bilinerek yazıldı; gerçek hastanede oranlar daha düşük olur.", ""]

    for net in ["sepolia", "localhost"]:
        g = load(f"gas_{net}.json")
        if not g:
            continue
        gwei = g["measured_gas_price_gwei"]
        eth = lambda gas, p: gas * p / 1e9
        out += [f"## 5. Blokzincir maliyeti ({net})\n", "| İşlem | Gas |", "|---|---|",
                f"| Sözleşme yükleme (bir kez) | {g['deploy_gas']} |",
                f"| Onay, çapalamayan (ortalama) | {g['attest_plain_gas']} |",
                f"| Onay, çapalayan (ortalama) | {g['attest_anchoring_gas']} |",
                f"| **Bir çapa (3 tanık)** | **{g['per_anchor_gas']}** |", "",
                f"Ölçülen gas fiyatı {gwei:.3f} gwei ile bir çapa {eth(g['per_anchor_gas'], gwei):.6f} ETH; "
                f"1 gwei ile {eth(g['per_anchor_gas'], 1):.6f} ETH, 10 gwei ile {eth(g['per_anchor_gas'], 10):.6f} ETH. "
                f"İncelenen işlem: {g['attest_txs']}, çapa: {g['anchors']}. Maliyet kayıt sayısından bağımsız.", ""]
        break

    (R / "OZET.md").write_text("\n".join(out), encoding="utf-8")
    print("\n".join(out))
    print(f"\nYazıldı: {R / 'OZET.md'}")


if __name__ == "__main__":
    main()
