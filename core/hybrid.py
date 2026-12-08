"""Bangkitkan kunci, tanda tangan, dan verifikasi hybrid (ECDSA + pasca-kuantum).

Ketiga fungsi utama menerima argumen opsional `waktu` (dict).
- Kalau `waktu` diberikan, waktu operasi ECDSA dan pasca-kuantum dicatat
  TERPISAH ke dict itu (dalam milidetik). Ini dipakai oleh uji_kinerja.py.
- Kalau `waktu` tidak diberikan, tidak ada waktu yang dikembalikan.

Waktu yang dicatat adalah waktu operasi kriptografi "murni":
- ECDSA : hanya pemanggilan generate_private_key / sign / verify.
- PQC   : hanya pemanggilan generate_keypair / sign / verify. Pembuatan objek
          oqs.Signature (memuat kunci privat ke liboqs) TIDAK ikut dihitung.

Kurva ECDSA dibaca dari kombinasi.py (kolom "ecdsa"). Kalau kolom itu tidak
ada, dipakai P-256. Dengan kombinasi.py yang sekarang, semuanya tetap P-256.
"""

import time  # modul waktu, dipakai untuk mengukur lama operasi

import oqs  # liboqs-python, penyedia algoritma pasca-kuantum
from cryptography.exceptions import InvalidSignature  # error yang muncul kalau tanda tangan ECDSA tidak cocok
from cryptography.hazmat.primitives import hashes  # menyediakan fungsi hash, di sini SHA-256
from cryptography.hazmat.primitives.asymmetric import ec  # ec = elliptic curve, untuk kunci dan tanda tangan ECDSA
from cryptography.hazmat.primitives.asymmetric.utils import Prehashed  # penanda bahwa data yang masuk sudah di-hash

from core.kombinasi import KOMBINASI  # daftar 17 kombinasi algoritma

# Yang ditandatangani adalah pesan M, yaitu hasil SHA-256 (32 byte) dari citra.hitung_pesan.
# Prehashed memberi tahu ECDSA bahwa data sudah di-hash, sehingga tidak di-hash dua kali.
ECDSA_ALGO = ec.ECDSA(Prehashed(hashes.SHA256()))  # aturan ECDSA: SHA-256 yang sudah dihitung sebelumnya

# Semua kombinasi memakai P-256, sebagai lindung nilai masa peralihan.
# P-384 dan P-521 hanya disiapkan untuk pengembangan; tidak dipakai di penelitian ini.
KURVA_ECDSA = {"P-256": ec.SECP256R1, "P-384": ec.SECP384R1, "P-521": ec.SECP521R1}  # nama kurva -> kelas kurva
KURVA_BAKU = "P-256"  # kurva default


def _ms(t0):  # fungsi bantu, t0 = waktu mulai
    """Selisih waktu sejak t0, dalam milidetik."""
    return (time.perf_counter() - t0) * 1000  # waktu sekarang dikurangi t0, detik diubah ke milidetik


def nama_kurva(kombinasi):  # mencari kurva ECDSA untuk satu kombinasi
    """Nama kurva ECDSA untuk kombinasi ini (default P-256)."""
    return KOMBINASI[kombinasi].get("ecdsa", KURVA_BAKU)  # ambil kolom "ecdsa", kalau tidak ada pakai P-256


# -------- Pembangkitan kunci
# Membuat dua pasang kunci (ECDSA dan PQC). Waktunya dicatat terpisah.
def bangkitkan_kunci(kombinasi, waktu=None):  # membuat dua pasang kunci untuk satu kombinasi
    nama_pqc = KOMBINASI[kombinasi]["pqc"]  # nama algoritma PQC versi liboqs
    kurva = KURVA_ECDSA[nama_kurva(kombinasi)]  # kelas kurva ECDSA yang dipakai

    t0 = time.perf_counter()  # mulai hitung waktu
    ecdsa_privat = ec.generate_private_key(kurva())  # buat kunci privat ECDSA
    t_ecdsa = _ms(t0)  # lama pembuatan kunci ECDSA (ms)

    # Blok `with` membebaskan objek liboqs setelah selesai,
    # jadi kunci privat PQC diambil sebelum blok berakhir.
    with oqs.Signature(nama_pqc) as pqc:  # siapkan objek algoritma PQC, otomatis dibersihkan setelah blok
        t0 = time.perf_counter()  # mulai hitung waktu
        pqc_publik = pqc.generate_keypair()  # buat pasangan kunci PQC, yang dikembalikan kunci publiknya
        t_pqc = _ms(t0)  # lama pembuatan kunci PQC (ms)
        pqc_privat = pqc.export_secret_key()  # ambil kunci privat PQC sebelum objek ditutup

    if waktu is not None:  # hanya kalau pemanggil minta waktu dicatat
        waktu["keygen_ecdsa_ms"] = t_ecdsa  # simpan waktu ECDSA
        waktu["keygen_pqc_ms"] = t_pqc  # simpan waktu PQC

    return {  # kembalikan semua kunci dalam satu dictionary
        "kombinasi": kombinasi,  # nama kombinasi pemilik kunci ini
        # Kunci privat hanya disimpan di memori server, tidak dikirim ke browser.
        "ecdsa_privat": ecdsa_privat,  # kunci privat ECDSA, untuk menandatangani
        "ecdsa_publik": ecdsa_privat.public_key(),  # kunci publik ECDSA, diturunkan dari kunci privat
        "pqc_privat": pqc_privat,  # kunci privat PQC, untuk menandatangani
        "pqc_publik": pqc_publik,  # kunci publik PQC, untuk verifikasi
    }  # akhir dictionary


