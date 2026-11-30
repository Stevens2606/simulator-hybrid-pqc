# Pengolahan citra: membaca piksel, menghitung hash, serta menanam dan membaca
# paket tanda tangan di metadata berkas JPEG.
#
# Citra tetap berformat JPEG dan keluaran simulator hanya SATU berkas. Paket tanda
# tangan berupa STRUKTUR BINER (bukan teks/JSON) yang ditanam ke byte berkas JPEG
# asli sebagai satu segmen aplikasi APP15. Data gambarnya tidak didekode ulang dan
# tidak dikompres ulang, sehingga nilai piksel tetap sama persis.
#
# Susunan berkas JPEG bertanda tangan:
#   FFD8 (awal) | segmen APPn bawaan (JFIF/EXIF, bila ada) | segmen APP15 "HybridSignature"
#   | tabel, info ukuran, data gambar (tidak berubah) | FFD9 (akhir)
#
# Isi segmen APP15 (semua bilangan big-endian):
#   "HybridSignature\0" (16 byte, penanda)
#   versi            1 byte
#   panjang nama     1 byte    | nama kombinasi (UTF-8)
#   panjang sigma1   2 byte    | tanda tangan ECDSA (DER)
#   panjang sigma2   4 byte    | tanda tangan pasca-kuantum
#
# Satu segmen JPEG memuat paling banyak 65.533 byte isi. Paket biner terbesar
# (SLH-DSA-256f, tanda tangan 49.856 byte) masih muat dalam satu segmen, sehingga
# ke-17 kombinasi memakai mekanisme yang sama.

import hashlib
import io
import struct
from pathlib import Path

from PIL import Image

KUNCI_METADATA = "HybridSignature"
VERSI_PAKET = 2                                       # versi 1 = format JSON lama (tidak dipakai)

PENANDA_SEGMEN = 0xEF                                 # APP15 (marker FFEF)
ID_SEGMEN = KUNCI_METADATA.encode("ascii") + b"\x00"  # 16 byte di awal isi segmen
MAKS_ISI_SEGMEN = 65535 - 2                           # 65.533 byte (2 byte dipakai kolom panjang)
MAKS_PAKET = MAKS_ISI_SEGMEN - len(ID_SEGMEN)         # ruang untuk paket biner


# ---------------------------------------------------------------- membuka citra & hash
def buka_citra(sumber):
    """Membuka citra dari path file, bytes, atau objek Image, lalu memuat nilai pikselnya.

    Byte berkas aslinya disimpan di atribut `berkas_jpeg`, supaya paket bisa dibaca dan
    ditanam langsung ke byte berkas tanpa mengompres ulang gambar.
    """
    if isinstance(sumber, Image.Image):          # sudah berupa citra (mis. hasil manipulasi piksel)
        return sumber
    if isinstance(sumber, (bytes, bytearray)):
        data = bytes(sumber)
    else:
        data = Path(sumber).read_bytes()
    img = Image.open(io.BytesIO(data))
    img.load()
    img.berkas_jpeg = data
    return img


def hitung_hash(img):
    """SHA-256 dari lebar, tinggi, dan nilai piksel citra (hasilnya 32 byte)."""
    lebar, tinggi = img.size
    h = hashlib.sha256()
    h.update(lebar.to_bytes(4, "big"))
    h.update(tinggi.to_bytes(4, "big"))
    h.update(img.tobytes())
    return h.digest()


# ---------------------------------------------------------------- paket biner
def buat_paket(kombinasi, sig_ecdsa, sig_pqc):
    """Menyusun nama kombinasi dan dua tanda tangan menjadi satu paket biner (bytes)."""
    nama = kombinasi.encode("utf-8")
    if len(nama) > 255:
        raise ValueError("Nama kombinasi terlalu panjang")
    if len(sig_ecdsa) > 0xFFFF:
        raise ValueError("Tanda tangan ECDSA terlalu panjang")
    return (struct.pack(">BB", VERSI_PAKET, len(nama)) + nama
            + struct.pack(">H", len(sig_ecdsa)) + sig_ecdsa
            + struct.pack(">I", len(sig_pqc)) + sig_pqc)


def urai_paket(paket):
    """Memecah paket biner menjadi (kombinasi, sig_ecdsa, sig_pqc).

    Melempar ValueError kalau paket rusak, terpotong, atau versinya tidak dikenal
    (dianggap paket tidak lengkap, kondisi 1b).
    """
    try:
        versi, n_nama = struct.unpack_from(">BB", paket, 0)
        if versi != VERSI_PAKET:
            raise ValueError(f"Versi paket tidak dikenal: {versi}")
        i = 2
        kombinasi = paket[i:i + n_nama].decode("utf-8")
        i += n_nama
        (n_e,) = struct.unpack_from(">H", paket, i)
        i += 2
        sig_ecdsa = paket[i:i + n_e]
        i += n_e
        (n_p,) = struct.unpack_from(">I", paket, i)
        i += 4
        sig_pqc = paket[i:i + n_p]
        i += n_p
    except (struct.error, UnicodeDecodeError) as e:
        raise ValueError(f"Paket rusak: {e}") from e
    if not kombinasi or len(sig_ecdsa) != n_e or len(sig_pqc) != n_p or i != len(paket) or n_e == 0 or n_p == 0:
        raise ValueError("Paket tidak lengkap")
    return kombinasi, bytes(sig_ecdsa), bytes(sig_pqc)


