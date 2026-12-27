"""
KimBaktı - Adım 5: Tanık (witness)

Tanık, defteri tutan kurumdan BAĞIMSIZ bir kurumdur (örneğin bir üniversite,
baro ya da KVKK). Görevi tek bir sözü kontrol etmek:

    "Defter sadece büyür. Daha önce gördüğüm hiçbir kayıt silinmedi,
     değiştirilmedi."

Tanık her seferinde defterin imzalı kontrol noktasını (boyut + kök) alır:
  1. İmza gerçekten defterin mi?
  2. Defter KÜÇÜLMÜŞ mü? (geri alma / rollback)          -> reddet
  3. Aynı boyutta farklı kök mü? (geçmiş yeniden yazılmış) -> reddet
  4. Büyümüşse: eski kökümden yeni köke TUTARLILIK KANITI geçerli mi?
     Geçerli değilse aradaki bir kayıt silinmiş/değiştirilmiş demektir -> reddet
  5. Hepsi tamamsa kontrol noktasını kendi anahtarıyla EŞ İMZALAR ve
     yeni kökü hatırlar.

Bu dosya tanığın "beyni"dir; ağ kodu witness/server.py'dedir.
"""

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, List

from ledger.merkle import verify_consistency
from ledger.signing import load_or_create_key, sign, verify


class WitnessError(Exception):
    """Tanığın imzalamayı reddettiği durum. `reason` sebebi taşır."""

    def __init__(self, reason: str, detail: str = ""):
        super().__init__(f"{reason}: {detail}")
        self.reason = reason


def checkpoint_body(cp: dict) -> dict:
    return {"size": cp["size"], "root": cp["root"], "timestamp": cp["timestamp"]}


def cosignature_body(cosig: dict) -> dict:
    return {"witness": cosig["witness"], "size": cosig["size"],
            "root": cosig["root"], "timestamp": cosig["timestamp"]}


class Witness:
    def __init__(self, name: str, key_path, state_path, log_public_key: str):
        self.name = name
        self.key = load_or_create_key(key_path)
        self.public_key = self.key.verify_key.encode().hex()
        self.state_path = Path(state_path)
        self.log_public_key = log_public_key
        # Tanığın hafızası: en son eş imzaladığı boyut ve kök
        self.state = (json.loads(self.state_path.read_text())
                      if self.state_path.exists() else None)

    def _save(self):
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(json.dumps(self.state))

    def cosign(self, checkpoint: dict, get_consistency_proof: Callable[[int, int], List[str]]) -> dict:
        """Yeni kontrol noktasını kontrol eder; uygunsa eş imza döndürür.

        get_consistency_proof(eski_boyut, yeni_boyut): kanıtı defterden ister.
        """
        if not verify(self.log_public_key, checkpoint_body(checkpoint), checkpoint["signature"]):
            raise WitnessError("bad_signature", "kontrol noktası defterin imzasını taşımıyor")

        size, root = checkpoint["size"], checkpoint["root"]
        if self.state is not None:
            old_size, old_root = self.state["size"], self.state["root"]
            if size < old_size:
                raise WitnessError("rollback", f"defter küçülmüş: {old_size} -> {size}")
            if size == old_size and root != old_root:
                raise WitnessError("inconsistent", "aynı boyutta farklı kök: geçmiş değişmiş")
            if size > old_size and old_size > 0:
                proof = [bytes.fromhex(h) for h in get_consistency_proof(old_size, size)]
                if not verify_consistency(old_size, size, bytes.fromhex(old_root),
                                          bytes.fromhex(root), proof):
                    raise WitnessError("inconsistent",
                                       f"{old_size} kayıtlık eski defter yeni defterin başlangıcı değil")

        cosig = {"witness": self.name, "size": size, "root": root,
                 "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        cosig["signature"] = sign(self.key, cosig)
        # Son eş imza da diske yazılır: tanık yeniden başlatılsa bile kaybolmaz
        self.state = {"size": size, "root": root, "cosignature": cosig}
        self._save()
        return cosig

    @property
    def latest_cosignature(self):
        return (self.state or {}).get("cosignature")


# ---------------------------------------------------------------------------
# İstemci tarafı: bir kontrol noktasına ne zaman güvenilir?
# ---------------------------------------------------------------------------
def is_witnessed(size: int, root: str, cosignatures: List[dict],
                 witness_keys: Dict[str, str], quorum: int) -> bool:
    """Aynı (boyut, kök) için en az `quorum` FARKLI tanığın geçerli imzası var mı?

    Vatandaş sayfası ve denetçiler bir kontrol noktasına ancak bu fonksiyon
    True dönerse güvenir. Böylece defter herkese farklı bir defter gösterse
    (split-view) bile, tanıkların çoğunluğunu kandıramadığı sürece kabul edilmez.
    """
    valid = set()
    for c in cosignatures:
        name = c.get("witness")
        if (name in witness_keys and c.get("size") == size and c.get("root") == root
                and verify(witness_keys[name], cosignature_body(c), c.get("signature", ""))):
            valid.add(name)
    return len(valid) >= quorum
