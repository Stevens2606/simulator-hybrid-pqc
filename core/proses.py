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

import io
import time

from cryptography.hazmat.primitives import serialization
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from core import citra, hybrid, manipulasi
from core.kombinasi import KOMBINASI


def _ms(t_awal, t_akhir):
    return (t_akhir - t_awal) * 1000


def ukur_keygen_rinci(kombinasi):
    """Bangkitkan kunci; kembalikan (kunci, rincian waktu ECDSA, PQC, dan total)."""
    rinci = {}
    t0 = time.perf_counter()
    kunci = hybrid.bangkitkan_kunci(kombinasi, waktu=rinci)
    rinci["keygen_total_ms"] = _ms(t0, time.perf_counter())
    return kunci, rinci


def ukur_keygen(kombinasi):
    """Versi lama (dipakai app.py): kembalikan (kunci, waktu total ms)."""
    kunci, rinci = ukur_keygen_rinci(kombinasi)
    return kunci, rinci["keygen_total_ms"]


def tandatangani_citra(img, kunci, nama_berkas=None):
    """hash berkas -> tanda tangan ECDSA dan PQC -> paket biner -> ditanam di segmen APP15 JPEG.

    img harus dibuka dengan citra.buka_citra() dari berkas JPEG.
    nama_berkas: nama berkas asal yang dicatat di paket (bawaan: nama saat dibuka dari path).
    Mengembalikan (jpeg_bertanda_bytes, info).
    """
    nama = nama_berkas if nama_berkas is not None else getattr(img, "nama_berkas", "")
    t0 = time.perf_counter()

    # CATATAN SIDANG: urutan penandatanganan.
    #   1) H = SHA-256 byte berkas asli             (citra.hitung_hash)
    #   2) M = SHA-256(penanda|versi|kombinasi|nama berkas|H)  (citra.hitung_pesan)
    #   3) sigma1 = ECDSA(M), sigma2 = PQC(M)       (hybrid.tandatangani)
    #   4) paket biner disusun, lalu ditanam di segmen APP15 JPEG (citra.buat_paket, citra.simpan_citra)
    # Pembagian waktu: t0-t1 = langkah 1-2, t1-t2 = langkah 3, t2-t3 = langkah 4.
    nilai_hash = citra.hitung_hash(img)                                # H: hash byte berkas
    pesan = citra.hitung_pesan(kunci["kombinasi"], nama, nilai_hash)  # M: H + metadata paket
    t1 = time.perf_counter()

    rinci = {}
    sig_ecdsa, sig_pqc = hybrid.tandatangani(pesan, kunci, waktu=rinci)
    t2 = time.perf_counter()

    paket = citra.buat_paket(kunci["kombinasi"], nama, nilai_hash, sig_ecdsa, sig_pqc)
    jpeg_bertanda = citra.simpan_citra(img, paket)
    t3 = time.perf_counter()

    # berkas TANPA paket, sebagai pembanding pertambahan ukuran (tidak ikut diukur waktunya)
    ukuran_asli = citra.ukuran_tanpa_paket(img)

    info = {
        "kombinasi": kunci["kombinasi"],
        "nama_berkas": nama,
        "hash": nilai_hash.hex(),
        "pesan": pesan.hex(),
        "waktu_hash_ms": _ms(t0, t1),                     # hash berkas H + pesan M
        "waktu_ttd_ecdsa_ms": rinci["ttd_ecdsa_ms"],      # ECDSA murni
        "waktu_ttd_pqc_ms": rinci["ttd_pqc_ms"],          # pasca-kuantum murni
        "waktu_tanda_tangan_ms": _ms(t1, t2),             # seluruh langkah tanda tangan hybrid
        "waktu_simpan_ms": _ms(t2, t3),                   # buat paket biner + tanam ke JPEG
        "waktu_total_ms": _ms(t0, t3),                    # hash sampai JPEG bertanda jadi
        "ukuran_sig_ecdsa": len(sig_ecdsa),
        "ukuran_sig_pqc": len(sig_pqc),
        "ukuran_paket": len(paket),
        "ukuran_file_asli": ukuran_asli,
        "ukuran_file_bertanda": len(jpeg_bertanda),
        "pertambahan_file": len(jpeg_bertanda) - ukuran_asli,
    }
    return jpeg_bertanda, info


def _keterangan(hash_tersimpan, hash_dihitung):
    """Penjelasan tambahan untuk citra TIDAK VALID; tidak memengaruhi status."""
    if hash_tersimpan == hash_dihitung:
        return ("Isi berkas sama dengan saat ditandatangani; yang tidak cocok adalah tanda tangan, "
                "kunci penandatangan, atau data lain di dalam paket.")
    return ("Hash berkas berbeda dengan hash yang tercatat di paket: isi berkas berubah sejak "
            "ditandatangani, paket berasal dari berkas lain, atau isi paket diubah.")


