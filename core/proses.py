"""Alur lengkap tanda tangan dan verifikasi citra, beserta pengukuran waktunya.

Dipakai bersama oleh simulator (app.py) dan script pengujian (uji_kinerja.py, uji_fungsional.py).
app.py HANYA memanggil modul ini (Tabel 3.15): fungsi bantuan untuk antarmuka web, seperti
hash untuk ditampilkan, isi paket, citra uji, dan pratinjau, ada di bagian paling bawah file ini.
Semua waktu dalam milidetik (ms), diukur dengan time.perf_counter().

Hash = SHA-256 atas seluruh byte berkas JPEG di luar segmen paket (lihat core/citra.py).
Paket berisi enam data: versi, nama kombinasi, nama berkas asal, nilai hash, sigma1, sigma2.
Berkas dengan lebih dari satu segmen paket langsung TIDAK VALID (Tabel 3.13 kondisi 1).
Yang ditandatangani adalah pesan M = SHA-256(penanda | versi | nama kombinasi | nama berkas | H),
sehingga metadata paket ikut terlindungi (lihat citra.hitung_pesan).
Status VALID hanya bila kedua tanda tangan cocok terhadap M' yang disusun dari hash yang
DIHITUNG ULANG dari berkas yang diterima (aturan AND, Tabel 3.13), DAN nilai hash yang
tercatat di paket sama dengan hash hitung ulang tersebut.
"""

import io  # bytes sebagai berkas di memori
import time  # untuk mengukur waktu

from cryptography.hazmat.primitives import serialization  # mengubah kunci publik ECDSA ke byte
import numpy as np  # NumPy, mengolah piksel
from PIL import Image, ImageDraw, ImageFilter  # Pillow, mengolah dan menggambar citra

from core import citra, hybrid, manipulasi  # tiga modul inti
from core import lingkungan  # pendataan konfigurasi sistem dan uji pemanggilan pustaka
from core.kombinasi import KOMBINASI  # daftar kombinasi


def _ms(t_awal, t_akhir):  # selisih dua waktu
    return (t_akhir - t_awal) * 1000  # detik ke milidetik


def ukur_keygen_rinci(kombinasi):  # bangkitkan kunci sambil diukur
    """Bangkitkan kunci; kembalikan (kunci, rincian waktu ECDSA, PQC, dan total)."""
    rinci = {}  # wadah catatan waktu
    t0 = time.perf_counter()  # mulai
    kunci = hybrid.bangkitkan_kunci(kombinasi, waktu=rinci)  # buat kunci
    rinci["keygen_total_ms"] = _ms(t0, time.perf_counter())  # waktu total
    return kunci, rinci  # kembalikan kunci dan waktunya


def ukur_keygen(kombinasi):  # versi ringkas
    """Dipakai app.py: kembalikan (kunci, waktu total ms)."""
    kunci, rinci = ukur_keygen_rinci(kombinasi)  # panggil versi rinci
    return kunci, rinci["keygen_total_ms"]  # ambil waktu totalnya saja


def tandatangani_citra(img, kunci, nama_berkas=None, *, jejak=None):  # alur penandatanganan
    """hash berkas -> tanda tangan ECDSA dan PQC -> paket biner -> ditanam di segmen APP15 JPEG.

    img harus dibuka dengan citra.buka_citra() dari berkas JPEG.
    nama_berkas: nama berkas asal yang dicatat di paket (bawaan: nama saat dibuka dari path).
    Mengembalikan (jpeg_bertanda_bytes, info).
    """
    nama = nama_berkas if nama_berkas is not None else getattr(img, "nama_berkas", "")  # pakai nama yang diberikan, atau nama asli
    t0 = time.perf_counter()  # t0: mulai

    # Urutan: H -> M -> sigma1 dan sigma2 -> paket ditanam di segmen APP15.
    # t0-t1 = hitung H dan M, t1-t2 = tanda tangan, t2-t3 = susun dan tanam paket.
    nilai_hash = citra.hitung_hash(img)                                # H: hash byte berkas
    pesan = citra.hitung_pesan(kunci["kombinasi"], nama, nilai_hash)  # M: H + metadata paket
    t1 = time.perf_counter()  # t1: selesai hash
    if jejak is not None:
        jejak.append(("Sign", "hashlib", "sha256()", "Computed H and M"))

    rinci = {}  # wadah catatan waktu
    sig_ecdsa, sig_pqc = hybrid.tandatangani(pesan, kunci, waktu=rinci, jejak=jejak)  # buat sigma1 dan sigma2
    t2 = time.perf_counter()  # t2: selesai tanda tangan

    paket = citra.buat_paket(kunci["kombinasi"], nama, nilai_hash, sig_ecdsa, sig_pqc)  # susun paket biner
    jpeg_bertanda = citra.simpan_citra(img, paket)  # tanam paket ke JPEG
    t3 = time.perf_counter()  # t3: selesai simpan
    if jejak is not None:
        jejak.append(("Sign", "Simulator", "citra.simpan_citra()", "Stored signature package in APP15"))

    # berkas TANPA paket, sebagai pembanding pertambahan ukuran (tidak ikut diukur waktunya)
    ukuran_asli = citra.ukuran_tanpa_paket(img)  # ukuran tanpa paket

    info = {  # kumpulan hasil untuk ditampilkan dan dicatat
        "kombinasi": kunci["kombinasi"],  # kombinasi yang dipakai
        "nama_berkas": nama,  # nama berkas
        "hash": nilai_hash.hex(),  # H dalam heksadesimal
        "pesan": pesan.hex(),  # M dalam heksadesimal
        "waktu_hash_ms": _ms(t0, t1),                     # hash berkas H + pesan M
        "waktu_ttd_ecdsa_ms": rinci["ttd_ecdsa_ms"],      # ECDSA murni
        "waktu_ttd_pqc_ms": rinci["ttd_pqc_ms"],          # pasca-kuantum murni
        "waktu_tanda_tangan_ms": _ms(t1, t2),             # seluruh langkah tanda tangan hybrid
        "waktu_simpan_ms": _ms(t2, t3),                   # buat paket biner + tanam ke JPEG
        "waktu_total_ms": _ms(t0, t3),                    # hash sampai JPEG bertanda jadi
        "ukuran_sig_ecdsa": len(sig_ecdsa),  # panjang sigma1 (byte)
        "ukuran_sig_pqc": len(sig_pqc),  # panjang sigma2
        "ukuran_paket": len(paket),  # panjang paket
        "ukuran_file_asli": ukuran_asli,  # ukuran asli
        "ukuran_file_bertanda": len(jpeg_bertanda),  # ukuran setelah ditandatangani
        "pertambahan_file": len(jpeg_bertanda) - ukuran_asli,  # selisih ukuran
    }
    return jpeg_bertanda, info  # kembalikan berkas dan informasinya


def _keterangan(hash_tersimpan, hash_dihitung):  # penjelasan tambahan bila tidak valid
    """Penjelasan tambahan untuk citra TIDAK VALID; tidak memengaruhi status."""
    if hash_tersimpan == hash_dihitung:  # hash di paket sama dengan hitung ulang?
        return ("Isi berkas sama dengan saat ditandatangani; yang tidak cocok adalah tanda tangan, "  # berarti isi berkas tidak berubah
                "kunci penandatangan, atau data lain di dalam paket.")
    return ("Hash berkas berbeda dengan hash yang tercatat di paket: isi berkas berubah sejak "  # kalau berbeda
            "ditandatangani, paket berasal dari berkas lain, atau isi paket diubah.")