# Pihak penerima hanya memegang kunci publik, jadi kunci privat tidak disertakan.
def kunci_publik_dari(kunci):  # membuat salinan kunci tanpa kunci privat
    return {  # dictionary baru untuk pihak penerima
        "kombinasi": kunci["kombinasi"],  # nama kombinasi tetap dibawa
        "ecdsa_publik": kunci["ecdsa_publik"],  # kunci publik ECDSA
        "pqc_publik": kunci["pqc_publik"],  # kunci publik PQC
    }  # akhir dictionary


# -------- Penandatanganan
def tandatangani(hash_citra, kunci, waktu=None, *, jejak=None):  # membuat dua tanda tangan
    """Pesan M yang SAMA (32 byte, dari citra.hitung_pesan) ditandatangani terpisah oleh ECDSA dan PQC."""
    t0 = time.perf_counter()  # mulai hitung waktu
    # sigma1 (ECDSA, format DER). Catatan: variabel `hash_citra` berisi pesan M, bukan hash berkas H.
    sig_ecdsa = kunci["ecdsa_privat"].sign(hash_citra, ECDSA_ALGO)  # tanda tangani M dengan kunci privat ECDSA (sigma1)
    t_ecdsa = _ms(t0)  # lama tanda tangan ECDSA (ms)
    if jejak is not None:
        jejak.append(("Sign", "cryptography", "EllipticCurvePrivateKey.sign()", "Signature created"))

    nama_pqc = KOMBINASI[kunci["kombinasi"]]["pqc"]  # nama algoritma PQC dari kombinasi kunci
    with oqs.Signature(nama_pqc, secret_key=kunci["pqc_privat"]) as pqc:  # siapkan objek PQC dan muat kunci privatnya
        t0 = time.perf_counter()  # mulai hitung waktu, setelah kunci dimuat
        # sigma2 (PQC) atas M yang sama. Kedua tanda tangan tidak saling bergantung.
        sig_pqc = pqc.sign(hash_citra)  # tanda tangani M yang sama dengan PQC (sigma2)
        t_pqc = _ms(t0)  # lama tanda tangan PQC (ms)
    if jejak is not None:
        jejak.append(("Sign", "liboqs via liboqs-python", "oqs.Signature.sign()", "Signature created"))

    if waktu is not None:  # hanya kalau waktu diminta
        waktu["ttd_ecdsa_ms"] = t_ecdsa  # simpan waktu ECDSA
        waktu["ttd_pqc_ms"] = t_pqc  # simpan waktu PQC

    return sig_ecdsa, sig_pqc  # kembalikan sigma1 dan sigma2


# -------- Verifikasi
def verifikasi(hash_citra, sig_ecdsa, sig_pqc, kunci_publik, waktu=None, *, jejak=None):  # memeriksa kedua tanda tangan dengan kunci publik
    # Cek ECDSA
    t0 = time.perf_counter()  # mulai hitung waktu
    try:  # coba verifikasi, bisa menimbulkan error
        # Bila tidak cocok, pustaka melempar InvalidSignature; diubah menjadi False.
        kunci_publik["ecdsa_publik"].verify(sig_ecdsa, hash_citra, ECDSA_ALGO)  # cek sigma1 terhadap M
        ecdsa_ok = True  # tidak ada error berarti cocok
    except InvalidSignature:  # error ini berarti tidak cocok
        ecdsa_ok = False  # tandai ECDSA gagal
    t_ecdsa = _ms(t0)  # lama verifikasi ECDSA (ms)
    if jejak is not None:
        jejak.append(("Verify", "cryptography", "EllipticCurvePublicKey.verify()", "Match" if ecdsa_ok else "No match"))

    # Cek PQC (tetap dicek walaupun ECDSA gagal, supaya alasan TIDAK VALID lengkap)
    nama_pqc = KOMBINASI[kunci_publik["kombinasi"]]["pqc"]  # nama algoritma PQC yang dipakai
    with oqs.Signature(nama_pqc) as pqc:  # siapkan objek PQC, tidak butuh kunci privat
        t0 = time.perf_counter()  # mulai hitung waktu
        pqc_ok = pqc.verify(hash_citra, sig_pqc, kunci_publik["pqc_publik"])  # cek sigma2 terhadap M, hasilnya True atau False
        t_pqc = _ms(t0)  # lama verifikasi PQC (ms)
    if jejak is not None:
        jejak.append(("Verify", "liboqs via liboqs-python", "oqs.Signature.verify()", "Match" if pqc_ok else "No match"))

    if waktu is not None:  # hanya kalau waktu diminta
        waktu["verifikasi_ecdsa_ms"] = t_ecdsa  # simpan waktu ECDSA
        waktu["verifikasi_pqc_ms"] = t_pqc  # simpan waktu PQC

    # Aturan AND: VALID hanya jika kedua tanda tangan cocok.
    # Pemalsu harus bisa memalsukan KEDUA algoritma sekaligus.
    return {"ecdsa": ecdsa_ok, "pqc": pqc_ok, "valid": ecdsa_ok and pqc_ok}  # hasil tiap algoritma, valid hanya kalau keduanya True