def verifikasi_citra(img, kunci_publik_per_kombinasi):
    """Mengembalikan dict berisi 'status' (VALID / TIDAK VALID), 'alasan', keterangan, dan waktu.

    kunci_publik_per_kombinasi: {kode_kombinasi: kunci_publik}
    Waktu rinci (baca+hash, ECDSA, PQC) bernilai None bila tanda tangan tidak sempat dicek.
    """
    t0 = time.perf_counter()
    hasil = {"status": "TIDAK VALID", "alasan": "", "keterangan": "", "kombinasi": None,
             "nama_berkas_asal": None, "hash_tersimpan": None, "hash_dihitung": None,
             "ecdsa_cocok": None, "pqc_cocok": None,
             "waktu_baca_hash_ms": None, "waktu_cek_ttd_ms": None,
             "waktu_verifikasi_ecdsa_ms": None, "waktu_verifikasi_pqc_ms": None}

    # CATATAN SIDANG: urutan pemeriksaan verifikasi. Status awal selalu TIDAK VALID; hanya satu jalur yang
    # menghasilkan VALID. Urutannya:
    #   a) tidak ada paket                      -> TIDAK VALID
    #   b) lebih dari satu paket                -> TIDAK VALID
    #   c) paket tidak bisa diurai (rusak)      -> TIDAK VALID
    #   d) kunci publik kombinasi itu tidak ada -> TIDAK VALID
    #   e) hitung H' dan M' dari berkas yang DITERIMA, lalu periksa sigma1, sigma2, dan H tersimpan == H'
    # Variabel hasil (dict) berisi status, alasan, hash_tersimpan (dari paket), hash_dihitung (H'),
    # ecdsa_cocok, pqc_cocok, dan waktu-waktunya.
    daftar_paket = citra.baca_semua_paket(img)
    paket = daftar_paket[0] if len(daftar_paket) == 1 else None

    if not daftar_paket:
        hasil["alasan"] = "Tanda tangan tidak ditemukan pada citra."
    elif len(daftar_paket) > 1:
        hasil["alasan"] = "Ditemukan lebih dari satu paket tanda tangan."
    else:
        try:
            isi = citra.urai_paket(paket)
        except Exception:
            isi = None
            hasil["alasan"] = "Paket tanda tangan rusak atau tidak lengkap."

        if isi is not None:
            hasil["kombinasi"] = isi.kombinasi
            hasil["nama_berkas_asal"] = isi.nama_berkas
            hasil["hash_tersimpan"] = isi.nilai_hash.hex()
            kunci_publik = kunci_publik_per_kombinasi.get(isi.kombinasi)

            if kunci_publik is None:
                hasil["alasan"] = "Kunci publik untuk kombinasi ini tidak tersedia."
            else:
                nilai_hash = citra.hitung_hash(img)          # H' dihitung ulang, BUKAN hash dari paket
                # M' disusun dari nama di paket + H'. Nama yang diubah -> M' beda -> tanda tangan gagal.
                pesan = citra.hitung_pesan(isi.kombinasi, isi.nama_berkas, nilai_hash)
                hash_sesuai = isi.nilai_hash == nilai_hash    # hash yang tercatat harus sama dengan H'
                t1 = time.perf_counter()

                rinci = {}
                cek = hybrid.verifikasi(pesan, isi.sig_ecdsa, isi.sig_pqc, kunci_publik, waktu=rinci)
                t2 = time.perf_counter()

                hasil["waktu_baca_hash_ms"] = _ms(t0, t1)          # baca paket + urai + hitung hash ulang
                hasil["waktu_cek_ttd_ms"] = _ms(t1, t2)            # seluruh langkah cek dua tanda tangan
                hasil["waktu_verifikasi_ecdsa_ms"] = rinci["verifikasi_ecdsa_ms"]
                hasil["waktu_verifikasi_pqc_ms"] = rinci["verifikasi_pqc_ms"]
                hasil["hash_dihitung"] = nilai_hash.hex()
                hasil["ecdsa_cocok"] = cek["ecdsa"]
                hasil["pqc_cocok"] = cek["pqc"]

                # CATATAN SIDANG: keputusan akhir: VALID = sigma1 cocok AND sigma2 cocok AND hash di paket == H'.
                # Pemeriksaan hash tersimpan perlu dipisah: M' disusun dari H' (hasil hitung ulang), bukan dari hash
                # di paket. Jadi bila penyerang hanya mengubah nilai hash di paket, kedua tanda tangan tetap cocok
                # terhadap M', dan perubahan itu baru ketahuan lewat perbandingan hash_sesuai.
                if cek["valid"] and hash_sesuai:
                    hasil["status"] = "VALID"
                    hasil["alasan"] = "Citra asli dan tidak berubah sejak ditandatangani."
                elif cek["valid"]:
                    # kedua tanda tangan cocok untuk berkas ini, tetapi nilai hash di paket diubah
                    hasil["alasan"] = "Nilai hash yang tercatat di paket telah diubah."
                else:
                    if not cek["ecdsa"] and not cek["pqc"]:
                        hasil["alasan"] = "Kedua tanda tangan tidak cocok: citra telah berubah atau tanda tangan tidak sah."
                    else:
                        gagal = "ECDSA" if not cek["ecdsa"] else "pasca-kuantum"
                        hasil["alasan"] = f"Tanda tangan {gagal} tidak cocok."
                    hasil["keterangan"] = _keterangan(isi.nilai_hash, nilai_hash)

    hasil["waktu_verifikasi_ms"] = _ms(t0, time.perf_counter())   # total verifikasi
    return hasil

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