def verifikasi_citra(img, kunci_publik_per_kombinasi, *, jejak=None):  # alur verifikasi
    """Mengembalikan dict berisi 'status' (VALID / TIDAK VALID), 'alasan', keterangan, dan waktu.

    kunci_publik_per_kombinasi: {kode_kombinasi: kunci_publik}
    Waktu rinci (baca+hash, ECDSA, PQC) bernilai None bila tanda tangan tidak sempat dicek.
    """
    t0 = time.perf_counter()  # mulai hitung waktu
    hasil = {"status": "TIDAK VALID", "alasan": "", "keterangan": "", "kombinasi": None,  # hasil awal: selalu TIDAK VALID
             "nama_berkas_asal": None, "hash_tersimpan": None, "hash_dihitung": None,
             "ecdsa_cocok": None, "pqc_cocok": None,
             "waktu_baca_hash_ms": None, "waktu_cek_ttd_ms": None,
             "waktu_verifikasi_ecdsa_ms": None, "waktu_verifikasi_pqc_ms": None}

    # Status awal TIDAK VALID. Diperiksa berurutan: jumlah paket, penguraian paket,
    # ketersediaan kunci publik, lalu kedua tanda tangan dan kecocokan hash.
    daftar_paket = citra.baca_semua_paket(img)  # cari semua paket
    if jejak is not None:
        jejak.append(("Verify", "Simulator", "citra.baca_semua_paket()", f"Signature packages found: {len(daftar_paket)}"))
    paket = daftar_paket[0] if len(daftar_paket) == 1 else None  # dipakai hanya bila tepat satu

    if not daftar_paket:  # tidak ada paket?
        hasil["alasan"] = "Tanda tangan tidak ditemukan pada citra."  # catat alasannya
    elif len(daftar_paket) > 1:  # lebih dari satu?
        hasil["alasan"] = "Ditemukan lebih dari satu paket tanda tangan."  # catat alasannya
    else:  # tepat satu paket
        try:  # coba urai
            isi = citra.urai_paket(paket)  # pecah paket
        except Exception:  # gagal diurai
            isi = None  # tandai tidak ada isi
            hasil["alasan"] = "Paket tanda tangan rusak atau tidak lengkap."  # catat alasannya

        if jejak is not None:
            jejak.append(("Verify", "Simulator", "citra.urai_paket()", "Package parsed" if isi is not None else "Invalid package"))
        if isi is not None:  # berhasil diurai?
            hasil["kombinasi"] = isi.kombinasi  # kombinasi dari paket
            hasil["nama_berkas_asal"] = isi.nama_berkas  # nama berkas dari paket
            hasil["hash_tersimpan"] = isi.nilai_hash.hex()  # hash dari paket
            kunci_publik = kunci_publik_per_kombinasi.get(isi.kombinasi)  # cari kunci publiknya

            if kunci_publik is None:  # tidak punya kuncinya?
                hasil["alasan"] = "Kunci publik untuk kombinasi ini tidak tersedia."  # catat alasannya
            else:  # kunci tersedia
                nilai_hash = citra.hitung_hash(img)          # H' dihitung ulang, BUKAN hash dari paket
                # M' disusun dari nama di paket + H'. Nama yang diubah -> M' beda -> tanda tangan gagal.
                pesan = citra.hitung_pesan(isi.kombinasi, isi.nama_berkas, nilai_hash)
                hash_sesuai = isi.nilai_hash == nilai_hash    # hash yang tercatat harus sama dengan H'
                t1 = time.perf_counter()  # t1: selesai baca dan hash
                if jejak is not None:
                    jejak.append(("Verify", "hashlib", "sha256()", "Recomputed H′ and M′"))

                rinci = {}  # wadah catatan waktu
                cek = hybrid.verifikasi(pesan, isi.sig_ecdsa, isi.sig_pqc, kunci_publik, waktu=rinci, jejak=jejak)  # periksa sigma1 dan sigma2
                t2 = time.perf_counter()  # t2: selesai cek

                hasil["waktu_baca_hash_ms"] = _ms(t0, t1)          # baca paket + urai + hitung hash ulang
                hasil["waktu_cek_ttd_ms"] = _ms(t1, t2)            # seluruh langkah cek dua tanda tangan
                hasil["waktu_verifikasi_ecdsa_ms"] = rinci["verifikasi_ecdsa_ms"]  # waktu verifikasi ECDSA
                hasil["waktu_verifikasi_pqc_ms"] = rinci["verifikasi_pqc_ms"]  # waktu verifikasi PQC
                hasil["hash_dihitung"] = nilai_hash.hex()  # H' untuk ditampilkan
                hasil["ecdsa_cocok"] = cek["ecdsa"]  # hasil ECDSA
                hasil["pqc_cocok"] = cek["pqc"]  # hasil PQC

                # VALID = sigma1 cocok DAN sigma2 cocok DAN hash di paket sama dengan H'.
                # Hash di paket dibandingkan terpisah karena M' disusun dari H', bukan dari hash di paket.
                if cek["valid"] and hash_sesuai:  # dua tanda tangan cocok DAN hash sama
                    hasil["status"] = "VALID"  # satu-satunya jalan ke VALID
                    hasil["alasan"] = "Citra asli dan tidak berubah sejak ditandatangani."  # alasan valid
                elif cek["valid"]:  # tanda tangan cocok, hash di paket beda
                    # kedua tanda tangan cocok untuk berkas ini, tetapi nilai hash di paket diubah
                    hasil["alasan"] = "Nilai hash yang tercatat di paket telah diubah."
                else:  # ada tanda tangan yang gagal
                    if not cek["ecdsa"] and not cek["pqc"]:  # keduanya gagal?
                        hasil["alasan"] = "Kedua tanda tangan tidak cocok: citra telah berubah atau tanda tangan tidak sah."  # catat alasannya
                    else:  # hanya satu yang gagal
                        gagal = "ECDSA" if not cek["ecdsa"] else "pasca-kuantum"  # tentukan yang mana
                        hasil["alasan"] = f"Tanda tangan {gagal} tidak cocok."  # catat alasannya
                    hasil["keterangan"] = _keterangan(isi.nilai_hash, nilai_hash)  # tambah penjelasan soal hash

    hasil["waktu_verifikasi_ms"] = _ms(t0, time.perf_counter())   # total verifikasi
    return hasil  # kembalikan hasil

# ---------------------------------------------------------------- layanan untuk antarmuka web
# Fungsi di bawah ini hanya meneruskan pekerjaan ke citra.py, hybrid.py, dan manipulasi.py,
# supaya app.py cukup memanggil proses.py (ketergantungan satu arah, Tabel 3.15 dan Gambar 3.7).

MANIPULASI_CITRA = list(manipulasi.MANIPULASI_CITRA)                # nama 5 manipulasi citra
MANIPULASI_TANDA_TANGAN = list(manipulasi.MANIPULASI_TANDA_TANGAN)  # nama 7 manipulasi tanda tangan
MANIPULASI_DEMO = [manipulasi.SERANGAN_KUANTUM]                       # demo simulator, bukan pengujian
# parameter manipulasi (nilai tetap, sama dengan pengujian fungsional) untuk keterangan di antarmuka
PARAMETER_MANIPULASI = {
    "satu_piksel_delta": manipulasi.SATU_PIKSEL_DELTA,
    "roi_posisi": manipulasi.ROI_POSISI, "roi_ukuran": manipulasi.ROI_UKURAN,
    "roi_delta": manipulasi.ROI_DELTA, "kecerahan_delta": manipulasi.KECERAHAN_DELTA,
    "potong_piksel": manipulasi.POTONG_PIKSEL, "jpeg_kualitas": manipulasi.JPEG_KUALITAS,
}


def buka_citra(data):  # meneruskan ke citra.buka_citra
    """Membuka byte berkas JPEG menjadi objek citra (melempar galat bila bukan citra)."""
    return citra.buka_citra(data)  # buka citra


def hash_hex(sumber):  # H untuk ditampilkan
    """Nilai hash SHA-256 berkas (di luar segmen paket) dalam heksadesimal, untuk ditampilkan."""
    return citra.hitung_hash(sumber).hex()  # hash dalam heksadesimal


def ada_paket(sumber):  # cek ada paket atau tidak
    """True bila berkas memuat paket tanda tangan."""
    return citra.baca_paket(sumber) is not None  # True bila ada


