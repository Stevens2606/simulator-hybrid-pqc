"""Mengumpulkan konfigurasi sistem dan membuktikan pustaka kriptografi benar-benar dipanggil.

Modul ini dipakai halaman Configuration pada simulator (F-07). Ada dua bagian:

1. Pendataan konfigurasi (fungsi `konfigurasi`)
   Mencatat sistem operasi, versi Python, serta nama, versi, dan lokasi setiap pustaka
   yang dipakai. Lokasi liboqs dibaca dari /proc/self/maps, yaitu daftar berkas yang
   benar-benar dimuat oleh proses server yang sedang berjalan. Jadi yang ditampilkan
   bukan tulisan tetap di dalam kode, melainkan keadaan proses saat itu juga.

2. Uji pemanggilan pustaka (fungsi `uji_pustaka`)
   Membangkitkan satu pasang kunci, menandatangani satu pesan uji, lalu memverifikasinya
   dua kali: terhadap pesan yang benar (harus VALID) dan terhadap pesan yang diubah satu
   byte (harus TIDAK VALID). Uji ini memanggil core/hybrid.py, yaitu modul yang sama
   dengan yang dipakai halaman Sign Image dan Status and Verification, sehingga hasilnya
   membuktikan jalur pemanggilan pustaka pada simulator, bukan jalur khusus pengujian.

Modul ini tidak menyentuh berkas citra dan tidak mengubah data sesi.
"""

import platform  # informasi sistem operasi dan Python
import sys  # path interpreter Python
import time  # mengukur lama uji
from importlib.metadata import PackageNotFoundError, version  # membaca versi paket terpasang

import oqs  # liboqs-python, penyedia algoritma pasca-kuantum
import cryptography  # pustaka ECDSA
import flask  # kerangka web
import numpy  # pengolahan piksel
import PIL  # Pillow, pengolahan citra

from core import hybrid  # modul kriptografi yang sama dengan yang dipakai simulator
from core.kombinasi import KOMBINASI  # daftar 17 kombinasi

# Pesan uji 32 byte, meniru panjang pesan M yang sebenarnya (SHA-256 menghasilkan 32 byte).
# Isinya teks tetap supaya hasil uji mudah dibandingkan antar-percobaan.
PESAN_UJI = b"UJI PUSTAKA SIMULATOR HYBRID PQC"  # tepat 32 byte

# Kombinasi yang dipakai bila pengguna belum memilih. ML-DSA-44 dipilih karena paling cepat,
# sehingga halaman tidak lama menunggu.
KOMBINASI_BAKU = "ECDSA-P256+ML-DSA-44"  # K1


def _versi_paket(nama):  # membaca versi satu paket dari metadata pip
    """Versi paket menurut pip; '-' bila paket tidak terdaftar."""
    try:  # coba baca
        return version(nama)  # versi menurut metadata paket
    except PackageNotFoundError:  # paket tidak terpasang lewat pip
        return "-"  # tanda strip


def _berkas_termuat(kata_kunci):  # mencari berkas pustaka yang dimuat proses ini
    """Path berkas .so yang sedang dimuat proses ini dan namanya memuat kata_kunci.

    Dibaca dari /proc/self/maps, yaitu daftar berkas yang dipetakan ke memori proses.
    Inilah bukti bahwa pustaka C benar-benar dimuat, bukan sekadar terpasang di disk.
    Mengembalikan None pada sistem yang tidak punya /proc (misalnya Windows).
    """
    try:  # coba buka daftar
        with open("/proc/self/maps") as f:  # daftar pemetaan memori proses sendiri
            for baris in f:  # periksa tiap baris
                bagian = baris.rsplit(" ", 1)[-1].strip()  # kolom terakhir berisi path berkas
                if kata_kunci in bagian.lower() and bagian.startswith("/"):  # cocok dan berupa path?
                    return bagian  # kembalikan path pertama yang cocok
    except OSError:  # /proc tidak tersedia
        pass  # abaikan
    return None  # tidak ditemukan


def _lokasi_modul(modul):  # lokasi folder sebuah modul Python
    """Folder tempat modul Python dipasang; '-' bila tidak diketahui."""
    berkas = getattr(modul, "__file__", None)  # path berkas modul
    if not berkas:  # tidak ada?
        return "-"  # tanda strip
    return berkas.rsplit("/", 1)[0]  # buang nama berkasnya, sisakan foldernya


