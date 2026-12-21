"""
KimBaktı - Dijital imza yardımcıları (Ed25519)

Ed25519, bir anahtar çifti kullanan modern bir imza algoritmasıdır:
  - Gizli anahtar (signing key): sadece sahibinde durur, imza atar.
  - Açık anahtar (verify key): herkese verilir, imzayı doğrular.
Bir imzayı sahte üretmek, gizli anahtar olmadan pratikte imkânsızdır.

Defter sunucusu "kaydettim" fişlerini ve kontrol noktalarını bununla imzalar.
Adım 5'teki tanıklar da aynı yöntemi kullanacak.
"""

import json
from pathlib import Path

from nacl.exceptions import BadSignatureError
from nacl.signing import SigningKey, VerifyKey


def canonical(obj: dict) -> bytes:
    """İmzalanacak veriyi her seferinde AYNI baytlara çevirir.
    (Anahtar sırası farklı olursa imza da farklı olurdu.)"""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def load_or_create_key(path) -> SigningKey:
    """Anahtar dosyası varsa yükler, yoksa yeni anahtar üretip kaydeder."""
    path = Path(path)
    if path.exists():
        return SigningKey(bytes.fromhex(path.read_text().strip()))
    path.parent.mkdir(parents=True, exist_ok=True)
    key = SigningKey.generate()
    path.write_text(key.encode().hex())
    return key


def sign(key: SigningKey, obj: dict) -> str:
    return key.sign(canonical(obj)).signature.hex()


def verify(public_key_hex: str, obj: dict, signature_hex: str) -> bool:
    try:
        VerifyKey(bytes.fromhex(public_key_hex)).verify(
            canonical(obj), bytes.fromhex(signature_hex))
        return True
    except (BadSignatureError, ValueError):
        return False