def buka_citra(data):
    """Membuka byte berkas JPEG menjadi objek citra (melempar galat bila bukan citra)."""
    return citra.buka_citra(data)


def hash_hex(sumber):
    """Nilai hash SHA-256 berkas (di luar segmen paket) dalam heksadesimal, untuk ditampilkan."""
    return citra.hitung_hash(sumber).hex()


def ada_paket(sumber):
    """True bila berkas memuat paket tanda tangan."""
    return citra.baca_paket(sumber) is not None


def info_paket(sumber):
    """Isi paket untuk ditampilkan: dict, atau None bila paket tidak ada atau rusak."""
    paket = citra.baca_paket(sumber)
    if paket is None:
        return None
    try:
        isi = citra.urai_paket(paket)
    except ValueError:
        return None
    return {"kombinasi": isi.kombinasi, "nama_berkas": isi.nama_berkas, "hash": isi.nilai_hash.hex(),
            "sig_ecdsa": len(isi.sig_ecdsa), "sig_pqc": len(isi.sig_pqc)}


def kunci_publik(kunci_per_kombinasi):
    """{kombinasi: pasangan kunci} -> {kombinasi: kunci publik saja}. Kunci privat tidak ikut."""
    return {k: hybrid.kunci_publik_dari(v) for k, v in kunci_per_kombinasi.items()}


def _panjang_kunci(obj):
    """Panjang kunci dalam byte: bytes apa adanya, kunci ECDSA privat 32 byte, publik 65 byte."""
    if obj is None:
        return None
    if isinstance(obj, (bytes, bytearray)):
        return len(obj)
    if hasattr(obj, "private_numbers"):                      # kunci privat ECDSA
        return (obj.curve.key_size + 7) // 8
    if hasattr(obj, "public_bytes"):                         # kunci publik ECDSA, titik tak termampatkan
        return len(obj.public_bytes(serialization.Encoding.X962,
                                    serialization.PublicFormat.UncompressedPoint))
    return None


def ukuran_kunci(kunci):
    """Ukuran keempat kunci dalam byte, untuk halaman Sign Image dan Performance Comparison."""
    return {"ecdsa_publik": _panjang_kunci(kunci.get("ecdsa_publik")),
            "ecdsa_privat": _panjang_kunci(kunci.get("ecdsa_privat")),
            "pqc_publik": _panjang_kunci(kunci.get("pqc_publik")),
            "pqc_privat": _panjang_kunci(kunci.get("pqc_privat"))}


def buat_citra_uji(jenis, data_bertanda, data_lain=None, parameter=None, kunci_ecdsa=None):
    """Membuat berkas uji dari citra bertanda tangan (halaman Status and Verification).

    jenis      : None/"tanpa" (tanpa gangguan), atau salah satu nama di MANIPULASI_CITRA /
                 MANIPULASI_TANDA_TANGAN
    data_lain  : byte berkas lain yang ditandatangani dengan kombinasi sama (untuk penukaran paket)
    parameter  : dict besar gangguan dari baca_parameter() (hanya manipulasi citra); None berarti
                 nilai tetap yang sama dengan pengujian fungsional
    kunci_ecdsa: kunci privat ECDSA pengirim, hanya untuk simulasi serangan kuantum
    Mengembalikan byte berkas JPEG hasil manipulasi. ValueError bila jenis tidak dikenal.
    """
    if jenis in (None, "", "tanpa"):
        return data_bertanda
    img = citra.buka_citra(data_bertanda)
    paket = citra.baca_paket(img)
    if jenis in manipulasi.MANIPULASI_CITRA:
        return manipulasi.MANIPULASI_CITRA[jenis](img, paket, **(parameter or {}))
    if jenis == manipulasi.SERANGAN_KUANTUM:
        if kunci_ecdsa is None:
            raise ValueError("Simulasi serangan kuantum membutuhkan kunci privat ECDSA pengirim")
        return manipulasi.serangan_kunci_ecdsa_bocor(img, paket, kunci_ecdsa)
    if jenis in manipulasi.MANIPULASI_TANDA_TANGAN:
        paket_lain = citra.baca_paket(citra.buka_citra(data_lain)) if data_lain else None
        return manipulasi.MANIPULASI_TANDA_TANGAN[jenis](img, paket, paket_citra_lain=paket_lain)
    raise ValueError(f"Jenis manipulasi tidak dikenal: {jenis}")


def pratinjau(data, sisi=520):
    """Gambar kecil (JPEG) untuk ditampilkan di peramban saja; berkas hasil tidak diubah."""
    img = Image.open(io.BytesIO(data))
    img.thumbnail((sisi, sisi))
    if img.mode not in ("L", "RGB"):
        img = img.convert("L")
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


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