def konfigurasi():  # mengumpulkan seluruh data konfigurasi
    """Data konfigurasi untuk ditampilkan di halaman Configuration.

    Mengembalikan dict berisi tiga bagian: 'sistem', 'pustaka', dan 'liboqs'.
    """
    # -------- Bagian 1: sistem operasi dan Python
    sistem = [  # daftar baris (label, nilai)
        ("Operating system", f"{platform.system()} {platform.release()}"),  # nama dan versi kernel
        ("Platform detail", platform.platform()),  # keterangan lengkap
        ("Machine", platform.machine()),  # arsitektur prosesor, misalnya x86_64
        ("Python version", platform.python_version()),  # versi Python
        ("Python interpreter", sys.executable),  # lokasi interpreter, menunjukkan venv yang dipakai
    ]  # akhir daftar

    # -------- Bagian 2: pustaka yang dipakai
    # Kolom "Loaded from" diisi lokasi modul yang BENAR-BENAR diimpor proses ini,
    # diambil dari atribut __file__ milik modul, bukan dari daftar tetap.
    pustaka = [  # daftar baris pustaka
        {  # ECDSA
            "nama": "cryptography",  # nama paket
            "versi": cryptography.__version__,  # versi dari modul yang diimpor
            "lokasi": _lokasi_modul(cryptography),  # folder modul
            "peran": "ECDSA P-256 (classical signature)",  # peran dalam simulator
        },
        {  # pembungkus Python untuk liboqs
            "nama": "liboqs-python",  # nama paket
            "versi": _versi_paket("liboqs-python"),  # versi menurut pip
            "lokasi": _lokasi_modul(oqs),  # folder modul oqs
            "peran": "Python wrapper that loads liboqs",  # peran dalam simulator
        },
        {  # pustaka C
            "nama": "liboqs (C library)",  # nama pustaka
            "versi": oqs.oqs_version(),  # versi dilaporkan oleh pustaka C sendiri
            "lokasi": _berkas_termuat("liboqs") or "-",  # berkas .so yang dimuat proses ini
            "peran": "ML-DSA, Falcon, SLH-DSA (post-quantum signatures)",  # peran dalam simulator
        },
        {  # kerangka web
            "nama": "Flask",  # nama paket
            # Dibaca lewat metadata pip: atribut flask.__version__ sudah usang dan akan dihapus.
            "versi": _versi_paket("Flask"),  # versi
            "lokasi": _lokasi_modul(flask),  # folder modul
            "peran": "Web framework of the simulator",  # peran
        },
        {  # pengolah citra
            "nama": "Pillow",  # nama paket
            "versi": PIL.__version__,  # versi
            "lokasi": _lokasi_modul(PIL),  # folder modul
            "peran": "Reading and writing JPEG images",  # peran
        },
        {  # pengolah piksel
            "nama": "NumPy",  # nama paket
            "versi": numpy.__version__,  # versi
            "lokasi": _lokasi_modul(numpy),  # folder modul
            "peran": "Pixel manipulation for the test images",  # peran
        },
    ]  # akhir daftar pustaka

    # -------- Bagian 3: keterangan tambahan tentang liboqs
    try:  # daftar algoritma yang disediakan liboqs
        mekanisme = list(oqs.get_enabled_sig_mechanisms())  # nama semua algoritma tanda tangan
    except Exception:  # versi liboqs yang tidak menyediakan fungsi ini
        mekanisme = []  # daftar kosong

    info_oqs = {  # keterangan liboqs
        "versi_c": oqs.oqs_version(),  # versi pustaka C
        "versi_python": _versi_paket("liboqs-python"),  # versi pembungkus Python
        "berkas": _berkas_termuat("liboqs") or "-",  # berkas .so yang dimuat
        "jumlah_mekanisme": len(mekanisme),  # berapa algoritma tersedia
        # Hanya algoritma yang dipakai 17 kombinasi penelitian ini yang ditampilkan,
        # supaya daftarnya tidak terlalu panjang.
        "mekanisme_dipakai": sorted({data["pqc"] for data in KOMBINASI.values()}),  # nama algoritma yang dipakai
    }  # akhir keterangan

    return {"sistem": sistem, "pustaka": pustaka, "liboqs": info_oqs}  # kembalikan tiga bagian


