"""Bangkitkan kunci, tanda tangan, dan verifikasi hybrid (ECDSA + pasca-kuantum).

Ketiga fungsi utama menerima argumen opsional `waktu` (dict).
- Kalau `waktu` diberikan, waktu operasi ECDSA dan pasca-kuantum dicatat
  TERPISAH ke dict itu (dalam milidetik). Ini dipakai oleh uji_kinerja.py.
- Kalau `waktu` tidak diberikan, fungsi bekerja persis seperti versi lama,
  sehingga app.py dan manipulasi.py tidak perlu diubah.

Waktu yang dicatat adalah waktu operasi kriptografi "murni":
- ECDSA : hanya pemanggilan generate_private_key / sign / verify.
- PQC   : hanya pemanggilan generate_keypair / sign / verify. Pembuatan objek
          oqs.Signature (memuat kunci privat ke liboqs) TIDAK ikut dihitung.

Kurva ECDSA dibaca dari kombinasi.py (kolom "ecdsa"). Kalau kolom itu tidak
ada, dipakai P-256. Dengan kombinasi.py yang sekarang, semuanya tetap P-256.
"""

import time

import oqs
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import Prehashed

from core.kombinasi import KOMBINASI

# Pesan M sudah berupa hasil SHA-256 (32 byte, dihitung di citra.hitung_pesan), jadi ECDSA
# diberi tahu bahwa data yang masuk sudah di-hash dan tidak di-hash ulang.
# CATATAN SIDANG: mengapa Prehashed?
# Yang ditandatangani adalah pesan M yang SUDAH berupa SHA-256 (32 byte). Tanpa Prehashed, pustaka
# cryptography akan menghash data sekali lagi sebelum menandatangani. Dengan Prehashed(SHA256), ECDSA
# menandatangani 32 byte M apa adanya, sedangkan algoritma PQC menandatangani byte M yang sama.
# Jadi kedua tanda tangan mengikat nilai yang identik (aturan dual-signature).
ECDSA_ALGO = ec.ECDSA(Prehashed(hashes.SHA256()))

# Pemetaan nama kurva ke kelas kurva di pustaka cryptography. Semua kombinasi memakai P-256 (keputusan
# rancangan: ECDSA tetap sama sebagai lindung nilai masa peralihan, bukan penyeimbang kekuatan).
# P-384 dan P-521 hanya disiapkan sebagai kemungkinan pengembangan; tidak dipakai di penelitian ini.
KURVA_ECDSA = {"P-256": ec.SECP256R1, "P-384": ec.SECP384R1, "P-521": ec.SECP521R1}
KURVA_BAKU = "P-256"


def _ms(t0):
    """Selisih waktu sejak t0, dalam milidetik."""
    return (time.perf_counter() - t0) * 1000


def nama_kurva(kombinasi):
    """Nama kurva ECDSA untuk kombinasi ini (default P-256)."""
    return KOMBINASI[kombinasi].get("ecdsa", KURVA_BAKU)


# CATATAN SIDANG: kunci ECDSA dan kunci PQC dibangkitkan TERPISAH dan waktunya dicatat terpisah
# (keygen_ecdsa_ms dan keygen_pqc_ms), sehingga Bab IV bisa membandingkan biaya komponen klasik
# dan pasca-kuantum dari data yang sama.
def bangkitkan_kunci(kombinasi, waktu=None):
    nama_pqc = KOMBINASI[kombinasi]["pqc"]
    kurva = KURVA_ECDSA[nama_kurva(kombinasi)]

    t0 = time.perf_counter()
    ecdsa_privat = ec.generate_private_key(kurva())
    t_ecdsa = _ms(t0)

    # oqs.Signature adalah pembungkus objek di liboqs (pustaka C). Blok `with` menjamin memori objek itu
    # dibebaskan saat blok selesai. Karena itu kunci privat diambil dulu lewat export_secret_key()
    # sebelum blok berakhir, lalu disimpan sebagai bytes.
    with oqs.Signature(nama_pqc) as pqc:
        t0 = time.perf_counter()
        pqc_publik = pqc.generate_keypair()
        t_pqc = _ms(t0)
        pqc_privat = pqc.export_secret_key()

    if waktu is not None:
        waktu["keygen_ecdsa_ms"] = t_ecdsa
        waktu["keygen_pqc_ms"] = t_pqc

    return {
        "kombinasi": kombinasi,
        # Kunci privat hanya hidup di memori server (dict sesi di app.py) dan tidak pernah dikirim ke browser.
        "ecdsa_privat": ecdsa_privat,
        "ecdsa_publik": ecdsa_privat.public_key(),
        "pqc_privat": pqc_privat,
        "pqc_publik": pqc_publik,
    }


