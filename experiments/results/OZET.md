# KimBaktı deney sonuçları

Tarih: 2026-12-28 · Makine: Windows-10-10.0.26300-SP0, Intel64 Family 6 Model 141 Stepping 1, GenuineIntel

## 1. Kurcalama tespiti (merkezi tablo ve KimBaktı)

| Senaryo | Boyut | Merkezi tablo | KimBaktı (3 tanık) | Tanık cevapları |
|---|---|---|---|---|
| S1 İzleri sil (300 kayıt) | 9339 → 9039 | fark edilmedi | TESPİT | rollback, rollback, rollback |
| S2 Sil + 400 sahte kayıtla doldur | 9339 → 9439 | fark edilmedi | TESPİT | inconsistent, inconsistent, inconsistent |
| S3 Tek kaydı değiştir | 9339 → 9339 | fark edilmedi | TESPİT | inconsistent, inconsistent, inconsistent |
| S4 Kontrol: dürüst ekleme | 9339 → 9389 | kabul (doğru) | kabul (doğru) | imzaladı, imzaladı, imzaladı |

### Kanıt boyutu ve doğrulama süresi

| Defter boyutu | Dahil etme kanıtı | Doğrulama | Tutarlılık kanıtı | Doğrulama |
|---|---|---|---|---|
| 1,000 | 10 hash (0.31 KB) | 11 µs | 11 hash (0.34 KB) | 15 µs |
| 10,000 | 13.6 hash (0.42 KB) | 17 µs | 15 hash (0.47 KB) | 22 µs |
| 100,000 | 17 hash (0.53 KB) | 21 µs | 18 hash (0.56 KB) | 26 µs |
| 1,000,000 | 20 hash (0.62 KB) | 22 µs | 21 hash (0.66 KB) | 26 µs |

## 2. Takma ad güvenliği (kaba kuvvet)

| Ölçüm | Değer |
|---|---|
| Taranan uzay | 100,000,000 geçerli T.C. no (12 çekirdek) |
| Süre / hız | 51.17 sn / 1.95 milyon deneme/sn |
| Düz SHA-256'dan geri çevrilen | 111 / 111 hasta |
| 900 milyonun tamamı (bu makine) | ~7.7 dakika |
| 900 milyonun tamamı (tek ekran kartı, tahmin) | ~0.045 sn |
| HMAC takma ad, anahtarsız | 0 eşleşme (anahtar uzayı 2^256) |

## 3. "Önce kayıt" kuralının maliyeti

| | Ortalama | Medyan | p95 |
|---|---|---|---|
| Temel (deftersiz) | 4.263 ms | 4.093 ms | 5.373 ms |
| KimBaktı | 20.272 ms | 19.794 ms | 23.985 ms |

Erişim başına ek maliyet (medyan): **15.701 ms** (2000 erişim, tek süreç). Parçalar: deftere ekleme 9.724 ms, imza 0.087 ms, doğrulama 0.103 ms.

## 4. Kural tabanlı şüpheli erişim tespiti

| Tür | Kayıt | İşaretlenen | Oran |
|---|---|---|---|
| Toplu çekme | 300 | 300 | 100.0% |
| Şifre paylaşımı | 15 | 15 | 100.0% |
| Merak | 24 | 22 | 91.7% |
| Meşru | 9000 | 0 | 0.0% |

Yakalama (recall): **99.4%** · Doğruluk (precision): **100.0%** · Yanlış alarm: 0 / 9000. Not: veri sentetik ve kurallar senaryolar bilinerek yazıldı; gerçek hastanede oranlar daha düşük olur.

## 5. Blokzincir maliyeti (sepolia)

| İşlem | Gas |
|---|---|
| Sözleşme yükleme (bir kez) | 4861867 |
| Onay, çapalamayan (ortalama) | 252499 |
| Onay, çapalayan (ortalama) | 588825 |
| **Bir çapa (3 tanık)** | **1093823** |

Ölçülen gas fiyatı 0.134 gwei ile bir çapa 0.000147 ETH; 1 gwei ile 0.001094 ETH, 10 gwei ile 0.010938 ETH. İncelenen işlem: 3, çapa: 1. Maliyet kayıt sayısından bağımsız.
