"""Penyimpanan kunci publik ke berkas JSON, agar citra tetap dapat diverifikasi setelah app.py dijalankan ulang.

Masalah sebelumnya: pasangan kunci hanya ada di memori sesi (app.py: _SESI). Saat app.py dihentikan,
kunci publik ikut hilang, sehingga citra yang ditandatangani sebelumnya dinyatakan TIDAK VALID
walaupun citranya tidak berubah.

Yang disimpan HANYA KUNCI PUBLIK. Kunci privat tetap di memori sesi dan hilang saat sesi berakhir,
sehingga tidak pernah tertulis ke disk. Kunci publik memang boleh diketahui siapa pun; yang perlu
dijaga hanyalah agar berkas ini tidak diubah orang lain (diasumsikan hanya server yang dapat menulisnya).

Isi berkas (data/kunci_publik.json):
{
  "versi": 1,
  "kunci": [
    {"id": "3fa9c1e07b2d4e55",                 sidik jari kedua kunci publik, mencegah catatan ganda
     "kombinasi": "ECDSA-P256+ML-DSA-44",      kode kombinasi, sama dengan yang tercatat di paket
     "kurva": "P-256",                         kurva ECDSA
     "ecdsa_publik": "BHk3...",                titik X9.62 tak termampatkan (65 byte), Base64
     "pqc_publik": "x9Qa...",                  kunci publik liboqs, Base64
     "dibuat": "2026-12-07T16:20:05",          waktu kunci dibuat
     "sumber": "sign"}                         "sign" (halaman Sign Image) atau "batch" (Batch Test)
  ]
}

Satu kombinasi dapat memiliki beberapa kunci publik (satu per sesi atau per Batch Test). Saat verifikasi,
semua kunci dicoba lewat proses.verifikasi_dengan_beberapa_kunci(); aturan AND tetap berlaku per pasangan kunci.

Modul ini hanya dipakai simulator. Skrip uji_fungsional.py dan uji_kinerja.py tidak memakainya,
sehingga data pengujian Bab IV tidak terpengaruh.
"""

import base64  # mengubah byte menjadi teks agar bisa disimpan di JSON
import hashlib  # sidik jari kunci
import json  # membaca dan menulis berkas JSON
import os  # menulis berkas secara atomik
import shutil  # menyalin berkas rusak ke cadangan
import sys  # menulis peringatan ke terminal
import threading  # mencegah dua penulisan bersamaan
import time  # waktu kunci dibuat
from pathlib import Path  # mengolah path berkas

from cryptography.hazmat.primitives import serialization  # mengubah kunci publik ECDSA ke byte
from cryptography.hazmat.primitives.asymmetric import ec  # memuat kembali kunci publik ECDSA

from core import hybrid  # nama kurva dan kelas kurva ECDSA
from core.kombinasi import KOMBINASI  # daftar kombinasi yang dikenal

VERSI_BERKAS = 1  # versi format berkas JSON
# Letak berkas: folder data/ di samping app.py. Dapat diganti lewat variabel lingkungan KUNCI_PUBLIK_JSON.
BERKAS = Path(os.environ.get("KUNCI_PUBLIK_JSON",
                             Path(__file__).resolve().parent.parent / "data" / "kunci_publik.json"))

_kunci_tulis = threading.Lock()  # halaman Sign Image dan Batch Test (thread terpisah) bisa menulis bersamaan


# ---------------------------------------------------------------- kunci <-> teks
def _ecdsa_ke_byte(kunci_ecdsa):  # objek kunci publik ECDSA -> 65 byte
    return kunci_ecdsa.public_bytes(serialization.Encoding.X962,
                                    serialization.PublicFormat.UncompressedPoint)


def _b64(data):  # byte -> teks Base64
    return base64.b64encode(data).decode("ascii")


def _sidik_jari(ecdsa_byte, pqc_byte):  # pengenal pendek untuk satu pasang kunci publik
    return hashlib.sha256(ecdsa_byte + pqc_byte).hexdigest()[:16]


def _ke_catatan(kunci_publik, sumber):  # kunci publik (dict dari hybrid) -> satu catatan JSON
    kombinasi = kunci_publik["kombinasi"]
    ecdsa_byte = _ecdsa_ke_byte(kunci_publik["ecdsa_publik"])
    pqc_byte = bytes(kunci_publik["pqc_publik"])
    return {
        "id": _sidik_jari(ecdsa_byte, pqc_byte),
        "kombinasi": kombinasi,
        "kurva": hybrid.nama_kurva(kombinasi),
        "ecdsa_publik": _b64(ecdsa_byte),
        "pqc_publik": _b64(pqc_byte),
        "dibuat": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "sumber": sumber,
    }


def _dari_catatan(c):  # satu catatan JSON -> kunci publik dengan bentuk yang sama seperti hybrid.kunci_publik_dari()
    kurva = hybrid.KURVA_ECDSA[c.get("kurva", hybrid.KURVA_BAKU)]()
    return {
        "kombinasi": c["kombinasi"],
        "ecdsa_publik": ec.EllipticCurvePublicKey.from_encoded_point(kurva, base64.b64decode(c["ecdsa_publik"])),
        "pqc_publik": base64.b64decode(c["pqc_publik"]),
    }