def info_paket(sumber):  # isi paket untuk ditampilkan
    """Isi paket untuk ditampilkan: dict, atau None bila paket tidak ada atau rusak."""
    paket = citra.baca_paket(sumber)  # ambil paket
    if paket is None:  # tidak ada?
        return None  # kembalikan None
    try:  # coba urai
        isi = citra.urai_paket(paket)  # pecah paket
    except ValueError:  # rusak?
        return None  # kembalikan None
    return {"kombinasi": isi.kombinasi, "nama_berkas": isi.nama_berkas, "hash": isi.nilai_hash.hex(),  # data yang ditampilkan
            "sig_ecdsa": len(isi.sig_ecdsa), "sig_pqc": len(isi.sig_pqc)}  # panjang kedua tanda tangan


def kunci_publik(kunci_per_kombinasi):  # ambil kunci publik saja
    """{kombinasi: pasangan kunci} -> {kombinasi: kunci publik saja}. Kunci privat tidak ikut."""
    return {k: hybrid.kunci_publik_dari(v) for k, v in kunci_per_kombinasi.items()}  # untuk setiap kombinasi


# Kunci publik yang disimpan ke berkas JSON (core/kunci_tersimpan.py), agar citra tetap dapat
# diverifikasi setelah app.py dijalankan ulang. Hanya dipakai simulator; modul diimpor di dalam
# fungsi supaya skrip pengujian (uji_fungsional.py, uji_kinerja.py) tidak menyentuhnya sama sekali.
def simpan_kunci_publik(kunci, sumber="sign"):  # catat kunci publik ke JSON
    """Menyimpan kunci PUBLIK dari pasangan kunci ke berkas JSON. Kunci privat tidak ikut ditulis."""
    from core import kunci_tersimpan  # impor di sini, hanya saat simulator memakainya
    return kunci_tersimpan.simpan(kunci, sumber)  # kembalikan id kunci


def kunci_publik_tersimpan():  # semua kunci publik dari JSON
    """Daftar sumber kunci [{kombinasi: kunci_publik}, ...] dari berkas JSON, terbaru lebih dulu."""
    from core import kunci_tersimpan  # impor di sini
    return kunci_tersimpan.muat_semua()  # muat semua kunci


def ada_kunci_publik_tersimpan():  # cek isi JSON
    """True bila berkas JSON memuat sedikitnya satu kunci publik."""
    from core import kunci_tersimpan  # impor di sini
    return kunci_tersimpan.ada()  # ada atau tidak


# ---------------------------------------------------------------- konfigurasi dan uji pustaka
# Dipakai halaman Configuration (F-07) untuk menampilkan konfigurasi sistem dan membuktikan
# bahwa pustaka kriptografi benar-benar dipanggil saat aplikasi berjalan.

def konfigurasi():  # data konfigurasi sistem dan pustaka
    """Konfigurasi sistem operasi, Python, dan seluruh pustaka yang dipakai."""
    return lingkungan.konfigurasi()  # teruskan ke modul lingkungan


def uji_pustaka(kombinasi=None):  # uji pemanggilan pustaka
    """Membangkitkan kunci, menandatangani pesan uji, lalu memverifikasinya; untuk pembuktian."""
    return lingkungan.uji_pustaka(kombinasi)  # teruskan ke modul lingkungan


def _panjang_kunci(obj):  # menghitung panjang kunci
    """Panjang kunci dalam byte: bytes apa adanya, kunci ECDSA privat 32 byte, publik 65 byte."""
    if obj is None:  # tidak ada kunci?
        return None  # tidak ada ukuran
    if isinstance(obj, (bytes, bytearray)):  # sudah bytes (kunci PQC)?
        return len(obj)  # ambil panjangnya
    if hasattr(obj, "private_numbers"):                      # kunci privat ECDSA
        return (obj.curve.key_size + 7) // 8  # bit diubah ke byte
    if hasattr(obj, "public_bytes"):                         # kunci publik ECDSA, titik tak termampatkan
        return len(obj.public_bytes(serialization.Encoding.X962,  # ubah ke byte lalu hitung
                                    serialization.PublicFormat.UncompressedPoint))  # format titik tak termampatkan
    return None  # jenis lain tidak dikenal


def ukuran_kunci(kunci):  # ukuran empat kunci
    """Ukuran keempat kunci dalam byte, untuk halaman Sign Image dan Performance Comparison."""
    return {"ecdsa_publik": _panjang_kunci(kunci.get("ecdsa_publik")),  # publik ECDSA
            "ecdsa_privat": _panjang_kunci(kunci.get("ecdsa_privat")),  # privat ECDSA
            "pqc_publik": _panjang_kunci(kunci.get("pqc_publik")),  # publik PQC
            "pqc_privat": _panjang_kunci(kunci.get("pqc_privat"))}  # privat PQC


def buat_citra_uji(jenis, data_bertanda, data_lain=None, parameter=None, kunci_ecdsa=None, *, jejak=None):  # membuat berkas uji sesuai pilihan
    """Membuat berkas uji dari citra bertanda tangan (halaman Status and Verification).

    jenis      : None/"tanpa" (tanpa gangguan), atau salah satu nama di MANIPULASI_CITRA /
                 MANIPULASI_TANDA_TANGAN
    data_lain  : byte berkas lain yang ditandatangani dengan kombinasi sama (untuk penukaran paket)
    parameter  : dict besar gangguan dari baca_parameter() (hanya manipulasi citra); None berarti
                 nilai tetap yang sama dengan pengujian fungsional
    kunci_ecdsa: kunci privat ECDSA pengirim, hanya untuk simulasi serangan kuantum
    Mengembalikan byte berkas JPEG hasil manipulasi. ValueError bila jenis tidak dikenal.
    """
    if jenis in (None, "", "tanpa"):  # tanpa gangguan?
        return data_bertanda  # berkas asli dikembalikan
    img = citra.buka_citra(data_bertanda)  # buka citra bertanda
    paket = citra.baca_paket(img)  # ambil paketnya
    if jenis in manipulasi.MANIPULASI_CITRA:  # termasuk manipulasi citra?
        fungsi = manipulasi.MANIPULASI_CITRA[jenis]
        data_uji = fungsi(img, paket, **(parameter or {}))
        if jejak is not None:
            jejak.append(("Scenario", "Simulator", f"manipulasi.{fungsi.__name__}()", "Prepared test image"))
        return data_uji
    if jenis == manipulasi.SERANGAN_KUANTUM:  # demo serangan kuantum?
        if kunci_ecdsa is None:  # kunci curian harus ada
            raise ValueError("Simulasi serangan kuantum membutuhkan kunci privat ECDSA pengirim")  # tolak
        data_uji = manipulasi.serangan_kunci_ecdsa_bocor(img, paket, kunci_ecdsa)
        if jejak is not None:
            jejak.append(("Scenario", "Simulator", "manipulasi.serangan_kunci_ecdsa_bocor()", "Prepared test image"))
        return data_uji
    if jenis in manipulasi.MANIPULASI_TANDA_TANGAN:  # termasuk manipulasi tanda tangan?
        paket_lain = citra.baca_paket(citra.buka_citra(data_lain)) if data_lain else None  # ambil paket citra lain bila ada
        fungsi = manipulasi.MANIPULASI_TANDA_TANGAN[jenis]
        data_uji = fungsi(img, paket, paket_citra_lain=paket_lain)
        if jejak is not None:
            jejak.append(("Scenario", "Simulator", f"manipulasi.{fungsi.__name__}()", "Prepared test image"))
        return data_uji
    raise ValueError(f"Jenis manipulasi tidak dikenal: {jenis}")  # pilihan tidak dikenal


def pratinjau(data, sisi=520):  # gambar kecil untuk browser
    """Gambar kecil (JPEG) untuk ditampilkan di peramban saja; berkas hasil tidak diubah."""
    img = Image.open(io.BytesIO(data))  # buka gambar
    img.thumbnail((sisi, sisi))  # perkecil
    if img.mode not in ("L", "RGB"):  # bukan abu-abu atau RGB?
        img = img.convert("L")  # ubah ke abu-abu
    buf = io.BytesIO()  # penampung
    img.save(buf, format="JPEG", quality=90)  # simpan sebagai JPEG
    return buf.getvalue()  # kembalikan byte


