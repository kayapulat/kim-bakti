"""
KimBaktı - Adım 3: Merkle ağacı (RFC 9162 / Certificate Transparency)

Bu dosya defterin matematiğidir. Web sertifikalarını koruyan "Sertifika
Şeffaflığı" sistemiyle aynı yöntemi kullanırız (RFC 9162, eski adı RFC 6962).

Üç temel kavram:

  1. KÖK (root): Defterdeki TÜM kayıtların 32 baytlık özeti. Tek bir harf
     değişse kök tamamen değişir. Kökü saklamak = tüm defteri "mühürlemek".

  2. DAHİL ETME KANITI (inclusion proof): "Şu kayıt, bu kökün içinde var"
     kanıtı. Vatandaş, defterin tamamını indirmeden kendi kaydının deftere
     gerçekten yazıldığını bununla doğrular. Boyutu log2(n) kadar hash'tir.

  3. TUTARLILIK KANITI (consistency proof): "Yeni defter, eski defterin
     üzerine SADECE EKLEME yapılarak oluştu" kanıtı. Tanıklar bununla,
     eski kayıtların silinmediğini ya da değiştirilmediğini doğrular.

Neden hash'lerin başına 0x00 ve 0x01 ekliyoruz?
  Yaprak (kayıt) hash'i ile iç düğüm hash'i karışmasın diye. Yoksa bir
  saldırgan iki hash'i birleştirip onu "kayıt" gibi gösterebilirdi
  (ikinci ön-görüntü saldırısı). RFC 9162 bu ayrımı zorunlu kılar.
"""

import hashlib
from typing import Callable, List

EMPTY_ROOT = hashlib.sha256(b"").digest()


def leaf_hash(data: bytes) -> bytes:
    """Bir kaydın yaprak hash'i: SHA-256(0x00 || kayıt)."""
    return hashlib.sha256(b"\x00" + data).digest()


def node_hash(left: bytes, right: bytes) -> bytes:
    """İki alt ağacın birleşimi: SHA-256(0x01 || sol || sağ)."""
    return hashlib.sha256(b"\x01" + left + right).digest()


def _split(n: int) -> int:
    """n'den küçük en büyük 2'nin kuvveti (n > 1 için). Ağaç buradan bölünür."""
    k = 1
    while k << 1 < n:
        k <<= 1
    return k


class MerkleTree:
    """Yaprak hash'lerinin listesi üzerinde kök ve kanıt hesaplar.

    Alt ağaç hash'leri önbellekte tutulur; aynı alt ağaç iki kez hesaplanmaz.
    Defter sadece büyüdüğü için önceden hesaplanmış bir alt ağaç asla değişmez.
    """

    def __init__(self, leaves: List[bytes] = None):
        self.leaves: List[bytes] = list(leaves or [])
        self._cache = {}

    def append_leaf(self, h: bytes) -> int:
        self.leaves.append(h)
        return len(self.leaves) - 1

    # --- Kök -------------------------------------------------------------
    def _mth(self, start: int, end: int) -> bytes:
        """leaves[start:end] aralığının Merkle Tree Hash'i (RFC 9162, 2.1.1)."""
        n = end - start
        if n == 0:
            return EMPTY_ROOT
        if n == 1:
            return self.leaves[start]
        key = (start, end)
        if key not in self._cache:
            k = _split(n)
            self._cache[key] = node_hash(self._mth(start, start + k), self._mth(start + k, end))
        return self._cache[key]

    def root(self, size: int = None) -> bytes:
        """İlk `size` kaydın kökü. size verilmezse tüm defterin kökü."""
        size = len(self.leaves) if size is None else size
        if not 0 <= size <= len(self.leaves):
            raise ValueError("geçersiz boyut")
        return self._mth(0, size)

    # --- Dahil etme kanıtı ----------------------------------------------
    def inclusion_proof(self, index: int, size: int = None) -> List[bytes]:
        """`index` numaralı kaydın, ilk `size` kaydın kökünde olduğunun kanıtı."""
        size = len(self.leaves) if size is None else size
        if not 0 <= index < size <= len(self.leaves):
            raise ValueError("geçersiz indeks veya boyut")
        return self._path(index, 0, size)

    def _path(self, m: int, start: int, end: int) -> List[bytes]:
        n = end - start
        if n == 1:
            return []
        k = _split(n)
        if m < k:
            return self._path(m, start, start + k) + [self._mth(start + k, end)]
        return self._path(m - k, start + k, end) + [self._mth(start, start + k)]

    # --- Tutarlılık kanıtı ----------------------------------------------
    def consistency_proof(self, old_size: int, new_size: int = None) -> List[bytes]:
        """Boyutu old_size olan eski defterin, new_size olan defterin başlangıcı
        olduğunun (yani arada hiçbir şeyin silinmediğinin) kanıtı."""
        new_size = len(self.leaves) if new_size is None else new_size
        if not 0 < old_size <= new_size <= len(self.leaves):
            raise ValueError("geçersiz boyutlar")
        if old_size == new_size:
            return []
        return self._subproof(old_size, 0, new_size, True)

    def _subproof(self, m: int, start: int, end: int, complete: bool) -> List[bytes]:
        n = end - start
        if m == n:
            return [] if complete else [self._mth(start, end)]
        k = _split(n)
        if m <= k:
            return self._subproof(m, start, start + k, complete) + [self._mth(start + k, end)]
        return self._subproof(m - k, start + k, end, False) + [self._mth(start, start + k)]


# ---------------------------------------------------------------------------
# Doğrulama: defteri tutana güvenmeden, sadece kanıtla kontrol
# (Vatandaş sayfası ve tanıklar bu iki fonksiyonu kullanır.)
# ---------------------------------------------------------------------------
def verify_inclusion(leaf: bytes, index: int, size: int,
                     proof: List[bytes], root: bytes) -> bool:
    """RFC 9162, 2.1.3.2. `leaf` yaprak hash'idir (leaf_hash ile hesaplanmış)."""
    if not 0 <= index < size:
        return False
    fn, sn, r = index, size - 1, leaf
    for p in proof:
        if sn == 0:
            return False
        if fn & 1 or fn == sn:
            r = node_hash(p, r)
            while not fn & 1 and fn != 0:
                fn >>= 1
                sn >>= 1
        else:
            r = node_hash(r, p)
        fn >>= 1
        sn >>= 1
    return sn == 0 and r == root


def verify_consistency(old_size: int, new_size: int, old_root: bytes,
                       new_root: bytes, proof: List[bytes]) -> bool:
    """RFC 9162, 2.1.4.2. Eski kök ile yeni kök arasında sadece ekleme mi var?"""
    if old_size == new_size:
        return not proof and old_root == new_root
    if not 0 < old_size < new_size or not proof:
        return False
    # Eski boyut 2'nin tam kuvvetiyse eski kök kanıtın ilk elemanı sayılır
    if old_size & (old_size - 1) == 0:
        proof = [old_root] + list(proof)
    fn, sn = old_size - 1, new_size - 1
    while fn & 1:
        fn >>= 1
        sn >>= 1
    fr = sr = proof[0]
    for c in proof[1:]:
        if sn == 0:
            return False
        if fn & 1 or fn == sn:
            fr = node_hash(c, fr)
            sr = node_hash(c, sr)
            while not fn & 1 and fn != 0:
                fn >>= 1
                sn >>= 1
        else:
            sr = node_hash(sr, c)
        fn >>= 1
        sn >>= 1
    return sn == 0 and fr == old_root and sr == new_root