# ---------------------------------------------------------------- baca dan tulis berkas
class _BerkasRusak(Exception):  # berkas ada, tetapi isinya tidak dapat dibaca sebagai daftar kunci
    pass


def _baca_berkas_ketat():  # daftar catatan dari JSON; [] bila belum ada; _BerkasRusak bila rusak
    try:
        data = json.loads(BERKAS.read_text(encoding="utf-8"))
        return list(data.get("kunci", []))
    except FileNotFoundError:
        return []
    except (ValueError, OSError, AttributeError, TypeError) as e:
        raise _BerkasRusak(type(e).__name__) from e


def _baca_berkas():  # dipakai saat verifikasi: berkas rusak tidak boleh menghentikan simulator
    try:
        return _baca_berkas_ketat()
    except _BerkasRusak as e:
        # Citra lama akan dinyatakan "kunci publik tidak tersedia", sama seperti bila berkas belum ada.
        print(f"[PERINGATAN] {BERKAS} tidak dapat dibaca ({e}); "
              f"dianggap belum ada kunci publik tersimpan.", file=sys.stderr)
        return []


def _cadangkan_berkas_rusak():  # menyalin berkas rusak sebelum ditimpa, agar kunci lama tidak hilang
    """Menyalin berkas JSON yang rusak ke kunci_publik.json.rusak-<tanggal>-<jam>.

    Mengembalikan path cadangan, atau None bila penyalinan gagal. Nama memakai tanggal dan jam
    agar cadangan yang lebih dulu tidak tertimpa bila berkas rusak lebih dari sekali.
    """
    cadangan = BERKAS.with_name(f"{BERKAS.name}.rusak-{time.strftime('%Y%m%d-%H%M%S')}")
    n = 1
    while cadangan.exists():  # dua kali rusak dalam detik yang sama
        cadangan = BERKAS.with_name(f"{BERKAS.name}.rusak-{time.strftime('%Y%m%d-%H%M%S')}-{n}")
        n += 1
    try:
        shutil.copy2(BERKAS, cadangan)
    except OSError:
        return None
    return cadangan


def _tulis_berkas(catatan):  # menulis secara atomik: tulis ke berkas sementara, lalu ganti
    BERKAS.parent.mkdir(parents=True, exist_ok=True)
    sementara = BERKAS.with_suffix(BERKAS.suffix + ".tmp")
    sementara.write_text(json.dumps({"versi": VERSI_BERKAS, "kunci": catatan}, indent=2), encoding="utf-8")
    os.replace(sementara, BERKAS)


# ---------------------------------------------------------------- dipakai proses.py
def simpan(kunci, sumber="sign"):
    """Menambahkan kunci publik ke berkas JSON. `kunci` boleh pasangan kunci lengkap atau kunci publik saja;
    kunci privat tidak pernah ikut ditulis. Kunci yang sudah tercatat (id sama) tidak ditambahkan lagi."""
    kunci_publik = hybrid.kunci_publik_dari(kunci)  # buang kunci privat
    baru = _ke_catatan(kunci_publik, sumber)
    with _kunci_tulis:
        try:
            catatan = _baca_berkas_ketat()
        except _BerkasRusak as e:
            # Sebelum berkas rusak ditimpa dengan berkas baru, isinya disalin dulu. Tanpa langkah ini
            # semua kunci lama hilang dan citra yang pernah ditandatangani menjadi TIDAK VALID.
            cadangan = _cadangkan_berkas_rusak()
            if cadangan is None:  # gagal disalin: jangan timpa, kunci baru tidak dicatat
                print(f"[PERINGATAN] {BERKAS} rusak ({e}) dan tidak dapat dicadangkan; "
                      f"kunci publik baru tidak dicatat.", file=sys.stderr)
                return baru["id"]
            print(f"[PERINGATAN] {BERKAS} rusak ({e}); isinya disalin ke {cadangan.name}, "
                  f"lalu dibuat berkas baru.", file=sys.stderr)
            catatan = []
        if any(c.get("id") == baru["id"] for c in catatan):
            return baru["id"]
        catatan.append(baru)
        _tulis_berkas(catatan)
    return baru["id"]


def muat_semua():
    """Semua kunci publik tersimpan, sebagai daftar sumber kunci [{kombinasi: kunci_publik}, ...].

    Urutan dari yang terbaru. Bentuk ini sama dengan argumen proses.verifikasi_dengan_beberapa_kunci().
    Catatan yang kombinasinya tidak dikenal atau isinya rusak dilewati.
    """
    hasil = []
    for c in reversed(_baca_berkas()):
        if c.get("kombinasi") not in KOMBINASI:
            continue
        try:
            kp = _dari_catatan(c)
        except (KeyError, ValueError, TypeError):
            continue
        hasil.append({kp["kombinasi"]: kp})
    return hasil


def ada():
    """True bila berkas memuat sedikitnya satu kunci publik."""
    return bool(_baca_berkas())