# ---------------------------------------------------------------- rincian gangguan
# Dipakai halaman Status and Verification untuk menunjukkan BAGIAN MANA yang diganggu dan
# SEBERAPA BANYAK perubahannya. Fungsi di sini hanya MENGUKUR berkas asal dan berkas uji;
# manipulasinya sendiri tetap dari manipulasi.py.

_MERAH_DASAR = 110          # piksel yang berubah sedikit pun langsung tampil merah di peta perbedaan
_PEMBESAR_BEDA = 8          # ditambah selisih x 8: selisih 18 tingkat ke atas tampil merah penuh
_ZOOM_SISI = 260            # ukuran gambar perbesaran (piksel layar)

SATU_PIKSEL = "Perubahan satu piksel"
BERCAK = "Penambahan objek (bercak) pada area paru"
KECERAHAN = "Perubahan kecerahan dan kontras"
POTONG = "Pemotongan (cropping)"
KOMPRESI = "Kompresi ulang JPEG"


def parameter_efektif(jenis, parameter, lebar, tinggi):  # parameter yang benar-benar dipakai
    """Parameter lengkap yang benar-benar dipakai: isian pengguna, sisanya nilai tetap pengujian.

    Satuan: piksel dan tingkat intensitas (0-255); posisi/ukuran bercak sebagai pecahan (0.30 = 30%).
    """
    p = dict(parameter or {})  # salin isian pengguna
    if jenis == SATU_PIKSEL:  # satu piksel?
        x, y = manipulasi.titik_satu_piksel(lebar, tinggi, p.get("x"), p.get("y"))  # tentukan titiknya
        return {"x": x, "y": y, "delta": p.get("delta", manipulasi.SATU_PIKSEL_DELTA)}  # titik dan besar perubahan
    if jenis == BERCAK:  # bercak?
        return {"posisi": tuple(p.get("posisi", manipulasi.ROI_POSISI)),  # posisi
                "ukuran": tuple(p.get("ukuran", manipulasi.ROI_UKURAN)),  # ukuran
                "delta": p.get("delta", manipulasi.ROI_DELTA)}  # besar perubahan
    if jenis == KECERAHAN:  # kecerahan?
        return {"delta": p.get("delta", manipulasi.KECERAHAN_DELTA), "regangkan": p.get("regangkan", True)}  # besar dan opsi regangkan
    if jenis == POTONG:  # pemotongan?
        return {k: p.get(k, manipulasi.POTONG_PIKSEL) for k in ("atas", "bawah", "kiri", "kanan")}  # jumlah piksel tiap sisi
    if jenis == KOMPRESI:  # kompresi?
        return {"kualitas": p.get("kualitas", manipulasi.JPEG_KUALITAS)}  # kualitas
    return {}  # selain itu tanpa parameter


def _angka(form, nama, bawah, atas, label, pecahan=False):  # membaca satu angka dari form
    """Membaca satu isian angka dari form dan memeriksa rentangnya. Isian kosong -> None."""
    teks = (form.get(nama) or "").strip()  # ambil teks isian
    if teks == "":  # kosong?
        return None  # kembalikan None
    try:  # coba ubah ke angka
        nilai = float(teks) if pecahan else int(teks)  # desimal atau bulat
    except ValueError:  # bukan angka
        raise ValueError(f"{label} must be a {'number' if pecahan else 'whole number'}.")  # tampilkan pesan
    if not bawah <= nilai <= atas:  # di luar rentang?
        raise ValueError(f"{label} must be between {bawah} and {atas}.")  # tampilkan pesan
    return nilai  # kembalikan angka


def baca_parameter(jenis, form, lebar, tinggi):  # membaca semua isian gangguan
    """Membaca pengaturan besar gangguan dari form halaman Status and Verification.

    Hanya isian yang diisi yang dipakai; isian kosong memakai nilai pengujian. Mengembalikan dict
    untuk buat_citra_uji(). Melempar ValueError (pesan berbahasa Inggris) bila isian tidak sah.
    """
    p = {}  # wadah parameter
    if jenis == SATU_PIKSEL:  # satu piksel
        x = _angka(form, "px_x", 0, lebar - 1, "Pixel x")  # koordinat x
        y = _angka(form, "px_y", 0, tinggi - 1, "Pixel y")  # koordinat y
        d = _angka(form, "px_delta", 1, 255, "Pixel change")  # besar perubahan
        p.update({k: v for k, v in (("x", x), ("y", y), ("delta", d)) if v is not None})  # simpan yang diisi saja
    elif jenis == BERCAK:  # bercak
        kiri = _angka(form, "sp_kiri", 0, 99, "Spot position from the left (%)", True)  # posisi dari kiri
        atas = _angka(form, "sp_atas", 0, 99, "Spot position from the top (%)", True)  # posisi dari atas
        lb = _angka(form, "sp_lebar", 0.1, 100, "Spot width (%)", True)  # lebar bercak
        tg = _angka(form, "sp_tinggi", 0.1, 100, "Spot height (%)", True)  # tinggi bercak
        d = _angka(form, "sp_delta", -255, 255, "Spot brightness change")  # besar perubahan
        bawaan_pos, bawaan_uk = manipulasi.ROI_POSISI, manipulasi.ROI_UKURAN  # nilai bawaan
        if kiri is not None or atas is not None:  # posisi diisi?
            p["posisi"] = (bawaan_pos[0] if kiri is None else kiri / 100,  # persen ke pecahan
                           bawaan_pos[1] if atas is None else atas / 100)
        if lb is not None or tg is not None:  # ukuran diisi?
            p["ukuran"] = (bawaan_uk[0] if lb is None else lb / 100,  # persen ke pecahan
                           bawaan_uk[1] if tg is None else tg / 100)
        if d is not None:  # perubahan diisi?
            if d == 0:  # nol tidak mengubah apa pun
                raise ValueError("Spot brightness change must not be 0.")  # tolak
            p["delta"] = d  # simpan
    elif jenis == KECERAHAN:  # kecerahan
        d = _angka(form, "kc_delta", -255, 255, "Brightness change")  # baca besar perubahan
        if d is not None:  # diisi?
            p["delta"] = d  # simpan
        if form.get("kc_regang_ada"):             # kotak centang ada di form yang dikirim
            p["regangkan"] = bool(form.get("kc_regang"))  # nilai kotak centang
    elif jenis == POTONG:  # pemotongan
        # batas tiap sisi mengikuti ukuran citra: paling sedikit 16 piksel harus tersisa
        batas = {"atas": tinggi - 16, "bawah": tinggi - 16, "kiri": lebar - 16, "kanan": lebar - 16}  # batas tiap sisi
        for sisi, label in (("atas", "top"), ("bawah", "bottom"), ("kiri", "left"), ("kanan", "right")):  # untuk empat sisi
            v = _angka(form, f"cr_{sisi}", 0, max(0, batas[sisi]), f"Crop {label}")  # baca jumlah potongan
            if v is not None:  # diisi?
                p[sisi] = v  # simpan
        e = parameter_efektif(POTONG, p, lebar, tinggi)  # lengkapi dengan nilai bawaan
        if lebar - e["kiri"] - e["kanan"] < 16 or tinggi - e["atas"] - e["bawah"] < 16:  # sisa gambar terlalu kecil?
            raise ValueError(f"Too much is cut: top + bottom may be at most {tinggi - 16} and "  # tolak dengan penjelasan
                             f"left + right at most {lebar - 16} pixels, so that at least 16 × 16 pixels "
                             f"remain (image size {lebar} × {tinggi}).")
    elif jenis == KOMPRESI:  # kompresi ulang
        q = _angka(form, "jp_kualitas", 1, 95, "JPEG quality")  # baca kualitas
        if q is not None:  # diisi?
            p["kualitas"] = q  # simpan
    return p  # kembalikan parameter