# CATATAN SIDANG: pihak penerima hanya boleh memegang kunci PUBLIK. Fungsi ini membuang kedua kunci privat,
# dan hasilnya dipakai oleh verifikasi (proses.verifikasi_citra).
def kunci_publik_dari(kunci):
    return {
        "kombinasi": kunci["kombinasi"],
        "ecdsa_publik": kunci["ecdsa_publik"],
        "pqc_publik": kunci["pqc_publik"],
    }


def tandatangani(hash_citra, kunci, waktu=None):
    """Pesan M yang SAMA (32 byte, dari citra.hitung_pesan) ditandatangani terpisah oleh ECDSA dan PQC."""
    t0 = time.perf_counter()
    # CATATAN SIDANG: sigma1 (ECDSA). Parameter `hash_citra` sebenarnya berisi pesan M (hasil citra.hitung_pesan),
    # BUKAN hash berkas H mentah. Nama parameternya dipertahankan dari versi awal kode.
    # Hasilnya berformat DER; panjangnya sedikit bervariasi antartanda tangan.
    sig_ecdsa = kunci["ecdsa_privat"].sign(hash_citra, ECDSA_ALGO)
    t_ecdsa = _ms(t0)

    nama_pqc = KOMBINASI[kunci["kombinasi"]]["pqc"]
    with oqs.Signature(nama_pqc, secret_key=kunci["pqc_privat"]) as pqc:
        t0 = time.perf_counter()
        # CATATAN SIDANG: sigma2 (pasca-kuantum) menandatangani M yang SAMA, secara independen dari sigma1.
        # Kedua tanda tangan tidak saling bergantung (bukan berantai); keduanya nanti diperiksa terpisah.
        sig_pqc = pqc.sign(hash_citra)
        t_pqc = _ms(t0)

    if waktu is not None:
        waktu["ttd_ecdsa_ms"] = t_ecdsa
        waktu["ttd_pqc_ms"] = t_pqc

    return sig_ecdsa, sig_pqc


def verifikasi(hash_citra, sig_ecdsa, sig_pqc, kunci_publik, waktu=None):
    # Cek ECDSA
    t0 = time.perf_counter()
    try:
        # cryptography melempar InvalidSignature bila tanda tangan tidak cocok. Pengecualian itu ditangkap
        # dan diubah menjadi False supaya hasilnya bisa digabung dengan hasil PQC lewat aturan AND.
        kunci_publik["ecdsa_publik"].verify(sig_ecdsa, hash_citra, ECDSA_ALGO)
        ecdsa_ok = True
    except InvalidSignature:
        ecdsa_ok = False
    t_ecdsa = _ms(t0)

    # Cek PQC (tetap dicek walaupun ECDSA gagal, supaya alasan TIDAK VALID lengkap)
    nama_pqc = KOMBINASI[kunci_publik["kombinasi"]]["pqc"]
    with oqs.Signature(nama_pqc) as pqc:
        t0 = time.perf_counter()
        # liboqs-python mengembalikan nilai boolean untuk verify; langsung dipakai sebagai pqc_ok.
        pqc_ok = pqc.verify(hash_citra, sig_pqc, kunci_publik["pqc_publik"])
        t_pqc = _ms(t0)

    if waktu is not None:
        waktu["verifikasi_ecdsa_ms"] = t_ecdsa
        waktu["verifikasi_pqc_ms"] = t_pqc

    # Aturan AND: VALID hanya jika kedua tanda tangan cocok
    # CATATAN SIDANG: inilah aturan AND. `valid` bernilai True hanya bila ecdsa_ok DAN pqc_ok sama-sama True.
    # Akibatnya, kalau salah satu algoritma suatu hari patah (mis. ECDSA oleh komputer kuantum),
    # pemalsu tetap harus memalsukan algoritma satunya. Peragaannya ada di
    # manipulasi.serangan_kunci_ecdsa_bocor().
    return {"ecdsa": ecdsa_ok, "pqc": pqc_ok, "valid": ecdsa_ok and pqc_ok}