def parameter_efektif(jenis, parameter, lebar, tinggi):
    """Parameter lengkap yang benar-benar dipakai: isian pengguna, sisanya nilai tetap pengujian.

    Satuan: piksel dan tingkat intensitas (0-255); posisi/ukuran bercak sebagai pecahan (0.30 = 30%).
    """
    p = dict(parameter or {})
    if jenis == SATU_PIKSEL:
        x, y = manipulasi.titik_satu_piksel(lebar, tinggi, p.get("x"), p.get("y"))
        return {"x": x, "y": y, "delta": p.get("delta", manipulasi.SATU_PIKSEL_DELTA)}
    if jenis == BERCAK:
        return {"posisi": tuple(p.get("posisi", manipulasi.ROI_POSISI)),
                "ukuran": tuple(p.get("ukuran", manipulasi.ROI_UKURAN)),
                "delta": p.get("delta", manipulasi.ROI_DELTA)}
    if jenis == KECERAHAN:
        return {"delta": p.get("delta", manipulasi.KECERAHAN_DELTA), "regangkan": p.get("regangkan", True)}
    if jenis == POTONG:
        return {k: p.get(k, manipulasi.POTONG_PIKSEL) for k in ("atas", "bawah", "kiri", "kanan")}
    if jenis == KOMPRESI:
        return {"kualitas": p.get("kualitas", manipulasi.JPEG_KUALITAS)}
    return {}


def _angka(form, nama, bawah, atas, label, pecahan=False):
    """Membaca satu isian angka dari form dan memeriksa rentangnya. Isian kosong -> None."""
    teks = (form.get(nama) or "").strip()
    if teks == "":
        return None
    try:
        nilai = float(teks) if pecahan else int(teks)
    except ValueError:
        raise ValueError(f"{label} must be a {'number' if pecahan else 'whole number'}.")
    if not bawah <= nilai <= atas:
        raise ValueError(f"{label} must be between {bawah} and {atas}.")
    return nilai


def baca_parameter(jenis, form, lebar, tinggi):
    """Membaca pengaturan besar gangguan dari form halaman Status and Verification.

    Hanya isian yang diisi yang dipakai; isian kosong memakai nilai pengujian. Mengembalikan dict
    untuk buat_citra_uji(). Melempar ValueError (pesan berbahasa Inggris) bila isian tidak sah.
    """
    p = {}
    if jenis == SATU_PIKSEL:
        x = _angka(form, "px_x", 0, lebar - 1, "Pixel x")
        y = _angka(form, "px_y", 0, tinggi - 1, "Pixel y")
        d = _angka(form, "px_delta", 1, 255, "Pixel change")
        p.update({k: v for k, v in (("x", x), ("y", y), ("delta", d)) if v is not None})
    elif jenis == BERCAK:
        kiri = _angka(form, "sp_kiri", 0, 99, "Spot position from the left (%)", True)
        atas = _angka(form, "sp_atas", 0, 99, "Spot position from the top (%)", True)
        lb = _angka(form, "sp_lebar", 0.1, 100, "Spot width (%)", True)
        tg = _angka(form, "sp_tinggi", 0.1, 100, "Spot height (%)", True)
        d = _angka(form, "sp_delta", -255, 255, "Spot brightness change")
        bawaan_pos, bawaan_uk = manipulasi.ROI_POSISI, manipulasi.ROI_UKURAN
        if kiri is not None or atas is not None:
            p["posisi"] = (bawaan_pos[0] if kiri is None else kiri / 100,
                           bawaan_pos[1] if atas is None else atas / 100)
        if lb is not None or tg is not None:
            p["ukuran"] = (bawaan_uk[0] if lb is None else lb / 100,
                           bawaan_uk[1] if tg is None else tg / 100)
        if d is not None:
            if d == 0:
                raise ValueError("Spot brightness change must not be 0.")
            p["delta"] = d
    elif jenis == KECERAHAN:
        d = _angka(form, "kc_delta", -255, 255, "Brightness change")
        if d is not None:
            p["delta"] = d
        if form.get("kc_regang_ada"):             # kotak centang ada di form yang dikirim
            p["regangkan"] = bool(form.get("kc_regang"))
    elif jenis == POTONG:
        # batas tiap sisi mengikuti ukuran citra: paling sedikit 16 piksel harus tersisa
        batas = {"atas": tinggi - 16, "bawah": tinggi - 16, "kiri": lebar - 16, "kanan": lebar - 16}
        for sisi, label in (("atas", "top"), ("bawah", "bottom"), ("kiri", "left"), ("kanan", "right")):
            v = _angka(form, f"cr_{sisi}", 0, max(0, batas[sisi]), f"Crop {label}")
            if v is not None:
                p[sisi] = v
        e = parameter_efektif(POTONG, p, lebar, tinggi)
        if lebar - e["kiri"] - e["kanan"] < 16 or tinggi - e["atas"] - e["bawah"] < 16:
            raise ValueError(f"Too much is cut: top + bottom may be at most {tinggi - 16} and "
                             f"left + right at most {lebar - 16} pixels, so that at least 16 × 16 pixels "
                             f"remain (image size {lebar} × {tinggi}).")
    elif jenis == KOMPRESI:
        q = _angka(form, "jp_kualitas", 1, 95, "JPEG quality")
        if q is not None:
            p["kualitas"] = q
    return p


def _larik(data):
    """Byte berkas JPEG -> larik NumPy int16 (tinggi, lebar) atau (tinggi, lebar, 3)."""
    img = Image.open(io.BytesIO(data))
    if img.mode not in ("L", "RGB"):
        img = img.convert("L")
    return np.asarray(img, dtype=np.int16)