def _larik(data):  # JPEG ke array angka
    """Byte berkas JPEG -> larik NumPy int16 (tinggi, lebar) atau (tinggi, lebar, 3)."""
    img = Image.open(io.BytesIO(data))  # buka gambar
    if img.mode not in ("L", "RGB"):  # bukan abu-abu atau RGB?
        img = img.convert("L")  # ubah
    return np.asarray(img, dtype=np.int16)  # jadikan array


def _selaraskan(asal, uji, jenis, parameter=None):  # menyamakan ukuran untuk dibandingkan
    """Menyamakan ukuran larik asal dengan larik uji.

    Hanya pemotongan yang mengubah ukuran: berkas uji = asal tanpa sejumlah piksel di tiap sisi,
    jadi bagian asal yang bersesuaian diambil dengan geseran (atas, kiri) yang sama.
    Mengembalikan (asal_selaras, (geser_y, geser_x)) atau (None, None).
    """
    if asal.shape == uji.shape:  # ukuran sudah sama?
        return asal, (0, 0)  # tanpa geseran
    if jenis == POTONG:  # pemotongan?
        e = parameter_efektif(POTONG, parameter, asal.shape[1], asal.shape[0])  # ambil jumlah potongan
        gy, gx = e["atas"], e["kiri"]  # geseran dari atas dan kiri
        potong = asal[gy:gy + uji.shape[0], gx:gx + uji.shape[1]]  # ambil bagian yang bersesuaian
        if potong.shape == uji.shape:  # ukurannya cocok?
            return potong, (gy, gx)  # kembalikan
    return None, None  # tidak bisa disamakan


def _sasaran(jenis, lebar, tinggi, parameter=None):  # kotak yang sengaja diubah
    """Kotak (x0, y0, x1, y1) bagian citra yang SENGAJA diubah, dalam koordinat citra asal.

    None untuk manipulasi yang mengenai seluruh citra atau tidak mengubah piksel.
    """
    e = parameter_efektif(jenis, parameter, lebar, tinggi)  # parameter yang dipakai
    if jenis == SATU_PIKSEL:  # satu piksel?
        return e["x"], e["y"], e["x"] + 1, e["y"] + 1  # kotak 1x1
    if jenis == BERCAK:  # bercak?
        return manipulasi.kotak_bercak(lebar, tinggi, e["posisi"], e["ukuran"])  # kotak bercak
    if jenis == manipulasi.SERANGAN_KUANTUM:            # penyerang menambah bercak bawaan
        return manipulasi.kotak_bercak(lebar, tinggi)  # kotak bercak bawaan
    return None  # selain itu tidak ada kotak


def _beda_paket(paket_asal, daftar_uji):  # membandingkan isi dua paket
    """Membandingkan paket asal dengan paket di berkas uji, per bagian paket.

    Mengembalikan daftar dict {bagian, n_beda, panjang, posisi, sebelum, sesudah}; sebelum dan
    sesudah hanya diisi bila tepat satu byte berubah (contoh: satu byte tanda tangan dibalik).
    """
    if not daftar_uji or paket_asal is None:  # tidak ada yang dibandingkan?
        return []  # daftar kosong
    try:  # coba urai
        a, b = citra.urai_paket(paket_asal), citra.urai_paket(daftar_uji[0])  # urai keduanya
    except ValueError:  # rusak?
        return [{"bagian": "paket", "n_beda": None, "panjang": len(daftar_uji[0])}]  # laporkan paketnya saja
    hasil = []  # wadah hasil
    for bagian, x, y in (("hash", a.nilai_hash, b.nilai_hash), ("sig_ecdsa", a.sig_ecdsa, b.sig_ecdsa),  # bandingkan hash, sigma1,
                         ("sig_pqc", a.sig_pqc, b.sig_pqc)):  # dan sigma2
        if x == y:  # sama?
            continue  # lewati
        posisi = [i for i in range(min(len(x), len(y))) if x[i] != y[i]]  # posisi byte yang beda
        n_beda = len(posisi) + abs(len(x) - len(y))  # jumlah byte beda
        r = {"bagian": bagian, "n_beda": n_beda, "panjang": len(y), "posisi": posisi[0] if posisi else None}  # catat ringkasannya
        if n_beda == 1 and posisi:  # hanya satu byte beda?
            r["sebelum"], r["sesudah"] = x[posisi[0]], y[posisi[0]]  # catat nilai lama dan baru
        hasil.append(r)  # tambahkan ke hasil
    return hasil  # kembalikan


def rincian_gangguan(jenis, data_asal, data_uji, parameter=None):  # angka-angka rincian perubahan
    """Angka-angka perubahan dari berkas bertanda tangan (data_asal) ke berkas uji (data_uji).

    Mengembalikan dict:
      kelompok        : "tanpa", "citra", atau "ttd"
      param           : parameter yang benar-benar dipakai (parameter_efektif)
      lebar, tinggi   : ukuran citra asal; lebar_uji, tinggi_uji : ukuran citra uji
      sasaran         : kotak bagian yang sengaja diubah (koordinat citra asal) atau None
      piksel_beda     : banyak piksel yang nilainya berbeda dari citra asal (bagian yang bertumpuk)
      piksel_dibuang  : banyak piksel yang hilang karena pemotongan
      beda_maks, beda_rata : selisih intensitas terbesar dan rata-rata (0 sampai 255)
      titik           : untuk satu piksel: {x, y, sebelum, sesudah}
      rata_sebelum, rata_sesudah : rerata intensitas seluruh citra
      byte_asal, byte_uji : ukuran berkas; paket_asal_n, paket_uji_n : banyak paket di berkas
      paket_byte      : panjang paket asal (byte); paket_beda : hasil _beda_paket()
    """
    asal, uji = _larik(data_asal), _larik(data_uji)  # kedua citra jadi array
    tinggi, lebar = asal.shape[:2]  # ukuran citra asal
    r = {"kelompok": "tanpa" if jenis in (None, "", "tanpa") else  # kelompok gangguan
         "kuantum" if jenis == manipulasi.SERANGAN_KUANTUM else
         ("citra" if jenis in manipulasi.MANIPULASI_CITRA else "ttd"),
         "param": parameter_efektif(jenis, parameter, lebar, tinggi),
         "lebar": lebar, "tinggi": tinggi, "lebar_uji": uji.shape[1], "tinggi_uji": uji.shape[0],
         "sasaran": _sasaran(jenis, lebar, tinggi, parameter), "piksel_beda": None,
         "piksel_dibuang": lebar * tinggi - uji.shape[0] * uji.shape[1],
         "beda_maks": None, "beda_rata": None, "titik": None,
         "rata_sebelum": float(asal.mean()), "rata_sesudah": float(uji.mean()),
         "byte_asal": len(data_asal), "byte_uji": len(data_uji),
         "berkas_sama": data_asal == data_uji}

    selaras, _ = _selaraskan(asal, uji, jenis, parameter)  # samakan ukuran
    if selaras is not None:  # bisa dibandingkan?
        beda = np.abs(selaras - uji)  # selisih tiap piksel
        if beda.ndim == 3:  # citra berwarna?
            beda = beda.max(axis=2)  # ambil selisih terbesar antarkanal
        r["piksel_beda"] = int(np.count_nonzero(beda))  # jumlah piksel berubah
        r["beda_maks"] = int(beda.max())  # selisih terbesar
        r["beda_rata"] = float(beda.mean())  # selisih rata-rata
    if jenis == SATU_PIKSEL:  # satu piksel?
        x, y = r["param"]["x"], r["param"]["y"]  # koordinatnya
        r["titik"] = {"x": x, "y": y, "sebelum": int(np.max(asal[y, x])), "sesudah": int(np.max(uji[y, x]))}  # nilai sebelum dan sesudah

    paket_asal = citra.baca_paket(data_asal)  # paket asli
    daftar_uji = citra.baca_semua_paket(data_uji)  # paket di berkas uji
    r["paket_asal_n"] = 1 if paket_asal else 0  # jumlah paket asli
    r["paket_uji_n"] = len(daftar_uji)  # jumlah paket uji
    r["paket_byte"] = len(paket_asal) if paket_asal else 0  # panjang paket
    r["paket_beda"] = _beda_paket(paket_asal, daftar_uji)  # rincian beda paket
    return r  # kembalikan