# ---------------------------------------------------------------- segmen JPEG
def _pecah_segmen_awal(data):
    """Memecah bagian awal berkas JPEG menjadi: segmen APPn/COM di depan, dan sisa berkas.

    Mengembalikan (daftar_segmen, posisi_sisa). Setiap segmen berupa tuple (penanda, isi).
    Pembacaan berhenti di segmen pertama yang bukan APPn/COM (mis. tabel kuantisasi),
    karena paket selalu ditanam di bagian depan ini.
    """
    if len(data) < 4 or data[:2] != b"\xff\xd8":
        raise ValueError("Bukan berkas JPEG")
    segmen, i = [], 2
    while i + 4 <= len(data):
        if data[i] != 0xFF:
            raise ValueError("Struktur JPEG tidak dikenali")
        while data[i + 1] == 0xFF:                 # byte pengisi FF yang boleh berulang
            i += 1
        penanda = data[i + 1]
        if not (0xE0 <= penanda <= 0xEF or penanda == 0xFE):
            break
        panjang = struct.unpack(">H", data[i + 2:i + 4])[0]
        if panjang < 2 or i + 2 + panjang > len(data):
            raise ValueError("Panjang segmen JPEG tidak valid")
        segmen.append((penanda, data[i + 4:i + 2 + panjang]))
        i += 2 + panjang
    return segmen, i


def _segmen_kita(penanda, isi):
    return penanda == PENANDA_SEGMEN and isi.startswith(ID_SEGMEN)


def _buat_segmen(penanda, isi):
    return b"\xff" + bytes([penanda]) + struct.pack(">H", len(isi) + 2) + isi


def sisipkan_paket(data_jpeg, paket=None):
    """Mengembalikan byte JPEG baru: segmen paket lama dibuang, lalu paket baru (bila ada) ditanam.

    Data gambar tidak didekode dan tidak dikompres ulang, sehingga piksel tidak berubah.
    paket=None berarti hanya membuang paket (menghasilkan JPEG tanpa tanda tangan).
    """
    segmen, posisi_sisa = _pecah_segmen_awal(data_jpeg)
    bawaan = b"".join(_buat_segmen(p, isi) for p, isi in segmen if not _segmen_kita(p, isi))
    baru = b""
    if paket is not None:
        paket = bytes(paket)
        if len(paket) > MAKS_PAKET:
            raise ValueError(f"Paket {len(paket)} byte melebihi kapasitas satu segmen ({MAKS_PAKET} byte)")
        baru = _buat_segmen(PENANDA_SEGMEN, ID_SEGMEN + paket)
    return b"\xff\xd8" + bawaan + baru + data_jpeg[posisi_sisa:]


def _baca_paket_dari_byte(data):
    """Mengambil paket biner dari segmen APP15 "HybridSignature". None bila tidak ada."""
    try:
        segmen, _ = _pecah_segmen_awal(data)
    except ValueError:
        return None
    for p, isi in segmen:
        if _segmen_kita(p, isi):
            return bytes(isi[len(ID_SEGMEN):])
    return None


# ---------------------------------------------------------------- dipakai modul lain
def simpan_citra(img, paket=None):
    """Menghasilkan byte berkas JPEG dari citra yang dibuka dengan buka_citra(), berisi paket (bila ada).

    Hanya citra yang masih punya byte JPEG aslinya yang bisa disimpan, karena gambar
    tidak boleh dikompres ulang (piksel akan berubah).
    """
    data = getattr(img, "berkas_jpeg", None)
    if data is None:
        raise ValueError("Citra tidak memiliki byte JPEG asli; tidak bisa disimpan tanpa kompres ulang.")
    return sisipkan_paket(data, paket)


def lampirkan_paket(img, paket):
    """Untuk citra hasil manipulasi piksel yang hanya ada di memori (tidak dijadikan berkas).

    Citra hasil manipulasi piksel sengaja TIDAK disimpan ulang sebagai JPEG, karena kompresi
    JPEG akan mengubah piksel lain di luar manipulasi yang diuji. Paket aslinya dilampirkan
    apa adanya, sehingga yang diuji hanya perubahan pikselnya.
    """
    img.paket_terlampir = paket
    return img


def baca_paket(img):
    """Membaca paket tanda tangan dari citra. Hasilnya None kalau tidak ditemukan."""
    if hasattr(img, "paket_terlampir"):
        return img.paket_terlampir
    data = getattr(img, "berkas_jpeg", None)
    return _baca_paket_dari_byte(data) if data is not None else None


def ukuran_tanpa_paket(img):
    """Ukuran berkas JPEG (byte) setelah segmen paket dibuang, sebagai pembanding pertambahan ukuran."""
    return len(simpan_citra(img, None))