def _selaraskan(asal, uji, jenis, parameter=None):
    """Menyamakan ukuran larik asal dengan larik uji.

    Hanya pemotongan yang mengubah ukuran: berkas uji = asal tanpa sejumlah piksel di tiap sisi,
    jadi bagian asal yang bersesuaian diambil dengan geseran (atas, kiri) yang sama.
    Mengembalikan (asal_selaras, (geser_y, geser_x)) atau (None, None).
    """
    if asal.shape == uji.shape:
        return asal, (0, 0)
    if jenis == POTONG:
        e = parameter_efektif(POTONG, parameter, asal.shape[1], asal.shape[0])
        gy, gx = e["atas"], e["kiri"]
        potong = asal[gy:gy + uji.shape[0], gx:gx + uji.shape[1]]
        if potong.shape == uji.shape:
            return potong, (gy, gx)
    return None, None


def _sasaran(jenis, lebar, tinggi, parameter=None):
    """Kotak (x0, y0, x1, y1) bagian citra yang SENGAJA diubah, dalam koordinat citra asal.

    None untuk manipulasi yang mengenai seluruh citra atau tidak mengubah piksel.
    """
    e = parameter_efektif(jenis, parameter, lebar, tinggi)
    if jenis == SATU_PIKSEL:
        return e["x"], e["y"], e["x"] + 1, e["y"] + 1
    if jenis == BERCAK:
        return manipulasi.kotak_bercak(lebar, tinggi, e["posisi"], e["ukuran"])
    if jenis == manipulasi.SERANGAN_KUANTUM:            # penyerang menambah bercak bawaan
        return manipulasi.kotak_bercak(lebar, tinggi)
    return None


def _beda_paket(paket_asal, daftar_uji):
    """Membandingkan paket asal dengan paket di berkas uji, per bagian paket.

    Mengembalikan daftar dict {bagian, n_beda, panjang, posisi, sebelum, sesudah}; sebelum dan
    sesudah hanya diisi bila tepat satu byte berubah (contoh: satu byte tanda tangan dibalik).
    """
    if not daftar_uji or paket_asal is None:
        return []
    try:
        a, b = citra.urai_paket(paket_asal), citra.urai_paket(daftar_uji[0])
    except ValueError:
        return [{"bagian": "paket", "n_beda": None, "panjang": len(daftar_uji[0])}]
    hasil = []
    for bagian, x, y in (("hash", a.nilai_hash, b.nilai_hash), ("sig_ecdsa", a.sig_ecdsa, b.sig_ecdsa),
                         ("sig_pqc", a.sig_pqc, b.sig_pqc)):
        if x == y:
            continue
        posisi = [i for i in range(min(len(x), len(y))) if x[i] != y[i]]
        n_beda = len(posisi) + abs(len(x) - len(y))
        r = {"bagian": bagian, "n_beda": n_beda, "panjang": len(y), "posisi": posisi[0] if posisi else None}
        if n_beda == 1 and posisi:
            r["sebelum"], r["sesudah"] = x[posisi[0]], y[posisi[0]]
        hasil.append(r)
    return hasil


def rincian_gangguan(jenis, data_asal, data_uji, parameter=None):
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
    asal, uji = _larik(data_asal), _larik(data_uji)
    tinggi, lebar = asal.shape[:2]
    r = {"kelompok": "tanpa" if jenis in (None, "", "tanpa") else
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

    selaras, _ = _selaraskan(asal, uji, jenis, parameter)
    if selaras is not None:
        beda = np.abs(selaras - uji)
        if beda.ndim == 3:
            beda = beda.max(axis=2)
        r["piksel_beda"] = int(np.count_nonzero(beda))
        r["beda_maks"] = int(beda.max())
        r["beda_rata"] = float(beda.mean())
    if jenis == SATU_PIKSEL:
        x, y = r["param"]["x"], r["param"]["y"]
        r["titik"] = {"x": x, "y": y, "sebelum": int(np.max(asal[y, x])), "sesudah": int(np.max(uji[y, x]))}

    paket_asal = citra.baca_paket(data_asal)
    daftar_uji = citra.baca_semua_paket(data_uji)
    r["paket_asal_n"] = 1 if paket_asal else 0
    r["paket_uji_n"] = len(daftar_uji)
    r["paket_byte"] = len(paket_asal) if paket_asal else 0
    r["paket_beda"] = _beda_paket(paket_asal, daftar_uji)
    return r


def _ke_rgb(arr):
    """Larik intensitas -> larik RGB uint8."""
    arr = np.clip(arr, 0, 255).astype(np.uint8)
    return np.stack([arr] * 3, axis=-1) if arr.ndim == 2 else arr


def _jpeg(img, kualitas=90):
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=kualitas)
    return buf.getvalue()


def _tandai(img, kotak, skala, warna=(255, 196, 0)):
    """Menggambar kotak penanda; kotak yang sangat kecil diberi lingkaran supaya terlihat."""
    gambar = ImageDraw.Draw(img)
    x0, y0, x1, y1 = (v * skala for v in kotak)
    x1, y1 = max(x0 + 1, x1), max(y0 + 1, y1)
    tebal = max(2, round(img.width / 260))
    if (x1 - x0) < 12 and (y1 - y0) < 12:
        cx, cy, rad = (x0 + x1) / 2, (y0 + y1) / 2, max(10, img.width / 30)
        gambar.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), outline=warna, width=tebal)
    else:
        gambar.rectangle((x0 - tebal, y0 - tebal, x1 + tebal, y1 + tebal), outline=warna, width=tebal)