def _ke_rgb(arr):  # abu-abu ke RGB
    """Larik intensitas -> larik RGB uint8."""
    arr = np.clip(arr, 0, 255).astype(np.uint8)  # batasi 0-255
    return np.stack([arr] * 3, axis=-1) if arr.ndim == 2 else arr  # gandakan jadi 3 kanal bila perlu


def _jpeg(img, kualitas=90):  # gambar ke byte JPEG
    buf = io.BytesIO()  # penampung
    img.save(buf, format="JPEG", quality=kualitas)  # simpan
    return buf.getvalue()  # kembalikan byte


def _tandai(img, kotak, skala, warna=(255, 196, 0)):  # menggambar penanda
    """Menggambar kotak penanda; kotak yang sangat kecil diberi lingkaran supaya terlihat."""
    gambar = ImageDraw.Draw(img)  # alat gambar
    x0, y0, x1, y1 = (v * skala for v in kotak)  # skalakan koordinat
    x1, y1 = max(x0 + 1, x1), max(y0 + 1, y1)  # minimal 1 piksel
    tebal = max(2, round(img.width / 260))  # tebal garis
    if (x1 - x0) < 12 and (y1 - y0) < 12:  # kotaknya sangat kecil?
        cx, cy, rad = (x0 + x1) / 2, (y0 + y1) / 2, max(10, img.width / 30)  # pusat dan jari-jari
        gambar.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), outline=warna, width=tebal)  # gambar lingkaran
    else:  # selain itu
        gambar.rectangle((x0 - tebal, y0 - tebal, x1 + tebal, y1 + tebal), outline=warna, width=tebal)  # gambar kotak


def pratinjau_ditandai(jenis, data_uji, parameter=None, sisi=520, ukuran_asal=None):  # pratinjau dengan penanda
    """Pratinjau citra yang diterima, dengan kotak/lingkaran di bagian yang sengaja diubah.

    ukuran_asal (lebar, tinggi) dipakai untuk menghitung sasaran; untuk manipulasi yang ditandai
    (satu piksel, bercak) ukurannya sama dengan citra yang diterima.
    """
    uji = _larik(data_uji)  # citra uji jadi array
    tinggi, lebar = uji.shape[:2]  # ukurannya
    img = Image.fromarray(_ke_rgb(uji))  # jadikan gambar RGB
    skala = min(sisi / lebar, sisi / tinggi, 1)  # faktor pengecilan
    img = img.resize((max(1, round(lebar * skala)), max(1, round(tinggi * skala))))  # ubah ukuran
    lebar_a, tinggi_a = ukuran_asal or (lebar, tinggi)  # ukuran acuan
    kotak = _sasaran(jenis, lebar_a, tinggi_a, parameter)  # cari kotak sasaran
    if kotak:  # ada?
        _tandai(img, kotak, skala)  # tandai
    return _jpeg(img)  # kembalikan JPEG


def peta_beda(jenis, data_asal, data_uji, parameter=None, sisi=520):  # peta perbedaan berwarna merah
    """Peta perbedaan seluruh citra: citra asal digelapkan, piksel yang berubah diberi warna merah.

    Piksel yang berubah sedikit pun tampil merah (_MERAH_DASAR), makin terang bila selisihnya besar.
    Pada pemotongan, tepi yang dibuang diberi merah penuh. Bagian sasaran diberi kotak kuning.
    """
    asal, uji = _larik(data_asal), _larik(data_uji)  # dua array
    tinggi, lebar = asal.shape[:2]  # ukuran asal
    dasar = asal.max(axis=2) if asal.ndim == 3 else asal  # versi abu-abu citra asal
    merah = np.zeros((tinggi, lebar), dtype=np.int32)  # lapisan merah kosong
    selaras, geser = _selaraskan(asal, uji, jenis, parameter)  # samakan ukuran
    if selaras is not None:  # bisa dibandingkan?
        beda = np.abs(selaras - uji)  # selisih piksel
        if beda.ndim == 3:  # berwarna?
            beda = beda.max(axis=2)  # selisih terbesar
        th, tw = uji.shape[:2]  # ukuran citra uji
        gy, gx = geser  # geseran
        # setiap piksel yang berubah (selisih >= 1) tampil merah; makin besar selisih, makin terang
        merah[gy:gy + th, gx:gx + tw] = np.where(beda > 0, _MERAH_DASAR + beda.astype(np.int32) * _PEMBESAR_BEDA, 0)
        if (th, tw) != (tinggi, lebar):             # tepi yang dibuang oleh pemotongan
            luar = np.ones((tinggi, lebar), dtype=bool)  # tandai semua sebagai luar
            luar[gy:gy + th, gx:gx + tw] = False  # kecuali yang tersisa
            merah[luar] = 255  # beri merah penuh
    merah = np.clip(merah, 0, 255)  # batasi 0-255
    gelap = (dasar.astype(np.int32) * 35) // 100  # gelapkan citra asal
    rgb = np.stack([np.maximum(gelap, merah), gelap, gelap], axis=-1).astype(np.uint8)  # gabungkan jadi RGB
    img = Image.fromarray(rgb)  # jadikan gambar
    skala = min(sisi / lebar, sisi / tinggi, 1)  # faktor pengecilan
    if skala < 1:  # perlu diperkecil?
        # MaxFilter sebelum diperkecil: piksel merah yang sendirian tidak hilang saat diperkecil
        ukuran_filter = max(3, int(1 / skala) | 1)  # ukuran filter ganjil
        img = img.filter(ImageFilter.MaxFilter(min(ukuran_filter, 9)))  # tebalkan titik merah
        img = img.resize((max(1, round(lebar * skala)), max(1, round(tinggi * skala))))  # perkecil
    kotak = _sasaran(jenis, lebar, tinggi, parameter)  # kotak sasaran
    if kotak:  # ada?
        _tandai(img, kotak, skala)  # tandai
    return _jpeg(img, 92)  # kembalikan JPEG