def uji_pustaka(kombinasi=None):  # menjalankan satu siklus tanda tangan sebagai bukti
    """Membuktikan kedua pustaka dipanggil: bangkitkan kunci, tanda tangani, verifikasi.

    Langkahnya sama dengan proses pada halaman Sign Image, hanya saja yang ditandatangani
    adalah pesan uji tetap, bukan hash citra. Dilakukan dua pemeriksaan:
      - pesan asli   -> harus VALID   (membuktikan verifikasi menerima tanda tangan yang benar)
      - pesan diubah -> harus TIDAK VALID (membuktikan verifikasi menolak yang salah)
    Pemeriksaan kedua penting: tanpa itu, hasil "VALID" saja belum membuktikan pustaka
    benar-benar memeriksa sesuatu.

    Mengembalikan dict berisi hasil kedua pemeriksaan, ukuran kunci dan tanda tangan,
    serta waktu tiap langkah.
    """
    kombinasi = kombinasi or KOMBINASI_BAKU  # pakai kombinasi pilihan, atau K1
    if kombinasi not in KOMBINASI:  # kombinasi tidak dikenal?
        raise ValueError(f"Kombinasi tidak dikenal: {kombinasi}")  # tolak

    nama_pqc = KOMBINASI[kombinasi]["pqc"]  # nama algoritma PQC versi liboqs
    rinci = {}  # wadah catatan waktu dari hybrid.py

    # Langkah 1: bangkitkan sepasang kunci ECDSA dan sepasang kunci PQC.
    t0 = time.perf_counter()  # mulai
    kunci = hybrid.bangkitkan_kunci(kombinasi, waktu=rinci)  # panggil modul inti
    keygen_ms = (time.perf_counter() - t0) * 1000  # lama seluruh pembangkitan kunci

    # Langkah 2: tandatangani pesan uji dengan kedua algoritma.
    t0 = time.perf_counter()  # mulai
    sig_ecdsa, sig_pqc = hybrid.tandatangani(PESAN_UJI, kunci, waktu=rinci)  # dua tanda tangan
    ttd_ms = (time.perf_counter() - t0) * 1000  # lama penandatanganan

    publik = hybrid.kunci_publik_dari(kunci)  # kunci publik saja, seperti di sisi penerima

    # Langkah 3a: verifikasi pesan yang benar. Harapannya kedua tanda tangan cocok.
    t0 = time.perf_counter()  # mulai
    hasil_benar = hybrid.verifikasi(PESAN_UJI, sig_ecdsa, sig_pqc, publik, waktu=rinci)  # periksa
    verif_ms = (time.perf_counter() - t0) * 1000  # lama verifikasi

    # Langkah 3b: ubah satu byte pesan, lalu verifikasi lagi. Harapannya keduanya tidak cocok.
    pesan_diubah = b"X" + PESAN_UJI[1:]  # byte pertama diganti
    hasil_salah = hybrid.verifikasi(pesan_diubah, sig_ecdsa, sig_pqc, publik)  # periksa pesan yang diubah

    # Uji dianggap lulus bila pesan asli VALID DAN pesan yang diubah TIDAK VALID.
    lulus = hasil_benar["valid"] and not hasil_salah["valid"]  # kesimpulan uji

    return {  # kumpulan hasil untuk ditampilkan
        "kombinasi": kombinasi,  # kombinasi yang diuji
        "label": KOMBINASI[kombinasi]["label"],  # nama tampilan
        "nama_pqc": nama_pqc,  # nama algoritma menurut liboqs
        "pesan_uji": PESAN_UJI.decode(),  # pesan uji dalam teks
        "panjang_pesan": len(PESAN_UJI),  # panjang pesan uji (byte)
        "berkas_liboqs": _berkas_termuat("liboqs") or "-",  # berkas .so yang dimuat
        "versi_liboqs": oqs.oqs_version(),  # versi pustaka C
        "versi_cryptography": cryptography.__version__,  # versi pustaka ECDSA
        # Ukuran kunci dan tanda tangan; angka ini datang dari pustaka, bukan ditulis di kode.
        "ukuran_pk_pqc": len(kunci["pqc_publik"]),  # kunci publik PQC (byte)
        "ukuran_sk_pqc": len(kunci["pqc_privat"]),  # kunci privat PQC (byte)
        "ukuran_sig_ecdsa": len(sig_ecdsa),  # tanda tangan ECDSA (byte, format DER)
        "ukuran_sig_pqc": len(sig_pqc),  # tanda tangan PQC (byte)
        # Hasil kedua pemeriksaan.
        "benar_ecdsa": hasil_benar["ecdsa"],  # ECDSA pada pesan asli
        "benar_pqc": hasil_benar["pqc"],  # PQC pada pesan asli
        "benar_valid": hasil_benar["valid"],  # kesimpulan aturan AND
        "salah_ecdsa": hasil_salah["ecdsa"],  # ECDSA pada pesan yang diubah
        "salah_pqc": hasil_salah["pqc"],  # PQC pada pesan yang diubah
        "salah_valid": hasil_salah["valid"],  # kesimpulan aturan AND
        "lulus": lulus,  # True bila kedua harapan terpenuhi
        # Waktu tiap langkah (ms).
        "keygen_ms": keygen_ms,  # total pembangkitan kunci
        "keygen_ecdsa_ms": rinci.get("keygen_ecdsa_ms"),  # bagian ECDSA
        "keygen_pqc_ms": rinci.get("keygen_pqc_ms"),  # bagian PQC
        "ttd_ms": ttd_ms,  # total penandatanganan
        "ttd_ecdsa_ms": rinci.get("ttd_ecdsa_ms"),  # bagian ECDSA
        "ttd_pqc_ms": rinci.get("ttd_pqc_ms"),  # bagian PQC
        "verif_ms": verif_ms,  # total verifikasi
        "verif_ecdsa_ms": rinci.get("verifikasi_ecdsa_ms"),  # bagian ECDSA
        "verif_pqc_ms": rinci.get("verifikasi_pqc_ms"),  # bagian PQC
    }  # akhir hasil