def pratinjau_ditandai(jenis, data_uji, parameter=None, sisi=520, ukuran_asal=None):
    """Pratinjau citra yang diterima, dengan kotak/lingkaran di bagian yang sengaja diubah.

    ukuran_asal (lebar, tinggi) dipakai untuk menghitung sasaran; untuk manipulasi yang ditandai
    (satu piksel, bercak) ukurannya sama dengan citra yang diterima.
    """
    uji = _larik(data_uji)
    tinggi, lebar = uji.shape[:2]
    img = Image.fromarray(_ke_rgb(uji))
    skala = min(sisi / lebar, sisi / tinggi, 1)
    img = img.resize((max(1, round(lebar * skala)), max(1, round(tinggi * skala))))
    lebar_a, tinggi_a = ukuran_asal or (lebar, tinggi)
    kotak = _sasaran(jenis, lebar_a, tinggi_a, parameter)
    if kotak:
        _tandai(img, kotak, skala)
    return _jpeg(img)


def peta_beda(jenis, data_asal, data_uji, parameter=None, sisi=520):
    """Peta perbedaan seluruh citra: citra asal digelapkan, piksel yang berubah diberi warna merah.

    Piksel yang berubah sedikit pun tampil merah (_MERAH_DASAR), makin terang bila selisihnya besar.
    Pada pemotongan, tepi yang dibuang diberi merah penuh. Bagian sasaran diberi kotak kuning.
    """
    asal, uji = _larik(data_asal), _larik(data_uji)
    tinggi, lebar = asal.shape[:2]
    dasar = asal.max(axis=2) if asal.ndim == 3 else asal
    merah = np.zeros((tinggi, lebar), dtype=np.int32)
    selaras, geser = _selaraskan(asal, uji, jenis, parameter)
    if selaras is not None:
        beda = np.abs(selaras - uji)
        if beda.ndim == 3:
            beda = beda.max(axis=2)
        th, tw = uji.shape[:2]
        gy, gx = geser
        # setiap piksel yang berubah (selisih >= 1) tampil merah; makin besar selisih, makin terang
        merah[gy:gy + th, gx:gx + tw] = np.where(beda > 0, _MERAH_DASAR + beda.astype(np.int32) * _PEMBESAR_BEDA, 0)
        if (th, tw) != (tinggi, lebar):             # tepi yang dibuang oleh pemotongan
            luar = np.ones((tinggi, lebar), dtype=bool)
            luar[gy:gy + th, gx:gx + tw] = False
            merah[luar] = 255
    merah = np.clip(merah, 0, 255)
    gelap = (dasar.astype(np.int32) * 35) // 100
    rgb = np.stack([np.maximum(gelap, merah), gelap, gelap], axis=-1).astype(np.uint8)
    img = Image.fromarray(rgb)
    skala = min(sisi / lebar, sisi / tinggi, 1)
    if skala < 1:
        # MaxFilter sebelum diperkecil: piksel merah yang sendirian tidak hilang saat diperkecil
        ukuran_filter = max(3, int(1 / skala) | 1)
        img = img.filter(ImageFilter.MaxFilter(min(ukuran_filter, 9)))
        img = img.resize((max(1, round(lebar * skala)), max(1, round(tinggi * skala))))
    kotak = _sasaran(jenis, lebar, tinggi, parameter)
    if kotak:
        _tandai(img, kotak, skala)
    return _jpeg(img, 92)