def _area_zoom(jenis, lebar, tinggi, parameter=None):  # memilih area yang diperbesar
    """Bagian kecil citra asal yang diperbesar: sekitar sasaran, tepi yang paling banyak dipotong,
    atau bagian tengah untuk manipulasi yang mengenai seluruh citra."""
    kotak = _sasaran(jenis, lebar, tinggi, parameter)  # kotak sasaran
    if jenis == SATU_PIKSEL:  # satu piksel?
        x, y = kotak[0], kotak[1]  # titiknya
        r = 7                                       # 15 x 15 piksel di sekitar titik
        return max(0, x - r), max(0, y - r), min(lebar, x + r + 1), min(tinggi, y + r + 1)  # area di sekitar titik
    if kotak:  # punya kotak (bercak)?
        x0, y0, x1, y1 = kotak  # sudut-sudutnya
        m = max(4, (x1 - x0) // 3)  # jarak tambahan
        return max(0, x0 - m), max(0, y0 - m), min(lebar, x1 + m), min(tinggi, y1 + m)  # kotak yang diperlebar
    if jenis == POTONG:  # pemotongan?
        e = parameter_efektif(POTONG, parameter, lebar, tinggi)  # jumlah potongan
        sisi, n = max(e.items(), key=lambda kv: kv[1])          # sisi yang paling banyak dipotong
        s = min(max(2 * n + 20, 40), lebar, tinggi)  # ukuran area
        cx, cy = (lebar - s) // 2, (tinggi - s) // 2  # posisi tengah
        return {"atas": (cx, 0, cx + s, s), "bawah": (cx, tinggi - s, cx + s, tinggi),  # pilih area sesuai sisi
                "kiri": (0, cy, s, cy + s), "kanan": (lebar - s, cy, lebar, cy + s)}[sisi]
    s = min(48, lebar, tinggi)  # selain itu ambil tengah
    return (lebar - s) // 2, (tinggi - s) // 2, (lebar - s) // 2 + s, (tinggi - s) // 2 + s  # kotak di tengah


def zoom(jenis, data_asal, data_uji, sisi_mana, parameter=None):  # memperbesar satu bagian
    """Perbesaran (nearest neighbour, tiap piksel jadi kotak) bagian yang sama dari citra asal
    ("asal") atau citra uji ("uji"). Koordinat mengikuti citra asal; pada pemotongan, bagian
    yang sudah dibuang dari citra uji diberi warna merah."""
    asal = _larik(data_asal)  # citra asal
    tinggi, lebar = asal.shape[:2]  # ukurannya
    x0, y0, x1, y1 = _area_zoom(jenis, lebar, tinggi, parameter)  # area yang diperbesar
    if sisi_mana == "asal":  # sisi asal?
        potong = _ke_rgb(asal[y0:y1, x0:x1])  # potong dari citra asal
    else:  # sisi uji
        uji = _larik(data_uji)  # citra uji
        _, geser = _selaraskan(asal, uji, jenis, parameter)  # cari geseran
        gy, gx = geser or (0, 0)  # geseran bawaan nol
        potong = np.zeros((y1 - y0, x1 - x0, 3), dtype=np.uint8)  # kanvas kosong
        potong[..., 0] = 200                        # dasar merah: bagian yang tidak ada lagi
        # bagian citra uji yang bersesuaian (koordinat citra asal dikurangi geseran pemotongan)
        ya, yb = max(y0, gy), min(y1, gy + uji.shape[0])  # batas atas-bawah yang bertumpuk
        xa, xb = max(x0, gx), min(x1, gx + uji.shape[1])  # batas kiri-kanan yang bertumpuk
        if yb > ya and xb > xa:  # ada bagian bertumpuk?
            potong[ya - y0:yb - y0, xa - x0:xb - x0] = _ke_rgb(uji[ya - gy:yb - gy, xa - gx:xb - gx])  # salin ke kanvas
    tinggi_z, lebar_z = potong.shape[:2]  # ukuran potongan
    skala = max(1, _ZOOM_SISI // max(lebar_z, tinggi_z))  # faktor perbesaran
    img = Image.fromarray(potong).resize((lebar_z * skala, tinggi_z * skala), Image.NEAREST)  # perbesar tanpa menghaluskan
    kotak = _sasaran(jenis, lebar, tinggi, parameter)  # kotak sasaran
    if kotak:  # ada?
        kx0, ky0, kx1, ky1 = kotak  # sudutnya
        gambar = ImageDraw.Draw(img)  # alat gambar
        tebal = 3 if jenis == SATU_PIKSEL else 2  # tebal garis
        gambar.rectangle(((kx0 - x0) * skala - tebal, (ky0 - y0) * skala - tebal,  # gambar kotak penanda
                          (kx1 - x0) * skala + tebal - 1, (ky1 - y0) * skala + tebal - 1),
                         outline=(255, 196, 0), width=tebal)
    return _jpeg(img, 95), (x0, y0, x1, y1), skala  # kembalikan gambar, area, skala


# ---------------------------------------------------------------- uji banyak citra sekaligus (batch)
# Dipakai bagian "Batch Test" di halaman Performance Comparison. Hasilnya untuk demonstrasi:
# setiap citra diproses SATU kali per kombinasi. Data penelitian Bab IV tetap dari uji_kinerja.py
# (30 citra x 10 pengulangan pada lingkungan terkontrol).

MAKS_BATCH_CITRA = 30          # sama dengan jumlah citra sampel penelitian
_EKSTENSI_JPEG = (".jpg", ".jpeg")


def baca_berkas_batch(berkas, *, maks_citra=MAKS_BATCH_CITRA, maks_byte=None, nama_dengan_folder=False,
                      hanya_belum_bertanda=False):
    """Baca JPEG dari unggahan atau ZIP tanpa mengekstrak arsip ke disk."""
    import zipfile
    from pathlib import PurePosixPath

    daftar, dilewati = [], []
    total_byte = 0

    def tambah(nama, ukuran, baca):
        nonlocal total_byte
        if len(daftar) >= maks_citra:
            dilewati.append((nama, f"more than {maks_citra} images"))
            return
        if maks_byte is not None and total_byte + ukuran > maks_byte:
            dilewati.append((nama, f"the batch exceeds {maks_byte // (1024 * 1024)} MB of uncompressed JPEG data"))
            return
        try:
            isi = baca()
        except (zipfile.BadZipFile, OSError, RuntimeError, NotImplementedError):
            dilewati.append((nama, "the ZIP entry cannot be read"))
            return
        total_byte += len(isi)
        try:
            img = citra.buka_citra(isi)
        except Exception:
            dilewati.append((nama, "the file cannot be read as a JPEG image"))
            return
        if hanya_belum_bertanda and ada_paket(img):
            dilewati.append((nama, "already signed; use Batch Verification"))
            return
        daftar.append((nama, isi))

    for nama, isi in berkas:
        if nama.lower().endswith(".zip"):
            try:
                with zipfile.ZipFile(io.BytesIO(isi)) as arsip:
                    for info in arsip.infolist():
                        bagian = PurePosixPath(info.filename.replace("\\", "/"))
                        if info.is_dir() or "__MACOSX" in bagian.parts or bagian.name.startswith("."):
                            continue
                        nama_entri = bagian.as_posix() if nama_dengan_folder else bagian.name
                        if bagian.suffix.lower() not in _EKSTENSI_JPEG:
                            dilewati.append((nama_entri, "not a JPEG file"))
                            continue
                        tambah(nama_entri, info.file_size, lambda: arsip.read(info))
            except zipfile.BadZipFile:
                dilewati.append((nama, "the ZIP file cannot be read"))
        elif nama.lower().endswith(_EKSTENSI_JPEG):
            tambah(nama, len(isi), lambda: isi)
        else:
            dilewati.append((nama, "not a JPEG or ZIP file"))
    return daftar, dilewati

def uji_batch(daftar_citra, daftar_kombinasi, progres=None, dibatalkan=None, simpan=None, *, jejak_batch=None):  # tanda tangan + verifikasi massal
    """Menandatangani lalu memverifikasi setiap citra dengan setiap kombinasi yang dipilih.

    daftar_citra     : [(nama, isi_bytes)] dari baca_berkas_batch()
    daftar_kombinasi : kode kombinasi, mis. ["ECDSA-P256+ML-DSA-44", ...]
    progres          : fungsi opsional progres(selesai, total, keterangan) untuk tampilan web
    dibatalkan       : fungsi opsional tanpa argumen; bila mengembalikan True, proses berhenti
    simpan           : dict opsional; bila diberikan, diisi
                       simpan["kunci_publik"] = {kombinasi: kunci_publik} dan
                       simpan["berkas"] = [(kombinasi, nama, jpeg_bertanda_bytes)],
                       agar citra bertanda tangan bisa diunduh lalu diverifikasi ulang (verifikasi_batch).
    Kunci dibangkitkan SATU kali per kombinasi (seperti satu sesi penandatangan).
    Mengembalikan (baris, keygen_ms): baris = satu dict per citra x kombinasi.
    """
    if simpan is not None:  # diminta menyimpan?
        simpan.setdefault("kunci_publik", {})  # siapkan wadah kunci publik
        simpan.setdefault("berkas", [])  # siapkan wadah berkas
    total = len(daftar_citra) * len(daftar_kombinasi)  # jumlah seluruh pekerjaan
    selesai, baris, keygen_ms = 0, [], {}  # penghitung dan wadah hasil
    for kombinasi in daftar_kombinasi:  # untuk tiap kombinasi
        if dibatalkan and dibatalkan():  # dihentikan pengguna?
            break  # keluar
        kunci, rinci = ukur_keygen_rinci(kombinasi)  # bangkitkan kunci sekali
        keygen_ms[kombinasi] = rinci["keygen_total_ms"]  # catat waktunya
        kunci_pub = {kombinasi: hybrid.kunci_publik_dari(kunci)}  # kunci publik untuk verifikasi
        if simpan is not None:  # diminta menyimpan?
            simpan["kunci_publik"][kombinasi] = kunci_pub[kombinasi]   # hanya kunci PUBLIK yang disimpan
        for nama, isi in daftar_citra:  # untuk tiap citra
            if dibatalkan and dibatalkan():  # dihentikan?
                break  # keluar
            if progres:  # ada pelapor progres?
                progres(selesai, total, f"{KOMBINASI[kombinasi]['label']} · {nama}")  # laporkan
            img = citra.buka_citra(isi)  # buka citra
            jejak = None
            if jejak_batch is not None:
                jejak = [("Open image", "Pillow", "Image.open() / Image.load()", "Opened batch image")]
            jpeg_ttd, info = tandatangani_citra(img, kunci, nama_berkas=nama, jejak=jejak)
            img_bertanda = citra.buka_citra(jpeg_ttd)
            if jejak is not None:
                jejak.append(("Verify", "Pillow", "Image.open() / Image.load()", "Opened signed JPEG"))
            cek = verifikasi_citra(img_bertanda, kunci_pub, jejak=jejak)
            if simpan is not None:  # diminta menyimpan?
                simpan["berkas"].append((kombinasi, nama, jpeg_ttd))  # simpan berkas bertanda
            baris.append({  # satu baris hasil
                "citra": nama,  # nama citra
                "kombinasi": kombinasi,  # kombinasi
                "status": cek["status"],  # VALID atau tidak
                "waktu_tanda_tangan_ms": info["waktu_tanda_tangan_ms"],     # penandatanganan (Tabel 2.7)
                "waktu_penandatanganan_total_ms": info["waktu_total_ms"],
                "waktu_cek_ttd_ms": cek["waktu_cek_ttd_ms"],                 # verifikasi (Tabel 2.7)
                "waktu_verifikasi_total_ms": cek["waktu_verifikasi_ms"],
                "sig_ecdsa_byte": info["ukuran_sig_ecdsa"],  # ukuran sigma1
                "sig_pqc_byte": info["ukuran_sig_pqc"],  # ukuran sigma2
                "file_asli_byte": info["ukuran_file_asli"],  # ukuran asli
                "pertambahan_file_byte": info["pertambahan_file"],  # tambahan ukuran
                "pertambahan_file_persen": (100.0 * info["pertambahan_file"] / info["ukuran_file_asli"]  # tambahan dalam persen
                                            if info["ukuran_file_asli"] else 0.0),
            })
            if jejak_batch is not None:
                jejak_batch.append({"nama": nama, "kombinasi": kombinasi, "status": cek["status"],
                                    "alasan": cek["alasan"], "jejak": jejak})
            selesai += 1  # hitung yang selesai
    if progres:  # ada pelapor?
        progres(selesai, total, "")  # laporan terakhir
    return baris, keygen_ms  # kembalikan hasil


def verifikasi_dengan_beberapa_kunci(img, daftar_sumber_kunci, *, jejak=None):  # verifikasi dengan beberapa kunci
    """Verifikasi satu citra dengan beberapa sumber kunci publik milik sesi yang sama.

    daftar_sumber_kunci : [{kode_kombinasi: kunci_publik}, ...], urut dari yang diutamakan.
    Satu kombinasi bisa punya dua pasangan kunci di sesi yang sama (dari halaman Sign Image
    dan dari Batch Test). Keduanya kunci milik penandatangan yang sama, jadi citra dinyatakan
    VALID bila cocok dengan salah satunya (seperti gantungan kunci / keyring).
    Aturan AND tidak berubah: untuk setiap pasangan kunci, ECDSA DAN PQC harus cocok.
    Bila tidak ada yang VALID, dikembalikan hasil gagal yang paling mungkin berasal dari kunci
    penandatangan yang BENAR, supaya alasan TIDAK VALID tetap sesuai Tabel 3.13:
      peringkat 2: sedikitnya satu tanda tangan cocok. Kunci yang salah hampir pasti membuat
                   kedua tanda tangan gagal, jadi hasil yang sebagian cocok (termasuk kondisi 6:
                   keduanya cocok tetapi hash di paket diubah) berasal dari kunci yang benar.
      peringkat 1: kunci untuk kombinasi itu ada, tetapi kedua tanda tangan gagal.
      peringkat 0: kunci untuk kombinasi itu tidak tersedia.
    Bila peringkatnya sama, yang dipilih hasil dari sumber yang lebih dulu.
    """
    tanpa_kunci = "Kunci publik untuk kombinasi ini tidak tersedia."  # pesan saat kunci tidak ada

    def peringkat(h):  # seberapa mungkin hasil gagal ini berasal dari kunci yang benar
        if h.get("ecdsa_cocok") or h.get("pqc_cocok"):  # sedikitnya satu tanda tangan cocok?
            return 2  # hampir pasti kunci yang benar
        return 0 if h["alasan"] == tanpa_kunci else 1  # kunci tidak ada, atau ada tetapi keduanya gagal

    cadangan, jejak_cadangan = None, None
    jumlah_sumber = 0
    for sumber in daftar_sumber_kunci:
        jumlah_sumber += 1
        percobaan = [] if jejak is not None else None
        h = verifikasi_citra(img, sumber, jejak=percobaan)
        if h["status"] == "VALID":
            cadangan, jejak_cadangan = h, percobaan
            break
        if cadangan is None or peringkat(h) > peringkat(cadangan):
            cadangan, jejak_cadangan = h, percobaan
    if cadangan is None:
        return verifikasi_citra(img, {}, jejak=jejak)
    if jejak is not None:
        jejak.append(("Verify", "Simulator", "verifikasi_dengan_beberapa_kunci()",
                      f"Key sources checked: {jumlah_sumber}. Showing the checks for the reported result."))
        jejak.extend(jejak_cadangan)
    return cadangan


def verifikasi_batch(daftar_citra, kunci_publik_per_kombinasi, *, rekam_jejak=False):  # verifikasi banyak citra
    """Memverifikasi sekumpulan citra bertanda tangan sekaligus (sisi penerima).

    daftar_citra               : [(nama, isi_bytes)] dari baca_berkas_batch()
    kunci_publik_per_kombinasi : {kode_kombinasi: kunci_publik}, ATAU daftar beberapa dict seperti
                                 itu (lihat verifikasi_dengan_beberapa_kunci); kombinasi tiap citra
                                 dibaca dari paketnya
    Setiap citra diperiksa dengan verifikasi_citra(), yaitu aturan AND yang sama dengan halaman
    Status and Verification: hash dihitung ulang dari berkas, lalu kedua tanda tangan dicek.
    Mengembalikan [(nama, hasil_verifikasi_citra)] dengan urutan sama seperti daftar_citra.
    """
    if isinstance(kunci_publik_per_kombinasi, dict):  # hanya satu sumber kunci?
        daftar_sumber = [kunci_publik_per_kombinasi]  # jadikan daftar
    else:  # sudah berupa daftar
        daftar_sumber = list(kunci_publik_per_kombinasi)  # salin
    hasil = []  # wadah hasil
    for nama, isi in daftar_citra:  # untuk tiap citra
        try:  # coba buka
            img = citra.buka_citra(isi)  # buka citra
        except Exception:                      # sudah dicek di baca_berkas_batch, dijaga sekali lagi
            continue  # lewati
        jejak = [("Open image", "Pillow", "Image.open() / Image.load()", "Opened batch image")] if rekam_jejak else None
        cek = verifikasi_dengan_beberapa_kunci(img, daftar_sumber, jejak=jejak)
        if rekam_jejak:
            cek["jejak"] = jejak
        hasil.append((nama, cek))
    return hasil  # kembalikan semua hasil
