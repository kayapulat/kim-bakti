"""
KimBaktı - Adım 7: Takma ad (pseudonym) servisi

Sorun: Defter herkese açık doğrulanabilir olmalı, ama içine T.C. kimlik
numarası yazarsak "Ayşe Hanım'ın dosyasına bakıldı" bilgisi herkese açılır.

İlk akla gelen çözüm, numarayı SHA-256 ile özetlemek, YETMEZ:
  Geçerli T.C. numarası sadece 900 milyon tane (son iki hane kontrol hanesi).
  Bir dizüstü bilgisayar bunların hepsinin SHA-256'sını birkaç dakikada
  hesaplar ve özeti geri numaraya çevirir (sözlük / kaba kuvvet saldırısı).
  Bunu Adım 9'da ölçeceğiz.

Bizim çözümümüz: ANAHTARLI özet (HMAC-SHA256).
  takma_ad = HMAC(gizli_anahtar, tckn)
  Gizli anahtarı bilmeyen biri 900 milyon numaranın hepsini denese bile
  hangisinin doğru olduğunu anlayamaz; çünkü her deneme için anahtar gerekir.
  Aynı kişi her zaman aynı takma adı alır: vatandaş kendi kayıtlarını bulabilir.

Anahtarı kim tutar? Gerçek hayatta defterden ve hastaneden BAĞIMSIZ bir
kimlik servisi (ör. e-Devlet). Prototipte ağ geçidi, denetçi ve vatandaş
sayfası aynı anahtar dosyasını kullanır (keys/pseudonym.key).
Gelecek çalışma: anahtarı tek bir kurumun elinde tutmamak için eşikli
OPRF (birkaç kurumun birlikte, kimse tek başına bilmeden hesaplaması).
"""

import hashlib
import hmac
import os
import secrets
from pathlib import Path

PSEUDO_KEY = os.environ.get("KIMBAKTI_PSEUDO_KEY", "keys/pseudonym.key")


def load_or_create_secret(path=PSEUDO_KEY) -> bytes:
    """32 baytlık gizli anahtar. Yoksa üretip kaydeder."""
    path = Path(path)
    if path.exists():
        return bytes.fromhex(path.read_text().strip())
    path.parent.mkdir(parents=True, exist_ok=True)
    key = secrets.token_bytes(32)
    path.write_text(key.hex())
    return key


def pseudonym(secret: bytes, tckn: str) -> str:
    """T.C. numarasının anahtarlı takma adı (128 bit, 32 onaltılık hane)."""
    return "P" + hmac.new(secret, tckn.encode(), hashlib.sha256).hexdigest()[:32]


def naive_hash(tckn: str) -> str:
    """KARŞILAŞTIRMA İÇİN: anahtarsız özet. Kırılabildiğini Adım 9'da gösteriyoruz."""
    return hashlib.sha256(tckn.encode()).hexdigest()