def _area_zoom(jenis, lebar, tinggi, parameter=None):
    """Bagian kecil citra asal yang diperbesar: sekitar sasaran, tepi yang paling banyak dipotong,
    atau bagian tengah untuk manipulasi yang mengenai seluruh citra."""
    kotak = _sasaran(jenis, lebar, tinggi, parameter)
    if jenis == SATU_PIKSEL:
        x, y = kotak[0], kotak[1]
        r = 7                                       # 15 x 15 piksel di sekitar titik
        return max(0, x - r), max(0, y - r), min(lebar, x + r + 1), min(tinggi, y + r + 1)
    if kotak:
        x0, y0, x1, y1 = kotak
        m = max(4, (x1 - x0) // 3)
        return max(0, x0 - m), max(0, y0 - m), min(lebar, x1 + m), min(tinggi, y1 + m)
    if jenis == POTONG:
        e = parameter_efektif(POTONG, parameter, lebar, tinggi)
        sisi, n = max(e.items(), key=lambda kv: kv[1])          # sisi yang paling banyak dipotong
        s = min(max(2 * n + 20, 40), lebar, tinggi)
        cx, cy = (lebar - s) // 2, (tinggi - s) // 2
        return {"atas": (cx, 0, cx + s, s), "bawah": (cx, tinggi - s, cx + s, tinggi),
                "kiri": (0, cy, s, cy + s), "kanan": (lebar - s, cy, lebar, cy + s)}[sisi]
    s = min(48, lebar, tinggi)
    return (lebar - s) // 2, (tinggi - s) // 2, (lebar - s) // 2 + s, (tinggi - s) // 2 + s


def zoom(jenis, data_asal, data_uji, sisi_mana, parameter=None):
    """Perbesaran (nearest neighbour, tiap piksel jadi kotak) bagian yang sama dari citra asal
    ("asal") atau citra uji ("uji"). Koordinat mengikuti citra asal; pada pemotongan, bagian
    yang sudah dibuang dari citra uji diberi warna merah."""
    asal = _larik(data_asal)
    tinggi, lebar = asal.shape[:2]
    x0, y0, x1, y1 = _area_zoom(jenis, lebar, tinggi, parameter)
    if sisi_mana == "asal":
        potong = _ke_rgb(asal[y0:y1, x0:x1])
    else:
        uji = _larik(data_uji)
        _, geser = _selaraskan(asal, uji, jenis, parameter)
        gy, gx = geser or (0, 0)
        potong = np.zeros((y1 - y0, x1 - x0, 3), dtype=np.uint8)
        potong[..., 0] = 200                        # dasar merah: bagian yang tidak ada lagi
        # bagian citra uji yang bersesuaian (koordinat citra asal dikurangi geseran pemotongan)
        ya, yb = max(y0, gy), min(y1, gy + uji.shape[0])
        xa, xb = max(x0, gx), min(x1, gx + uji.shape[1])
        if yb > ya and xb > xa:
            potong[ya - y0:yb - y0, xa - x0:xb - x0] = _ke_rgb(uji[ya - gy:yb - gy, xa - gx:xb - gx])
    tinggi_z, lebar_z = potong.shape[:2]
    skala = max(1, _ZOOM_SISI // max(lebar_z, tinggi_z))
    img = Image.fromarray(potong).resize((lebar_z * skala, tinggi_z * skala), Image.NEAREST)
    kotak = _sasaran(jenis, lebar, tinggi, parameter)
    if kotak:
        kx0, ky0, kx1, ky1 = kotak
        gambar = ImageDraw.Draw(img)
        tebal = 3 if jenis == SATU_PIKSEL else 2
        gambar.rectangle(((kx0 - x0) * skala - tebal, (ky0 - y0) * skala - tebal,
                          (kx1 - x0) * skala + tebal - 1, (ky1 - y0) * skala + tebal - 1),
                         outline=(255, 196, 0), width=tebal)
    return _jpeg(img, 95), (x0, y0, x1, y1), skala


# ---------------------------------------------------------------- uji banyak citra sekaligus (batch)
# Dipakai bagian "Batch Test" di halaman Performance Comparison. Hasilnya untuk demonstrasi:
# setiap citra diproses SATU kali per kombinasi. Data penelitian Bab IV tetap dari uji_kinerja.py
# (30 citra x 10 pengulangan pada lingkungan terkontrol).

MAKS_BATCH_CITRA = 30          # sama dengan jumlah citra sampel penelitian
_EKSTENSI_JPEG = (".jpg", ".jpeg")


def baca_berkas_batch(berkas):
    """Mengumpulkan citra JPEG dari unggahan: berkas .zip dan/atau beberapa berkas .jpg/.jpeg.

    berkas  : daftar (nama_berkas, isi_bytes) dari form unggah
    Mengembalikan (daftar_citra, dilewati):
      daftar_citra : [(nama, isi_bytes)] paling banyak MAKS_BATCH_CITRA, urut sesuai unggahan
      dilewati     : [(nama, alasan)] berkas yang tidak dipakai beserta alasannya
    Isi zip dibaca langsung di memori, tidak diekstrak ke disk.
    """
    import zipfile
    from pathlib import PurePosixPath

    calon, dilewati = [], []
    for nama, isi in berkas:
        if nama.lower().endswith(".zip"):
            try:
                with zipfile.ZipFile(io.BytesIO(isi)) as arsip:
                    for info in arsip.infolist():
                        # zip buatan Windows kadang memakai '\\' sebagai pemisah folder;
                        # disamakan dengan '/' agar yang dipakai hanya nama berkasnya
                        bagian = PurePosixPath(info.filename.replace("\\", "/"))
                        if info.is_dir() or "__MACOSX" in bagian.parts or bagian.name.startswith("."):
                            continue                                  # folder dan berkas sistem macOS
                        if bagian.suffix.lower() not in _EKSTENSI_JPEG:
                            dilewati.append((bagian.name, "not a JPEG file"))
                            continue
                        calon.append((bagian.name, arsip.read(info)))
            except zipfile.BadZipFile:
                dilewati.append((nama, "the ZIP file cannot be read"))
        elif nama.lower().endswith(_EKSTENSI_JPEG):
            calon.append((nama, isi))
        else:
            dilewati.append((nama, "not a JPEG or ZIP file"))

    daftar = []
    for nama, isi in calon:
        if len(daftar) >= MAKS_BATCH_CITRA:
            dilewati.append((nama, f"more than {MAKS_BATCH_CITRA} images"))
            continue
        try:
            citra.buka_citra(isi)                                     # pastikan benar-benar JPEG
        except Exception:
            dilewati.append((nama, "the file cannot be read as a JPEG image"))
            continue
        daftar.append((nama, isi))
    return daftar, dilewati


def uji_batch(daftar_citra, daftar_kombinasi, progres=None, dibatalkan=None, simpan=None):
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
    if simpan is not None:
        simpan.setdefault("kunci_publik", {})
        simpan.setdefault("berkas", [])
    total = len(daftar_citra) * len(daftar_kombinasi)
    selesai, baris, keygen_ms = 0, [], {}
    for kombinasi in daftar_kombinasi:
        if dibatalkan and dibatalkan():
            break
        kunci, rinci = ukur_keygen_rinci(kombinasi)
        keygen_ms[kombinasi] = rinci["keygen_total_ms"]
        kunci_pub = {kombinasi: hybrid.kunci_publik_dari(kunci)}
        if simpan is not None:
            simpan["kunci_publik"][kombinasi] = kunci_pub[kombinasi]   # hanya kunci PUBLIK yang disimpan
        for nama, isi in daftar_citra:
            if dibatalkan and dibatalkan():
                break
            if progres:
                progres(selesai, total, f"{KOMBINASI[kombinasi]['label']} · {nama}")
            img = citra.buka_citra(isi)
            jpeg_ttd, info = tandatangani_citra(img, kunci, nama_berkas=nama)
            cek = verifikasi_citra(citra.buka_citra(jpeg_ttd), kunci_pub)
            if simpan is not None:
                simpan["berkas"].append((kombinasi, nama, jpeg_ttd))
            baris.append({
                "citra": nama,
                "kombinasi": kombinasi,
                "status": cek["status"],
                "waktu_tanda_tangan_ms": info["waktu_tanda_tangan_ms"],     # penandatanganan (Tabel 2.7)
                "waktu_penandatanganan_total_ms": info["waktu_total_ms"],
                "waktu_cek_ttd_ms": cek["waktu_cek_ttd_ms"],                 # verifikasi (Tabel 2.7)
                "waktu_verifikasi_total_ms": cek["waktu_verifikasi_ms"],
                "sig_ecdsa_byte": info["ukuran_sig_ecdsa"],
                "sig_pqc_byte": info["ukuran_sig_pqc"],
                "file_asli_byte": info["ukuran_file_asli"],
                "pertambahan_file_byte": info["pertambahan_file"],
                "pertambahan_file_persen": (100.0 * info["pertambahan_file"] / info["ukuran_file_asli"]
                                            if info["ukuran_file_asli"] else 0.0),
            })
            selesai += 1
    if progres:
        progres(selesai, total, "")
    return baris, keygen_ms


def verifikasi_dengan_beberapa_kunci(img, daftar_sumber_kunci):
    """Verifikasi satu citra dengan beberapa sumber kunci publik milik sesi yang sama.

    daftar_sumber_kunci : [{kode_kombinasi: kunci_publik}, ...], urut dari yang diutamakan.
    Satu kombinasi bisa punya dua pasangan kunci di sesi yang sama (dari halaman Sign Image
    dan dari Batch Test). Keduanya kunci milik penandatangan yang sama, jadi citra dinyatakan
    VALID bila cocok dengan salah satunya (seperti gantungan kunci / keyring).
    Aturan AND tidak berubah: untuk setiap pasangan kunci, ECDSA DAN PQC harus cocok.
    Bila tidak ada yang VALID, dikembalikan hasil dari sumber pertama yang punya kunci untuk
    kombinasi tersebut, supaya alasan TIDAK VALID tetap sesuai.
    """
    tanpa_kunci = "Kunci publik untuk kombinasi ini tidak tersedia."
    cadangan = None
    for sumber in daftar_sumber_kunci:
        h = verifikasi_citra(img, sumber)
        if h["status"] == "VALID":
            return h
        # simpan hasil gagal pertama; utamakan hasil yang kuncinya memang ada
        if cadangan is None or (cadangan["alasan"] == tanpa_kunci and h["alasan"] != tanpa_kunci):
            cadangan = h
    return cadangan if cadangan is not None else verifikasi_citra(img, {})


def verifikasi_batch(daftar_citra, kunci_publik_per_kombinasi):
    """Memverifikasi sekumpulan citra bertanda tangan sekaligus (sisi penerima).

    daftar_citra               : [(nama, isi_bytes)] dari baca_berkas_batch()
    kunci_publik_per_kombinasi : {kode_kombinasi: kunci_publik}, ATAU daftar beberapa dict seperti
                                 itu (lihat verifikasi_dengan_beberapa_kunci); kombinasi tiap citra
                                 dibaca dari paketnya
    Setiap citra diperiksa dengan verifikasi_citra(), yaitu aturan AND yang sama dengan halaman
    Status and Verification: hash dihitung ulang dari berkas, lalu kedua tanda tangan dicek.
    Mengembalikan [(nama, hasil_verifikasi_citra)] dengan urutan sama seperti daftar_citra.
    """
    if isinstance(kunci_publik_per_kombinasi, dict):
        daftar_sumber = [kunci_publik_per_kombinasi]
    else:
        daftar_sumber = list(kunci_publik_per_kombinasi)
    hasil = []
    for nama, isi in daftar_citra:
        try:
            img = citra.buka_citra(isi)
        except Exception:                      # sudah dicek di baca_berkas_batch, dijaga sekali lagi
            continue
        hasil.append((nama, verifikasi_dengan_beberapa_kunci(img, daftar_sumber)))
    return hasil
