"""Simulator berbasis web: Hybrid Post-Quantum Digital Signature untuk integritas citra medis.

Rancangan mengikuti Bab III (subbab 3.6):
  /                -> diarahkan ke /sign (tanpa dashboard)
  /sign            -> Sign Image                 (F-01, Tabel 3.14)
  /unduh/<id>      -> unduh citra JPEG bertanda tangan
  /gambar/<id>     -> pratinjau citra bertanda tangan / citra uji
  /asli/<id>       -> pratinjau citra asli sebelum ditandatangani (sisi pengirim)
  /verifikasi      -> Status and Verification    (F-02), alur pengirim -> penerima
  /eksternal       -> External File Verification (F-03)
  /kinerja         -> Performance Comparison     (F-04), termasuk Batch Test (F-05)
                      dan Batch Verification (F-06)
  /konfigurasi     -> Configuration              (F-07), konfigurasi sistem dan uji pustaka
  /reset           -> menghapus data sesi

Citra tetap berformat JPEG: paket tanda tangan biner (enam data) disisipkan ke metadata JPEG
(segmen APP15) tanpa mengompres ulang gambar. Hash dihitung dari seluruh byte berkas di luar
segmen paket, sehingga perubahan satu byte pun terdeteksi (lihat core/citra.py).

Sesuai Tabel 3.15, file ini HANYA memanggil core/proses.py. Seluruh pekerjaan kriptografi dan
pengolahan citra (termasuk membuat pratinjau dan citra uji) dikerjakan di modul inti.

Antarmuka menggunakan Bahasa Inggris (KNF-02). Status dan alasan dari core (Bahasa
Indonesia) diterjemahkan di file ini sebelum ditampilkan. Script pengujian tetap memakai
status "VALID" / "TIDAK VALID".

Data sesi (kunci, citra bertanda tangan, hasil pengukuran) disimpan di memori server.
Cookie pada browser hanya berisi kode pengenal sesi, sehingga kunci privat tidak pernah
dikirim ke browser. Kunci PUBLIK juga dicatat ke berkas data/kunci_publik.json (lihat
core/kunci_tersimpan.py), sehingga citra yang ditandatangani tetap dapat diverifikasi
setelah app.py dihentikan lalu dijalankan lagi. Kunci privat tidak pernah ditulis ke disk.

Cara menjalankan (di WSL, venv-wsl aktif, dari folder simulator-hybrid-pqc):
    python app.py
lalu buka http://127.0.0.1:5000 di browser.
"""

import io  # bytes dan teks sebagai berkas di memori
import re  # pola teks (regex)
import secrets  # membuat kode acak
import zipfile  # membuat berkas ZIP
import csv  # menulis CSV
import statistics  # menghitung rata-rata
import tempfile
import threading  # menjalankan batch di latar belakang
import time  # waktu dan jam
from pathlib import Path  # mengolah nama berkas

from flask import Flask, abort, jsonify, redirect, render_template, request, send_file, session, url_for  # Flask, kerangka web

from core import proses  # satu-satunya modul inti yang dipanggil

KOMBINASI = proses.KOMBINASI   # daftar 17 kombinasi, diambil lewat proses.py
# K1-K17 = nomor urut entri di core/kombinasi.py (Tabel 3.11). Nomor ini hanya label tampilan;
# yang tertulis di paket dan di pesan M adalah kode lengkapnya (mis. "ECDSA-P256+Falcon-512").
KODE_K = {kode: f"K{i}" for i, kode in enumerate(KOMBINASI, 1)}   # urutan sama dengan Tabel 3.11

app = Flask(__name__)  # membuat aplikasi web
# Kunci penanda cookie dibuat acak setiap server dinyalakan. Setelah restart, sesi lama tidak berlaku
# dan pasangan kunci di memori (termasuk kunci privat) hilang. Kunci PUBLIK tetap tersimpan di
# data/kunci_publik.json, sehingga citra yang ditandatangani sebelumnya tetap dapat diverifikasi
# di External File Verification dan Batch Verification. Distribusi kunci publik ke pihak di luar
# simulator (sertifikat digital) tetap di luar lingkup penelitian.
app.secret_key = secrets.token_hex(16)
app.config["MAX_CONTENT_LENGTH"] = 30 * 1024 * 1024   # batas unggah 30 MB
app.jinja_env.globals["zip"] = zip                    # dipakai template untuk menandai karakter hash yang berbeda

# Penyimpanan sesi ada di MEMORI proses Python (tanpa basis data): hilang saat server berhenti.
# Yang dibuat permanen hanya kunci publik (berkas JSON, lihat proses.simpan_kunci_publik).
# Cukup untuk simulator demonstrasi; bukan rancangan untuk produksi.
_SESI = {}                     # {kode_sesi: data sesi}, hanya di memori server
_BATCH = {}                    # {kode_sesi: status uji banyak citra}, dijalankan di thread terpisah
MAKS_CITRA_PER_SESI = 20       # agar memori server tidak penuh

# Urutan dan warna keluarga algoritma (untuk pilihan kombinasi, tabel, dan grafik)
URUTAN_ALGORITMA = ["ML-DSA", "Falcon", "SLH-DSA-SHA2-f", "SLH-DSA-SHA2-s", "SLH-DSA-SHAKE-f", "SLH-DSA-SHAKE-s"]
WARNA_ALGORITMA = {"ML-DSA": "#5B7DB1", "Falcon": "#E39B3A", "SLH-DSA-SHA2-f": "#5BA36B",
                   "SLH-DSA-SHA2-s": "#2E6B30", "SLH-DSA-SHAKE-f": "#B565A7", "SLH-DSA-SHAKE-s": "#7A3E73"}

# ---------------------------------------------------------------- terjemahan tampilan (KNF-02)
STATUS_EN = {"VALID": "VALID", "TIDAK VALID": "INVALID"}  # status core -> tampilan Inggris

# Alasan mengikuti Tabel 3.13 (Aturan Penentuan Hasil Verifikasi).
# Kunci di kiri HARUS sama persis dengan teks alasan di core/proses.py.
# Kondisi 1 (paket tidak ditemukan / tidak lengkap / kunci publik tidak tersedia) memakai alasan
# "Signature cannot be checked", diikuti penyebabnya agar pengguna tahu masalahnya.
ALASAN_EN = {  # alasan Indonesia -> Inggris
    "Tanda tangan tidak ditemukan pada citra.":
        "Signature cannot be checked: signature not found in the image.",
    "Paket tanda tangan rusak atau tidak lengkap.":
        "Signature cannot be checked: signature package is incomplete.",
    "Ditemukan lebih dari satu paket tanda tangan.":
        "Signature cannot be checked: more than one signature package was found.",
    "Kunci publik untuk kombinasi ini tidak tersedia.":
        "Signature cannot be checked: no public key for this combination is stored in the simulator.",
    "Citra asli dan tidak berubah sejak ditandatangani.": "Image has not changed since it was signed.",
    "Kedua tanda tangan tidak cocok: citra telah berubah atau tanda tangan tidak sah.":
        "Both signatures do not match.",
    "Tanda tangan ECDSA tidak cocok.": "ECDSA signature does not match.",
    "Nilai hash yang tercatat di paket telah diubah.":
        "Both signatures match, but the hash recorded in the package has been altered.",
    "Tanda tangan pasca-kuantum tidak cocok.": "Post-quantum signature does not match.",
}

# Keterangan tambahan untuk citra INVALID, dari perbandingan hash tersimpan dan hash dihitung ulang.
# Kunci di kiri HARUS sama persis dengan teks di core/proses.py (_keterangan). Tidak memengaruhi status.
KETERANGAN_EN = {  # penjelasan tambahan -> Inggris
    "Isi berkas sama dengan saat ditandatangani; yang tidak cocok adalah tanda tangan, "
    "kunci penandatangan, atau data lain di dalam paket.":
        "The file hash matches the hash recorded in the package, so what does not match is the signature, "
        "the signing key, or other data in the package.",
    "Hash berkas berbeda dengan hash yang tercatat di paket: isi berkas berubah sejak "
    "ditandatangani, paket berasal dari berkas lain, atau isi paket diubah.":
        "The file hash differs from the hash recorded in the package: the file has changed since it "
        "was signed, the package comes from another file, or the package was altered.",
}

MANIPULASI_EN = {  # nama gangguan -> Inggris
    "Perubahan satu piksel": "Single pixel change",
    "Penambahan objek (bercak) pada area paru": "Added spot (object) in the lung area",
    "Perubahan kecerahan dan kontras": "Brightness and contrast change",
    "Pemotongan (cropping)": "Cropping",
    "Kompresi ulang JPEG": "JPEG recompression",
    "Penghapusan paket": "Package removal",
    "Perubahan isi paket": "Package content change",
    "Penukaran paket dari citra lain": "Package swap from another image",
    "Pemalsuan sebagian (ECDSA dirusak)": "Partial forgery (ECDSA damaged)",
    "Pemalsuan sebagian (pasca-kuantum dirusak)": "Partial forgery (post-quantum damaged)",
    "Penandatanganan ulang dengan kunci penyerang": "Re-signing with the attacker's key",
    "Penambahan paket kedua": "Second package added",
    "Simulasi serangan kuantum (kunci privat ECDSA bocor)": "Quantum attack simulation (ECDSA private key recovered)",
}


# Rencana setiap gangguan: APA yang diubah dan SEBERAPA BANYAK (ditampilkan di bawah pilihan
# gangguan sebelum tombol Verify ditekan). Angkanya diambil dari parameter di manipulasi.py.
_P = proses.PARAMETER_MANIPULASI  # parameter gangguan dari core
RENCANA_EN = {  # penjelasan tiap gangguan
    "tanpa": "Nothing is changed: the receiver gets the file exactly as it was signed.",
    "Perubahan satu piksel": f"One pixel at the centre of the image is made {_P['satu_piksel_delta']} intensity "
                             f"levels brighter (darker if the pixel is already very bright), out of 256 levels.",
    "Penambahan objek (bercak) pada area paru": (
        f"A box of {_P['roi_ukuran'][0]:.0%} × {_P['roi_ukuran'][1]:.0%} of the image, starting "
        f"{_P['roi_posisi'][0]:.0%} from the left and {_P['roi_posisi'][1]:.0%} from the top (lung area), "
        f"is made {_P['roi_delta']} intensity levels brighter."),
    "Perubahan kecerahan dan kontras": f"Every pixel is made {_P['kecerahan_delta']} levels brighter, then the "
                                       f"contrast is stretched back to the full 0 to 255 range.",
    "Pemotongan (cropping)": f"{_P['potong_piksel']} pixels are cut away from every edge (top, bottom, left, right).",
    "Kompresi ulang JPEG": f"The image is saved again as JPEG with quality {_P['jpeg_kualitas']}; "
                           f"no pixel is changed on purpose.",
    "Penghapusan paket": "The signature package (APP15 metadata segment) is deleted. Pixels are not touched.",
    "Perubahan isi paket": "The original file name recorded in the package is changed; σ1 and σ2 are left "
                           "intact. The file name is part of the signed message, so the change must be "
                           "detected. Pixels are not touched.",
    "Penukaran paket dari citra lain": "The package is replaced by the package of another image signed with "
                                       "the same combination. Pixels are not touched.",
    "Pemalsuan sebagian (ECDSA dirusak)": "One byte in the middle of σ1 (ECDSA) is inverted; σ2 stays intact. "
                                          "Pixels are not touched.",
    "Pemalsuan sebagian (pasca-kuantum dirusak)": "One byte in the middle of σ2 (post-quantum) is inverted; "
                                                  "σ1 stays intact. Pixels are not touched.",
    "Penandatanganan ulang dengan kunci penyerang": "The attacker computes the correct hash and message but signs "
                                                    "them with a new key pair of their own. Pixels are not touched.",
    "Penambahan paket kedua": "A copy of the valid package is added as a second APP15 segment. "
                              "Pixels are not touched.",
    "Simulasi serangan kuantum (kunci privat ECDSA bocor)": (
        "The attacker is assumed to have recovered the sender's ECDSA private key, as Shor's algorithm "
        "would on a large quantum computer. The attacker adds a spot in the lung area, signs the new hash "
        "with the real ECDSA key (σ1), and signs σ2 with a post-quantum key of their own, because the "
        "sender's post-quantum private key cannot be recovered. Simulator demo only, not part of the "
        "functional testing."),
}

_NAMA_BAGIAN = {"hash": "Hash in the package", "sig_ecdsa": "σ1 ECDSA", "sig_pqc": "σ2 post-quantum"}  # nama bagian paket untuk tampilan


def _ribu(n):  # format angka ribuan
    return f"{n:,}"  # contoh: 1000 -> 1,000


def rencana_citra_en(jenis, e):  # kalimat rencana manipulasi
    """Kalimat rencana manipulasi citra dari parameter yang benar-benar dipakai (dict e)."""
    if jenis == "Perubahan satu piksel":  # satu piksel
        return (f"The pixel at x = {e['x']}, y = {e['y']} is made {e['delta']} intensity levels brighter "  # kalimatnya
                f"(darker if it is already too bright), out of 256 levels.")
    if jenis == "Penambahan objek (bercak) pada area paru":  # bercak
        arah = "brighter" if e["delta"] > 0 else "darker"  # lebih terang atau gelap
        return (f"A box of {e['ukuran'][0]:.0%} × {e['ukuran'][1]:.0%} of the image, starting "  # kalimatnya
                f"{e['posisi'][0]:.0%} from the left and {e['posisi'][1]:.0%} from the top, "
                f"is made {abs(e['delta'])} intensity levels {arah}.")
    if jenis == "Perubahan kecerahan dan kontras":  # kecerahan
        arah = "brighter" if e["delta"] >= 0 else "darker"  # arah perubahan
        teks = f"Every pixel is made {abs(e['delta'])} levels {arah}"  # awal kalimat
        return teks + (", then the contrast is stretched back to the full 0 to 255 range."  # tambahkan info kontras
                       if e["regangkan"] else "; the contrast is not stretched.")
    if jenis == "Pemotongan (cropping)":  # pemotongan
        return (f"Pixels cut away: top {e['atas']}, bottom {e['bawah']}, left {e['kiri']}, "  # kalimatnya
                f"right {e['kanan']}.")
    if jenis == "Kompresi ulang JPEG":  # kompresi
        return f"The image is saved again as JPEG with quality {e['kualitas']}; no pixel is changed on purpose."  # kalimatnya
    return RENCANA_EN.get(jenis, "")  # selain itu pakai kalimat tetap


def uraikan_gangguan(jenis, r, sesuai_uji=True):  # menyusun tabel rincian gangguan
    """Mengubah angka dari proses.rincian_gangguan() menjadi baris keterangan (label, isi) berbahasa Inggris.

    sesuai_uji: True bila besar gangguan sama dengan nilai pengujian fungsional.
    Mengembalikan dict {baris: [(label, isi)], catatan: str atau None, kelompok: str}.
    """
    n_total = r["lebar"] * r["tinggi"]  # jumlah seluruh piksel
    e = r["param"]  # parameter yang dipakai
    ukuran = f"{r['byte_asal']:,} → {r['byte_uji']:,} bytes ({r['byte_uji'] - r['byte_asal']:+,})"  # perubahan ukuran berkas
    catatan = None  # catatan tambahan

    if r["kelompok"] == "tanpa":  # tanpa gangguan
        baris = [("Planned change", RENCANA_EN["tanpa"]), ("Where", "Nowhere"),  # baris-baris tabel
                 ("Pixels that differ from the original", f"0 of {_ribu(n_total)}"),
                 ("File", "identical byte for byte" if r["berkas_sama"] else ukuran)]
        return {"baris": baris, "catatan": None, "kelompok": "tanpa"}  # kembalikan

    if r["kelompok"] == "citra":  # manipulasi citra
        baris = [("Planned change", rencana_citra_en(jenis, e)),  # baris awal tabel
                 ("Settings", "same values as the functional testing" if sesuai_uji
                  else "set by the user on this page (differs from the functional testing)")]
        if jenis == "Perubahan satu piksel":  # satu piksel
            t = r["titik"]  # data piksel sasaran
            baris.append(("Where", f"Pixel at x = {t['x']}, y = {t['y']}, marked with a yellow circle"))  # letaknya
            baris.append(("How much", f"Planned: {e['delta']} levels. Value of that pixel in the received "  # besar perubahannya
                                      f"file: {t['sebelum']} → {t['sesudah']} ({t['sesudah'] - t['sebelum']:+d} levels)"))
            if t["sesudah"] == t["sebelum"]:  # nilai piksel tidak berubah?
                catatan = ("JPEG compression absorbed the planned change at this pixel, so the target pixel "  # jelaskan penyebabnya
                           "looks the same. Saving the image as a new JPEG file still rewrote the compressed "
                           "data, so other pixels changed slightly and the file hash is different. "
                           "Try a bigger pixel change to make it survive the compression.")
            else:  # kalau berubah
                catatan = "One pixel is too small to see in the full image; compare the two zoomed views."  # saran melihat perbesaran
        elif jenis == "Penambahan objek (bercak) pada area paru":  # bercak
            x0, y0, x1, y1 = r["sasaran"]  # sudut kotak
            n = (x1 - x0) * (y1 - y0)  # luas kotak
            baris.append(("Where", f"Box x = {x0} to {x1 - 1}, y = {y0} to {y1 - 1}: {x1 - x0} × {y1 - y0} = "  # letak
                                   f"{_ribu(n)} pixels ({100 * n / n_total:.1f}% of the image), marked with a "
                                   f"yellow box"))
            baris.append(("How much", f"{e['delta']:+d} intensity levels inside the box"))  # besar perubahan
        elif jenis == "Pemotongan (cropping)":  # pemotongan
            baris.append(("Where", f"Top {e['atas']}, bottom {e['bawah']}, left {e['kiri']}, right {e['kanan']} "  # letak
                                   f"pixels from the edges (shown in red)"))
            baris.append(("How much", f"{r['lebar']} × {r['tinggi']} → {r['lebar_uji']} × {r['tinggi_uji']} "  # besar potongan
                                      f"pixels: {_ribu(r['piksel_dibuang'])} pixels removed "
                                      f"({100 * r['piksel_dibuang'] / n_total:.2f}% of the image)"))
        else:  # kecerahan atau kompresi
            baris.append(("Where", f"The whole image ({r['lebar']} × {r['tinggi']} = {_ribu(n_total)} pixels)"))  # mengenai seluruh gambar
            if jenis == "Perubahan kecerahan dan kontras":  # kecerahan?
                baris.append(("How much", f"Mean intensity {r['rata_sebelum']:.1f} → {r['rata_sesudah']:.1f} "  # rata-rata sebelum dan sesudah
                                          f"({r['rata_sesudah'] - r['rata_sebelum']:+.1f} levels)"))
            else:  # kompresi
                baris.append(("How much", f"JPEG quality {e['kualitas']}; the original file keeps its own "  # kualitasnya
                                          f"compression settings"))
        if r["piksel_beda"] is not None:  # bisa dihitung selisihnya?
            bagian = " (in the part that remains)" if r["piksel_dibuang"] else ""  # keterangan bila dipotong
            n_banding = r["lebar_uji"] * r["tinggi_uji"]  # jumlah piksel pembanding
            baris.append(("Pixels that differ from the original" + bagian,  # baris jumlah piksel berbeda
                          f"{_ribu(r['piksel_beda'])} of {_ribu(n_banding)} "
                          f"({100 * r['piksel_beda'] / n_banding:.2f}%); largest difference "
                          f"{r['beda_maks']} of 255 levels; mean difference {r['beda_rata']:.2f}"))
        baris.append(("File size", ukuran))  # baris ukuran berkas
        return {"baris": baris, "catatan": catatan, "kelompok": "citra"}  # kembalikan

    if r["kelompok"] == "kuantum":  # demo serangan kuantum
        x0, y0, x1, y1 = r["sasaran"]  # sudut kotak
        n = (x1 - x0) * (y1 - y0)  # luas kotak
        baris = [("Planned change", RENCANA_EN.get(jenis, "")),  # baris-baris tabel
                 ("Where (image)", f"Box x = {x0} to {x1 - 1}, y = {y0} to {y1 - 1}: {_ribu(n)} pixels, "
                                   f"marked with a yellow box"),
                 ("Pixels that differ from the original",
                  f"{_ribu(r['piksel_beda'] or 0)} of {_ribu(n_total)}; largest difference "
                  f"{r['beda_maks']} of 255 levels"),
                 ("Signature package", "hash replaced by the hash of the forged image; σ1 made with the "
                                       "sender's real ECDSA key; σ2 made with the attacker's own "
                                       "post-quantum key"),
                 ("File size", ukuran)]
        catatan = ("σ1 ECDSA matches, because the attacker used the real ECDSA private key. σ2 does not "  # penjelasan hasil demo
                   "match, because a valid post-quantum signature needs the sender's post-quantum private "
                   "key. The AND rule therefore rejects the forged image. With ECDSA alone, this forged "
                   "image would have been accepted as VALID.")
        return {"baris": baris, "catatan": catatan, "kelompok": "kuantum"}  # kembalikan

    # manipulasi tanda tangan: piksel tidak disentuh, perubahan ada di paket
    baris = [("Planned change", RENCANA_EN.get(jenis, "")),  # baris awal manipulasi tanda tangan
             ("Where", "Signature package in the APP15 metadata segment"),
             ("Image pixels", f"unchanged ({_ribu(r['piksel_beda'] or 0)} pixels differ)"),
             ("Packages in the file", f"{r['paket_uji_n']} (signed file: {r['paket_asal_n']})")]
    ubah = []  # daftar perubahan paket
    if r["paket_uji_n"] == 0:  # paket dihapus?
        ubah.append(f"package of {_ribu(r['paket_byte'])} bytes removed")  # catat
    elif r["paket_uji_n"] > 1:  # paket ganda?
        ubah.append(f"{r['paket_uji_n'] - 1} extra package of {_ribu(r['paket_byte'])} bytes added")  # catat
    for b in r["paket_beda"]:  # untuk tiap bagian yang beda
        nama = _NAMA_BAGIAN.get(b["bagian"], b["bagian"])  # nama bagiannya
        if b.get("sebelum") is not None:  # hanya satu byte?
            ubah.append(f"{nama}: 1 of {_ribu(b['panjang'])} bytes changed (byte {b['posisi']}: "  # tampilkan nilai lama dan baru
                        f"0x{b['sebelum']:02X} → 0x{b['sesudah']:02X})")
        elif b["n_beda"] is None:  # paket tidak terbaca?
            ubah.append("package cannot be read")  # catat
        else:  # banyak byte beda
            ubah.append(f"{nama}: {_ribu(b['n_beda'])} of {_ribu(b['panjang'])} bytes differ")  # catat jumlahnya
    if r["paket_uji_n"] == 1 and not r["paket_beda"]:  # tidak ada yang berubah?
        ubah.append("no field changed")  # catat
    baris.append(("Package changes", "; ".join(ubah)))  # gabungkan jadi satu baris
    baris.append(("File size", ukuran))  # ukuran berkas
    catatan = ("The image itself is identical, so the change cannot be seen in the picture. "  # penjelasan
               "It is inside the signature package, as listed above.")
    return {"baris": baris, "catatan": catatan, "kelompok": "ttd"}  # kembalikan


def en_status(status):  # terjemahkan status
    return STATUS_EN.get(status, status)  # kalau tidak ada, pakai aslinya


def en_alasan(alasan):  # terjemahkan alasan
    return ALASAN_EN.get(alasan, alasan)  # cari di kamus


def en_keterangan(teks):  # terjemahkan keterangan
    return KETERANGAN_EN.get(teks, teks)  # cari di kamus


app.jinja_env.globals["en_manipulasi"] = lambda nama: MANIPULASI_EN.get(nama, nama)  # fungsi terjemahan untuk template


# ---------------------------------------------------------------- bantuan
def sesi():  # data sesi pengguna
    """Mengambil data sesi milik browser ini (membuat baru jika belum ada)."""
    # Cookie Flask hanya berisi kode acak pengenal sesi. Isi sesi (kunci privat, citra, hasil ukur)
    # tinggal di server, jadi kunci privat tidak pernah dikirim ke browser.
    kode = session.get("kode")  # baca kode dari cookie
    if kode not in _SESI:  # belum dikenal?
        kode = secrets.token_hex(8)  # buat kode baru
        session["kode"] = kode  # simpan di cookie
        _SESI[kode] = {"kunci": {}, "keygen_ms": {}, "citra": [], "riwayat": [], "uji": None,  # siapkan wadah data
                       "verif_batch": None}
    return _SESI[kode]  # kembalikan data sesi


# Pembangkitan kunci dilakukan sekali per kombinasi per sesi (saat kombinasi itu pertama dipakai),
# lalu dipakai ulang untuk semua citra di sesi itu. Waktunya disimpan di s["keygen_ms"].
# Kunci publiknya langsung dicatat ke berkas JSON agar tetap ada setelah app.py dijalankan ulang.
def kunci_untuk(s, kombinasi):  # ambil atau buat kunci
    """Kunci dibangkitkan satu kali per kombinasi per sesi; kunci publiknya disimpan ke JSON."""
    if kombinasi not in s["kunci"]:  # belum ada?
        kunci, ms = proses.ukur_keygen(kombinasi)  # bangkitkan dan ukur
        s["kunci"][kombinasi] = kunci  # simpan kunci (privat + publik) di memori sesi
        s["keygen_ms"][kombinasi] = ms  # simpan waktunya
        proses.simpan_kunci_publik(kunci, "sign")  # catat kunci PUBLIK ke berkas JSON
    return s["kunci"][kombinasi]  # kembalikan kunci


def kunci_publik_sesi(s):  # kunci publik milik sesi
    return proses.kunci_publik(s["kunci"])  # tanpa kunci privat


def sumber_kunci_penerima(s, *tambahan):  # semua kunci publik yang dipegang sisi penerima
    """Daftar sumber kunci publik untuk verifikasi berkas dari luar simulator.

    Urutan: sumber tambahan (mis. kunci Batch Test), kunci sesi aktif, lalu semua kunci publik di
    berkas JSON (termasuk dari sesi sebelum app.py dijalankan ulang). Citra VALID bila kedua tanda
    tangannya cocok dengan SALAH SATU pasangan kunci (aturan AND tetap per pasangan kunci).
    """
    return [*tambahan, kunci_publik_sesi(s), *proses.kunci_publik_tersimpan()]  # gabungkan semua sumber


def status_dari(hasil):  # ambil status dari hasil
    if "status" in hasil:  # ada kolom status?
        return hasil["status"]  # pakai itu
    return "VALID" if hasil.get("valid") else "TIDAK VALID"  # kalau tidak, dari kolom valid


def cocok(hasil, nama):  # hasil satu tanda tangan
    """Hasil pemeriksaan satu tanda tangan: True / False / None (tidak diperiksa)."""
    return hasil.get(f"{nama}_cocok", hasil.get(nama))  # ambil dari hasil


def ringkas_verifikasi(hasil):  # merapikan hasil untuk tampilan
    status = status_dari(hasil)  # status
    alasan = en_alasan(hasil.get("alasan", ""))  # alasan dalam Inggris
    if hasil.get("keterangan"):                 # penjelasan tambahan dari hash tersimpan di paket
        alasan = f"{alasan} {en_keterangan(hasil['keterangan'])}"  # gabungkan
    return {  # data untuk template
        "status": status,                       # status asli dari core (VALID / TIDAK VALID)
        "status_en": en_status(status),         # status yang ditampilkan (VALID / INVALID)
        "ecdsa": cocok(hasil, "ecdsa"),  # hasil ECDSA
        "pqc": cocok(hasil, "pqc"),  # hasil PQC
        "alasan": alasan,  # alasan
        "kombinasi": hasil.get("kombinasi"),  # kombinasi
        "nama_berkas_asal": hasil.get("nama_berkas_asal"),  # nama berkas asal
        "hash_tersimpan": hasil.get("hash_tersimpan"),  # hash dari paket
        # Tabel 2.7: waktu verifikasi = pemeriksaan kedua tanda tangan saja (waktu_cek_ttd_ms);
        # None bila tanda tangan tidak sempat diperiksa (paket tidak ada / rusak / kunci tidak ada).
        "cek_ms": hasil.get("waktu_cek_ttd_ms"),
        # waktu proses verifikasi keseluruhan: baca paket + hash ulang + pemeriksaan tanda tangan
        "waktu_ms": hasil.get("waktu_verifikasi_ms", 0.0),
    }


def catat_jejak_verifikasi(s, halaman, nama, hasil, jejak, skenario=None):
    aktivitas = s.setdefault("jejak_verifikasi", [])
    aktivitas.append({"nama": nama, "sumber": halaman, "skenario": skenario,
                      "id": secrets.token_hex(4), "waktu": time.strftime("%H:%M:%S"),
                      "status": hasil["status_en"], "alasan": hasil["alasan"],
                      "kombinasi": hasil["kombinasi"], "jejak": jejak})
    del aktivitas[:-MAKS_CITRA_PER_SESI]


def kombinasi_per_algoritma():  # kelompokkan kombinasi
    """Mengelompokkan 17 kombinasi per keluarga algoritma, untuk pilihan di halaman Sign Image."""
    kelompok = {a: [] for a in URUTAN_ALGORITMA}  # wadah per keluarga
    for kode, data in KOMBINASI.items():  # untuk tiap kombinasi
        kelompok.setdefault(data["algoritma"], []).append((kode, data))  # masukkan ke keluarganya
    return [(a, daftar) for a, daftar in kelompok.items() if daftar]  # buang yang kosong


@app.context_processor  # data yang tersedia di semua halaman
def data_umum():  # fungsinya
    return {"KOMBINASI": KOMBINASI, "halaman": request.endpoint}  # daftar kombinasi dan nama halaman


@app.errorhandler(413)  # bila unggahan terlalu besar
def terlalu_besar(_):  # fungsinya
    return render_template("pesan.html", pesan="The file exceeds the 30 MB upload limit."), 413  # tampilkan pesan


@app.route("/")  # alamat utama
def beranda():  # fungsinya
    """Halaman awal langsung diarahkan ke Sign Image (simulator tanpa dashboard)."""
    return redirect(url_for("sign"))  # alihkan ke Sign Image


# ---------------------------------------------------------------- F-01 Sign Image
@app.route("/sign", methods=["GET", "POST"])  # halaman tanda tangan
def sign():  # fungsinya
    s = sesi()  # data sesi
    pesan = None
    # Citra terakhir sudah tersimpan di sesi bersama pratinjau dan file unduhnya.
    hasil = s["citra"][-1]["info"] if s["citra"] else None
    dipilih = hasil["kombinasi"] if hasil else None
    if request.method == "POST":  # tombol ditekan?
        berkas = request.files.get("citra")  # ambil berkas unggahan
        kombinasi = request.form.get("kombinasi")  # ambil pilihan kombinasi
        if kombinasi in KOMBINASI:
            dipilih = kombinasi
        if not berkas or not berkas.filename:  # tidak ada berkas?
            pesan = "Please choose an image file first."  # minta pilih berkas
        # Urutan: validasi masukan -> kunci -> tanda tangan -> verifikasi ulang -> tampilkan hasil.
        # Pengecekan format di sini hanya melihat ekstensi nama berkas.
        elif Path(berkas.filename).suffix.lower() not in (".jpg", ".jpeg"):  # bukan .jpg atau .jpeg?
            pesan = "Unsupported image format. Please upload a JPEG file."  # tolak
        elif kombinasi not in KOMBINASI:  # kombinasi tidak dikenal?
            pesan = "Please choose one of the hybrid combinations."  # tolak
        else:  # masukan lengkap
            data_asli = berkas.read()                 # file asli sebelum ditandatangani
            try:  # coba buka
                img = proses.buka_citra(data_asli)  # buka citra
            except Exception:  # gagal
                img = None
                pesan = "The file cannot be read as an image."  # pesan galat
            if img is not None and proses.ada_paket(img):
                pesan = "This image is already signed. Use External File Verification to check its signature."
            elif img is not None:  # berhasil dibuka dan belum bertanda tangan
                kunci = kunci_untuk(s, kombinasi)  # ambil atau buat kunci
                jejak = [("Open image", "Pillow", "Image.open() / Image.load()", "Opened uploaded image")]
                jpeg_ttd, info = proses.tandatangani_citra(img, kunci, nama_berkas=berkas.filename, jejak=jejak)
                # Berkas hasil dibuka ulang dari byte-nya (seolah diunduh penerima), lalu diverifikasi dengan kunci PUBLIK saja.
                # Dari sini diambil waktu verifikasi (waktu_cek_ttd_ms) yang ditampilkan di halaman Sign Image.
                jpeg_hasil = proses.buka_citra(jpeg_ttd)
                jejak.append(("Verify", "Pillow", "Image.open() / Image.load()", "Opened signed JPEG"))
                cek = proses.verifikasi_citra(jpeg_hasil, kunci_publik_sesi(s), jejak=jejak)
                hasil = {  # data untuk ditampilkan
                    "id": secrets.token_hex(4),  # kode unik citra
                    "nama": Path(berkas.filename).stem,  # nama tanpa ekstensi
                    "kombinasi": kombinasi,  # kombinasi
                    "lebar": img.size[0], "tinggi": img.size[1], "mode": img.mode,  # ukuran dan mode gambar
                    "hash": proses.hash_hex(img),  # hash H
                    "keygen_ms": s["keygen_ms"][kombinasi],  # waktu buat kunci
                    "hash_ms": info.get("waktu_hash_ms", 0.0),  # waktu hash
                    "ttd_ms": info.get("waktu_tanda_tangan_ms", 0.0),  # waktu tanda tangan
                    "simpan_ms": info.get("waktu_simpan_ms", 0.0),
                    "total_ms": info.get("waktu_total_ms", 0.0),
                    "verif_ms": cek.get("waktu_cek_ttd_ms") or 0.0,          # waktu verifikasi (Tabel 2.7)
                    "verif_total_ms": cek.get("waktu_verifikasi_ms", 0.0),   # proses verifikasi keseluruhan
                    "nama_berkas": Path(berkas.filename).name,
                    "status_verifikasi": en_status(status_dari(cek)),
                    "jejak": jejak,
                    "sig_ecdsa": info.get("ukuran_sig_ecdsa"),
                    "sig_pqc": info.get("ukuran_sig_pqc"),
                    "paket": info.get("ukuran_paket"),
                    "file_asli": info.get("ukuran_file_asli"),
                    "file_bertanda": info.get("ukuran_file_bertanda"),
                    "pertambahan": info.get("pertambahan_file"),
                    "pertambahan_persen": (100.0 * info["pertambahan_file"] / info["ukuran_file_asli"]
                                           if info.get("ukuran_file_asli") else 0.0),
                    "kunci": proses.ukuran_kunci(kunci),  # ukuran keempat kunci
                    "waktu": time.strftime("%H:%M:%S"),  # jam proses
                }
                s["citra"].append({"id": hasil["id"], "asli": data_asli, "file": jpeg_ttd, "info": hasil})  # simpan di sesi
                s["citra"] = s["citra"][-MAKS_CITRA_PER_SESI:]  # sisakan 20 terakhir
                s["riwayat"].append(hasil)  # catat untuk halaman kinerja
                return redirect(url_for("sign"), code=303)
    # Bila unggahan ditolak, kartu hasil citra sebelumnya tidak ditampilkan agar pesan penolakan
    # tidak bersanding dengan tulisan "Successfully signed". Hasil itu tetap tersimpan di sesi
    # dan tampil lagi saat halaman dibuka tanpa unggahan.
    if pesan:  # ada pesan penolakan?
        hasil = None  # sembunyikan kartu hasil sebelumnya
    return render_template("sign.html", pesan=pesan, hasil=hasil, kelompok=kombinasi_per_algoritma(),  # tampilkan halaman
                           dipilih=dipilih)


def _cari_citra(s, id_citra):  # cari citra menurut kode
    for c in s["citra"]:  # periksa satu per satu
        if c["id"] == id_citra:  # cocok?
            return c  # kembalikan
    abort(404)  # tidak ada: error 404


@app.route("/unduh/<id_citra>")  # alamat unduh
def unduh(id_citra):  # fungsinya
    c = _cari_citra(sesi(), id_citra)  # cari citranya
    return send_file(io.BytesIO(c["file"]), mimetype="image/jpeg", as_attachment=True,  # kirim sebagai berkas unduhan
                     download_name=f"{c['info']['nama']}_signed.jpg")


@app.route("/gambar/<id_citra>")  # alamat pratinjau
def gambar(id_citra):  # fungsinya
    s = sesi()  # data sesi
    if id_citra == "uji":  # citra uji?
        if not s["uji"]:  # belum ada?
            abort(404)  # error 404
        data = s["uji"]  # ambil citra uji
    else:  # selain itu
        data = _cari_citra(s, id_citra)["file"]  # ambil citra bertanda
    try:  # coba
        return send_file(io.BytesIO(proses.pratinjau(data)), mimetype="image/jpeg")  # kirim pratinjau
    except Exception:  # gagal
        abort(404)  # error 404


@app.route("/asli/<id_citra>")  # pratinjau citra asli
def gambar_asli(id_citra):  # fungsinya
    """Pratinjau citra asli sebelum ditandatangani (sisi pengirim)."""
    c = _cari_citra(sesi(), id_citra)  # cari citranya
    try:  # coba
        return send_file(io.BytesIO(proses.pratinjau(c["asli"])), mimetype="image/jpeg")  # kirim pratinjau
    except Exception:  # gagal
        abort(404)  # error 404


# ---------------------------------------------------------------- F-02 Status and Verification
# Halaman ini memperagakan alur pengiriman citra:
#   sisi pengirim : citra asli -> hash asli -> ditandatangani (sigma1 ECDSA, sigma2 PQC)
#   perjalanan    : citra dapat mengalami manipulasi (atau tidak)
#   sisi penerima : hash dihitung ulang -> sigma1 dan sigma2 diperiksa dengan kunci publik -> aturan AND
@app.route("/verifikasi", methods=["GET", "POST"])  # halaman verifikasi
def verifikasi():  # fungsinya
    s = sesi()  # data sesi
    hasil, dipilih, jenis, pesan = None, None, "tanpa", None  # nilai awal
    if request.method == "POST" and s["citra"]:  # ada kiriman dan ada citra?
        dipilih = _cari_citra(s, request.form.get("citra"))  # citra yang dipilih
        jenis = request.form.get("manipulasi", "tanpa")  # jenis gangguan
        if jenis != "tanpa" and jenis not in (proses.MANIPULASI_CITRA + proses.MANIPULASI_TANDA_TANGAN  # pilihan tidak dikenal?
                                              + proses.MANIPULASI_DEMO):
            abort(400)  # tolak
        # citra lain dengan kombinasi yang sama, untuk manipulasi "penukaran paket"
        lain = [c for c in s["citra"] if c["id"] != dipilih["id"]  # cari citra lain
                and c["info"]["kombinasi"] == dipilih["info"]["kombinasi"]]
        data_lain = lain[-1]["file"] if lain else None  # ambil berkasnya bila ada
        parameter, sesuai_uji = None, True  # nilai awal parameter
        if jenis in proses.MANIPULASI_CITRA:  # manipulasi citra?
            # besar gangguan yang diatur pengguna; isian kosong = nilai pengujian fungsional
            try:  # coba baca isian
                parameter = proses.baca_parameter(jenis, request.form, dipilih["info"]["lebar"],  # baca parameter
                                                  dipilih["info"]["tinggi"])
            except ValueError as e:  # isian salah
                pesan = str(e)  # tampilkan pesannya
            else:  # isian benar
                lebar, tinggi = dipilih["info"]["lebar"], dipilih["info"]["tinggi"]  # ukuran gambar
                sesuai_uji = (proses.parameter_efektif(jenis, parameter, lebar, tinggi)  # sama dengan nilai pengujian?
                              == proses.parameter_efektif(jenis, None, lebar, tinggi))
        if pesan:  # ada pesan galat?
            pass  # jangan lanjut
        elif jenis.startswith("Penukaran") and data_lain is None:  # tukar paket tanpa citra kedua?
            pesan = "Package swap needs at least two images signed with the same combination."  # beri tahu pengguna
        else:  # siap diproses
            # simulasi serangan kuantum: "penyerang" diberi kunci privat ECDSA pengirim dari sesi ini
            kunci_ecdsa = None  # kunci curian kosong dulu
            if jenis in proses.MANIPULASI_DEMO:  # demo serangan?
                kunci_ecdsa = s["kunci"][dipilih["info"]["kombinasi"]]["ecdsa_privat"]  # berikan kunci ECDSA pengirim
            # Berkas bertanda tangan dimanipulasi (meniru gangguan di perjalanan), lalu diverifikasi
            # dengan kunci publik sesi.
            jejak = []
            data_uji = proses.buat_citra_uji(jenis, dipilih["file"], data_lain, parameter, kunci_ecdsa, jejak=jejak)
            img_uji = proses.buka_citra(data_uji)
            jejak.append(("Open image", "Pillow", "Image.open() / Image.load()", "Opened scenario image"))
            hasil = ringkas_verifikasi(proses.verifikasi_citra(img_uji, kunci_publik_sesi(s), jejak=jejak))
            # sisi pengirim: hash citra asli (dihitung saat penandatanganan)
            hasil["hash_ttd"] = dipilih["info"]["hash"]  # hash saat ditandatangani
            # sisi penerima: hash dihitung ulang dari citra yang diterima
            hasil["hash_uji"] = proses.hash_hex(img_uji)  # hash dari berkas yang diterima
            hasil["ada_paket"] = proses.ada_paket(img_uji)  # paket masih ada?
            hasil["manipulasi"] = "None" if jenis == "tanpa" else MANIPULASI_EN.get(jenis, jenis)  # nama gangguan
            if jenis in proses.MANIPULASI_DEMO:  # demo?
                # hash di paket ditulis penyerang untuk citra palsu, jadi cocok dengan berkas palsu itu
                hasil["alasan"] += (" In this simulation the hash in the package was written by the attacker "  # tambah penjelasan
                                    "for the forged image, so a matching hash does not mean the image is original.")
            nama = dipilih["info"].get("nama_berkas", dipilih["info"]["nama"])
            catat_jejak_verifikasi(s, "Status and Verification", nama, hasil, jejak,
                                    skenario=hasil["manipulasi"] if jenis != "tanpa" else "No disturbance")
            # Harapan: tanpa manipulasi -> VALID; ada manipulasi -> INVALID. Antarmuka membandingkan hasil dengan harapan ini.
            hasil["harapan"] = "VALID" if jenis == "tanpa" else "INVALID"  # hasil yang diharapkan
            s["uji"] = data_uji          # byte berkas JPEG hasil manipulasi (atau berkas apa adanya)
            s["uji_asal"] = dipilih["file"]      # berkas bertanda tangan sebelum gangguan
            s["uji_jenis"] = jenis
            s["uji_param"] = parameter
            # bagian mana yang diganggu dan seberapa banyak (tabel di bawah hasil verifikasi)
            hasil["rincian"] = uraikan_gangguan(  # susun tabel rincian
                jenis, proses.rincian_gangguan(jenis, dipilih["file"], data_uji, parameter), sesuai_uji)
            if hasil["cek_ms"] is not None:    # hanya bila kedua tanda tangan benar-benar diperiksa
                s["riwayat"].append({"kombinasi": dipilih["info"]["kombinasi"], "verif_ms": hasil["cek_ms"],  # catat waktunya
                                     "verif_total_ms": hasil["waktu_ms"], "hanya_verifikasi": True})
    return render_template("verifikasi.html", hasil=hasil, dipilih=dipilih, pesan=pesan,  # tampilkan halaman
                           m_citra=proses.MANIPULASI_CITRA, m_ttd=proses.MANIPULASI_TANDA_TANGAN,
                           m_demo=proses.MANIPULASI_DEMO,
                           daftar=s["citra"], waktu=time.time(), jenis=jenis, rencana=RENCANA_EN,
                           isian=request.form if request.method == "POST" else {},
                           bawaan=proses.PARAMETER_MANIPULASI)


@app.route("/gangguan/<bagian>")  # alamat gambar penjelas
def gambar_gangguan(bagian):  # fungsinya
    """Gambar penjelas gangguan terakhir di halaman Status and Verification.

    ditandai : citra yang diterima, bagian sasaran diberi kotak/lingkaran kuning
    peta     : peta perbedaan seluruh citra (merah = piksel berubah)
    zoom_asal, zoom_uji : perbesaran bagian yang sama dari citra asal dan citra yang diterima
    """
    s = sesi()  # data sesi
    if not s.get("uji") or not s.get("uji_asal"):  # belum ada hasil uji?
        abort(404)  # error 404
    jenis, asal, uji, param = s.get("uji_jenis"), s["uji_asal"], s["uji"], s.get("uji_param")  # ambil data uji terakhir
    try:  # coba
        if bagian == "ditandai":  # gambar dengan penanda
            data = proses.pratinjau_ditandai(jenis, uji, param)  # buat
        elif bagian == "peta":  # peta perbedaan
            data = proses.peta_beda(jenis, asal, uji, param)  # buat
        elif bagian in ("zoom_asal", "zoom_uji"):  # perbesaran
            data = proses.zoom(jenis, asal, uji, bagian.split("_")[1], param)[0]  # buat
        else:  # pilihan lain
            abort(404)  # error 404
    except Exception:  # gagal
        abort(404)  # error 404
    return send_file(io.BytesIO(data), mimetype="image/jpeg")  # kirim gambar


# ---------------------------------------------------------------- F-03 External File Verification
@app.route("/eksternal", methods=["GET", "POST"])  # halaman berkas luar
def eksternal():  # fungsinya
    s = sesi()  # data sesi
    hasil, pesan, paket_info, ada_paket = None, None, None, False  # nilai awal
    if request.method == "POST":  # tombol ditekan?
        berkas = request.files.get("citra")  # ambil berkas
        if not berkas or not berkas.filename:  # kosong?
            pesan = "Please choose an image file first."  # minta pilih
        elif Path(berkas.filename).suffix.lower() not in (".jpg", ".jpeg"):  # bukan JPEG?
            pesan = "Unsupported file format. Please upload a JPEG file."  # tolak
        else:  # lanjut
            data = berkas.read()  # baca byte
            try:  # coba
                img = proses.buka_citra(data)  # buka citra
            except Exception:  # gagal
                img, pesan = None, "The file cannot be read as an image."  # pesan galat
            if img is not None:  # berhasil?
                paket_info = proses.info_paket(img)      # None bila paket tidak ada atau rusak
                ada_paket = proses.ada_paket(img)        # membedakan "tidak ada" dan "rusak"
                # Verifikasi memakai kunci publik sesi ini DAN kunci publik tersimpan di JSON,
                # sehingga citra dari sesi sebelumnya (sebelum app.py dijalankan ulang) tetap bisa VALID.
                jejak = [("Open image", "Pillow", "Image.open() / Image.load()", "Opened uploaded image")]
                hasil = ringkas_verifikasi(proses.verifikasi_dengan_beberapa_kunci(
                    img, sumber_kunci_penerima(s), jejak=jejak))
                catat_jejak_verifikasi(s, "External File Verification", Path(berkas.filename).name, hasil, jejak)
                hasil["nama"] = berkas.filename  # nama berkas
                hasil["hash_uji"] = proses.hash_hex(img)  # hash hitung ulang
                s["uji"] = data  # simpan untuk pratinjau
    return render_template("eksternal.html", hasil=hasil, pesan=pesan, paket=paket_info, ada_paket=ada_paket,  # tampilkan halaman
                           ada_kunci=bool(s["kunci"]) or proses.ada_kunci_publik_tersimpan(), waktu=time.time())


# ---------------------------------------------------------------- F-04 Performance Comparison
@app.route("/kinerja")  # halaman perbandingan
def kinerja():  # fungsinya
    return _tampilkan_kinerja()  # tampilkan


def _tampilkan_kinerja(pesan_batch=None, pesan_verif=None, unggahan_batch_dilewati=()):  # menyusun data kinerja
    s = sesi()  # data sesi
    baris = []  # baris tabel
    for k, data in KOMBINASI.items():  # untuk tiap kombinasi
        ttd = [r for r in s["riwayat"] if r["kombinasi"] == k and not r.get("hanya_verifikasi")]  # riwayat tanda tangan
        ver = [r for r in s["riwayat"] if r["kombinasi"] == k and r.get("verif_ms") is not None]  # riwayat verifikasi
        if not ttd:  # belum dipakai?
            continue  # lewati
        rata = lambda daftar, kunci: statistics.mean(r[kunci] for r in daftar)  # fungsi rata-rata
        # KF-07: seluruh metrik Tabel 2.7 ditampilkan untuk setiap kombinasi yang sudah dijalankan
        baris.append({  # satu baris tabel
            "kombinasi": k, "kode_k": KODE_K[k], "algoritma": data["algoritma"], "level": data["level_nist"],
            "warna": WARNA_ALGORITMA.get(data["algoritma"], "#5B7DB1"),
            "n_ttd": len(ttd), "n_ver": len(ver),
            "keygen": s["keygen_ms"].get(k, 0.0),
            "ttd": rata(ttd, "ttd_ms"), "total": rata(ttd, "total_ms"),
            "verif": rata(ver, "verif_ms") if ver else 0.0,
            "verif_total": rata(ver, "verif_total_ms") if ver else 0.0,
            "kunci": ttd[-1]["kunci"], "sig_ecdsa": ttd[-1]["sig_ecdsa"], "sig_pqc": ttd[-1]["sig_pqc"],
            "pertambahan": rata(ttd, "pertambahan"), "pertambahan_persen": rata(ttd, "pertambahan_persen"),
        })
    # urutkan: keluarga algoritma, lalu level NIST
    baris.sort(key=lambda b: (URUTAN_ALGORITMA.index(b["algoritma"]) if b["algoritma"] in URUTAN_ALGORITMA else 99,
                              b["level"]))
    maks_ttd = max([b["ttd"] for b in baris] + [1e-9])  # nilai terbesar untuk skala grafik
    maks_ver = max([b["verif"] for b in baris] + [1e-9])  # sama, untuk verifikasi
    legenda = [(a, WARNA_ALGORITMA[a]) for a in URUTAN_ALGORITMA if any(b["algoritma"] == a for b in baris)]  # keterangan warna
    batch = _BATCH.get(session.get("kode"))  # batch milik sesi
    return render_template("kinerja.html", baris=baris, maks_ttd=maks_ttd, maks_ver=maks_ver, legenda=legenda,
                           jumlah_berkas_batch=len(berkas_batch_selesai(batch)),
                           maks_batch_verif=proses.MAKS_BATCH_CITRA * len(KOMBINASI),  # tampilkan halaman
                           batch=batch, ringkasan_batch=_ringkasan_batch(batch), pesan_batch=pesan_batch,
                           unggahan_batch_dilewati=unggahan_batch_dilewati,
                           verif_batch=s.get("verif_batch"), pesan_verif=pesan_verif,
                           kode_k=KODE_K, kelompok=kombinasi_per_algoritma(), maks_batch=proses.MAKS_BATCH_CITRA)


# ---------------------------------------------------------------- F-05 Batch Test (banyak citra sekaligus)
# Banyak citra (ZIP atau beberapa JPEG) diuji dengan kombinasi yang dipilih dalam satu kali proses.
# Prosesnya bisa beberapa menit (SLH-DSA varian s lambat), jadi dijalankan di thread terpisah dan
# halaman menanyakan progresnya setiap detik. Hasilnya untuk demonstrasi, bukan data Bab IV.
def _ringkasan_batch(batch):  # rata-rata hasil batch
    """Rata-rata per kombinasi dari hasil batch, urut K1-K17."""
    if not batch or not batch["baris"]:  # belum ada hasil?
        return []  # daftar kosong
    hasil = []  # wadah
    for k in KOMBINASI:  # untuk tiap kombinasi
        b = [x for x in batch["baris"] if x["kombinasi"] == k]  # ambil barisnya
        if not b:  # kosong?
            continue  # lewati
        def rata(kunci):
            nilai = [x[kunci] for x in b if x[kunci] is not None]
            return statistics.mean(nilai) if nilai else None
        hasil.append({  # satu baris ringkasan
            "kombinasi": k, "kode_k": KODE_K[k], "n": len(b),
            "n_valid": sum(x["status"] == "VALID" for x in b),
            "keygen": batch["keygen_ms"].get(k, 0.0),
            "ttd": rata("waktu_tanda_tangan_ms"), "total": rata("waktu_penandatanganan_total_ms"),
            "verif": rata("waktu_cek_ttd_ms"), "verif_total": rata("waktu_verifikasi_total_ms"),
            "sig_pqc": b[-1]["sig_pqc_byte"], "persen": rata("pertambahan_file_persen"),
            "n_bertanda": sum(1 for x in batch["simpan"]["berkas"] if x[0] == k),
        })
    return hasil  # kembalikan


def _jalankan_batch(job, daftar_citra, daftar_kombinasi):  # pekerjaan di latar belakang
    """Isi thread latar belakang: memanggil proses.uji_batch dan mencatat progres ke job."""
    def progres(selesai, total, keterangan):  # fungsi pelapor progres
        job.update(selesai=selesai, total=total, keterangan=keterangan)  # perbarui status
    try:  # coba
        job["baris"], job["keygen_ms"] = proses.uji_batch(  # jalankan uji batch
            daftar_citra, daftar_kombinasi, progres=progres, dibatalkan=lambda: job["batal"],
            simpan=job["simpan"], jejak_batch=job["jejak"])
        status_akhir = "dibatalkan" if job["batal"] else "selesai"
    except Exception as e:                       # galat ditampilkan, server tetap berjalan
        status_akhir = "gagal"
        job["galat"] = f"{type(e).__name__}: {e}"
    # Kunci publik Batch Test juga dicatat ke JSON, agar ZIP citra bertanda tangan tetap dapat
    # diverifikasi setelah app.py dijalankan ulang. Dijalankan juga bila batch dibatalkan atau gagal,
    # karena citra yang sudah ditandatangani mungkin telah diunduh.
    for kunci_pub in job["simpan"]["kunci_publik"].values():  # untuk tiap kunci publik batch
        try:  # penyimpanan kunci tidak boleh menggagalkan batch
            proses.simpan_kunci_publik(kunci_pub, "batch")  # catat ke JSON
        except Exception as e:  # mis. folder tidak bisa ditulis
            job["galat"] = (job["galat"] or "") + f" (public key not saved: {type(e).__name__})"  # beri tahu
    # Halaman hasil membaca durasi setelah status akhir terlihat.
    job.update(durasi_s=time.time() - job["mulai"], status=status_akhir)


@app.route("/kinerja/batch", methods=["POST"])  # alamat mulai batch
def batch_mulai():  # fungsinya
    sesi()  # pastikan sesi ada
    kode = session["kode"]  # kode sesi
    lama = _BATCH.get(kode)  # batch sebelumnya
    if lama and lama["status"] == "berjalan":  # masih berjalan?
        return _tampilkan_kinerja("A batch test is still running. Please wait or stop it first.")  # tolak
    berkas = [(f.filename, f.read()) for f in request.files.getlist("berkas") if f and f.filename]  # baca semua unggahan
    daftar_kombinasi = list(dict.fromkeys(k for k in request.form.getlist("kombinasi") if k in KOMBINASI))  # kombinasi yang dipilih
    if not berkas:  # tidak ada berkas?
        return _tampilkan_kinerja("Please choose a ZIP file or several JPEG images first.")  # pesan
    if not daftar_kombinasi:  # tidak ada kombinasi?
        return _tampilkan_kinerja("Please choose at least one hybrid combination.")  # pesan
    daftar_citra, dilewati = proses.baca_berkas_batch(berkas, hanya_belum_bertanda=True)
    if not daftar_citra:  # tidak ada citra?
        return _tampilkan_kinerja("No unsigned JPEG could be processed. Use Batch Verification for signed images.",
                                  unggahan_batch_dilewati=dilewati)
    job = {"status": "berjalan", "selesai": 0, "total": len(daftar_citra) * len(daftar_kombinasi),  # data status pekerjaan
           "keterangan": "", "batal": False, "galat": None, "baris": [], "keygen_ms": {},
           "n_citra": len(daftar_citra), "n_kombinasi": len(daftar_kombinasi),
           "kombinasi": daftar_kombinasi,          # agar pilihan checkbox tetap setelah halaman dimuat ulang
           "simpan": {"kunci_publik": {}, "berkas": []},   # citra bertanda tangan + kunci publik (F-06)
           "dilewati": dilewati, "mulai": time.time(), "durasi_s": None, "jejak": []}
    _BATCH[kode] = job  # simpan
    threading.Thread(target=_jalankan_batch, args=(job, daftar_citra, daftar_kombinasi), daemon=True).start()  # jalankan di thread terpisah
    return redirect(url_for("kinerja") + "#batch")  # kembali ke halaman kinerja


@app.route("/kinerja/batch/status")  # alamat cek progres
def batch_status():  # fungsinya
    job = _BATCH.get(session.get("kode"))  # ambil pekerjaan
    if not job:  # tidak ada?
        return jsonify({"status": "kosong"})  # status kosong
    return jsonify({k: job[k] for k in ("status", "selesai", "total", "keterangan", "galat")})  # kirim progres (JSON)


@app.route("/kinerja/batch/stop", methods=["POST"])  # alamat tombol stop
def batch_stop():  # fungsinya
    job = _BATCH.get(session.get("kode"))  # ambil pekerjaan
    if job and job["status"] == "berjalan":  # sedang berjalan?
        job["batal"] = True  # minta berhenti
    return redirect(url_for("kinerja") + "#batch")  # kembali ke halaman


@app.route("/kinerja/batch/unduh")  # alamat unduh CSV
def batch_unduh():  # fungsinya
    """Rincian hasil batch (1 baris = 1 citra x 1 kombinasi) dalam CSV."""
    job = _BATCH.get(session.get("kode"))  # ambil pekerjaan
    if not job or not job["baris"]:  # belum ada hasil?
        abort(404)  # error 404
    teks = io.StringIO()  # penampung teks
    kolom = ["kode"] + list(job["baris"][0].keys())  # judul kolom
    w = csv.DictWriter(teks, fieldnames=kolom)  # penulis CSV
    w.writeheader()  # tulis judul
    for x in job["baris"]:  # untuk tiap baris
        w.writerow({"kode": KODE_K[x["kombinasi"]], **x})  # tulis dengan nomor K
    return send_file(io.BytesIO(teks.getvalue().encode("utf-8")), mimetype="text/csv",  # kirim berkas CSV
                     as_attachment=True, download_name="batch_test_results.csv")


# ---------------------------------------------------------------- F-06 Batch Verification
# Sisi penerima untuk Batch Test: citra bertanda tangan dari batch diunduh sebagai ZIP (per kombinasi),
# boleh diubah, lalu diunggah kembali dan diverifikasi sekaligus. Status setiap citra ditentukan oleh
# aturan AND yang sama dengan halaman Status and Verification (Tabel 3.13).
def _nama_aman(teks):  # membersihkan nama berkas
    return re.sub(r"[^A-Za-z0-9._-]+", "_", teks).strip("_")  # ganti karakter aneh dengan _


@app.route("/kinerja/batch/citra/<kode_k>")  # alamat unduh ZIP
def batch_unduh_citra(kode_k):  # fungsinya
    """ZIP berisi citra JPEG bertanda tangan untuk satu kombinasi dari batch terakhir."""
    job = _BATCH.get(session.get("kode"))  # ambil pekerjaan
    kombinasi = next((k for k, v in KODE_K.items() if v == kode_k), None)  # cari kombinasi dari nomor K
    if not job or kombinasi is None:  # tidak ditemukan?
        abort(404)  # error 404
    berkas = [(nama, isi) for k, nama, isi in job["simpan"]["berkas"] if k == kombinasi]  # pilih berkas kombinasi itu
    if not berkas:  # kosong?
        abort(404)  # error 404
    buf = io.BytesIO()  # penampung
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as arsip:   # JPEG sudah terkompresi
        for nama, isi in berkas:  # untuk tiap citra
            arsip.writestr(nama, isi)  # masukkan ke ZIP
    buf.seek(0)  # kembali ke awal
    nama_zip = f"signed_{kode_k}_{_nama_aman(KOMBINASI[kombinasi]['label'])}.zip"  # nama berkas ZIP
    return send_file(buf, mimetype="application/zip", as_attachment=True, download_name=nama_zip)  # kirim


def berkas_batch_selesai(job):
    if job and job["status"] in ("selesai", "dibatalkan"):
        return job["simpan"]["berkas"]
    return ()


def entri_batch(berkas):
    """Nama ZIP yang unik untuk setiap pasangan citra dan kombinasi."""
    for nomor, (kombinasi, nama, isi) in enumerate(berkas, start=1):
        stem = _nama_aman(Path(nama).stem) or "image"
        yield f"{KODE_K[kombinasi]}/{nomor:03d}_{stem}.jpg", isi


@app.route("/kinerja/batch/citra")
def batch_unduh_semua_citra():
    berkas = berkas_batch_selesai(_BATCH.get(session.get("kode")))
    if not berkas:
        abort(404)
    buf = tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024, mode="w+b")
    try:
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as arsip:
            for nama, isi in entri_batch(berkas):
                arsip.writestr(nama, isi)
        ukuran = buf.tell()
        buf.seek(0)
        respons = send_file(buf, mimetype="application/zip", as_attachment=True,
                            download_name="signed_all_combinations.zip")
    except Exception:
        buf.close()
        raise
    respons.content_length = ukuran
    return respons


@app.route("/kinerja/batch/verifikasi", methods=["POST"])  # alamat verifikasi massal
def batch_verifikasi():  # fungsinya
    s = sesi()  # data sesi
    job = _BATCH.get(session.get("kode"))
    dari_batch = request.form.get("sumber") == "batch"
    if dari_batch:
        daftar_citra, dilewati = list(entri_batch(berkas_batch_selesai(job))), []
        if not daftar_citra:
            return _tampilkan_kinerja(pesan_verif="No completed Batch Test results are available.")
    else:
        berkas = [(f.filename, f.read()) for f in request.files.getlist("berkas_verif") if f and f.filename]
        if not berkas:
            return _tampilkan_kinerja(pesan_verif="Please choose a ZIP file or several signed JPEG images first.")
        daftar_citra, dilewati = proses.baca_berkas_batch(
            berkas, maks_citra=proses.MAKS_BATCH_CITRA * len(KOMBINASI),
            maks_byte=app.config["MAX_CONTENT_LENGTH"], nama_dengan_folder=True)
        if not daftar_citra:
            return _tampilkan_kinerja(pesan_verif="No JPEG image could be read from the uploaded files.")
    # Kunci publik: dari Batch Test terakhir, dari halaman Sign Image (sesi), dan dari berkas JSON
    # (kunci sesi-sesi sebelumnya). Satu kombinasi bisa punya beberapa pasangan kunci; semuanya
    # dicoba, batch lebih dulu karena ZIP biasanya berasal dari batch.
    kunci_batch = dict(job["simpan"]["kunci_publik"]) if job else {}  # kunci publik batch
    daftar_kunci = sumber_kunci_penerima(s, kunci_batch)  # batch + sesi + JSON
    baris = []  # wadah hasil
    for nama, hasil in proses.verifikasi_batch(daftar_citra, daftar_kunci, rekam_jejak=True):
        r = ringkas_verifikasi(hasil)  # rapikan hasil
        r["nama"] = nama  # nama berkas
        r["kode_k"] = KODE_K.get(r["kombinasi"], "–")  # nomor K
        r["jejak"] = hasil["jejak"]
        baris.append(r)  # tambahkan
    s["verif_batch"] = {"baris": baris, "dilewati": dilewati,
                        "sumber": "Latest Batch Test" if dari_batch else "Uploaded files",
                        "n_valid": sum(r["status"] == "VALID" for r in baris)}
    return redirect(url_for("kinerja") + "#verif-batch")  # kembali ke halaman


# ---------------------------------------------------------------- F-07 Configuration
@app.route("/konfigurasi", methods=["GET", "POST"])  # halaman konfigurasi
def konfigurasi():  # fungsinya
    """Menampilkan konfigurasi sistem dan membuktikan pustaka kriptografi benar-benar dipanggil.

    GET  : menampilkan konfigurasi sistem dan hasil Sign Image terakhir di sesi ini.
    POST : menjalankan uji pemanggilan pustaka untuk kombinasi yang dipilih (tombol Run test).
    """
    uji, pesan = None, None  # nilai awal
    dipilih = request.form.get("kombinasi") if request.method == "POST" else None  # kombinasi yang dipilih pengguna
    if request.method == "POST":  # tombol ditekan?
        if dipilih not in KOMBINASI:  # pilihan tidak dikenal?
            pesan = "Please choose one of the listed combinations."  # tolak
        else:  # pilihan benar
            try:  # coba jalankan uji
                uji = proses.uji_pustaka(dipilih)  # bangkitkan kunci, tanda tangani, verifikasi
            except Exception as e:                 # galat ditampilkan, server tetap berjalan
                pesan = f"The test could not be run: {type(e).__name__}: {e}"  # tampilkan galatnya
    s = sesi()
    aktivitas_sesi = [c["info"] for c in reversed(s["citra"])]
    aktivitas = None
    if aktivitas_sesi:
        id_citra = request.args.get("citra")
        aktivitas = next((info for info in aktivitas_sesi if info["id"] == id_citra), aktivitas_sesi[0])
    jejak_verifikasi = list(reversed(s.get("jejak_verifikasi", [])))
    id_verifikasi = request.args.get("verifikasi")
    verifikasi_pilihan = next((r for r in jejak_verifikasi if r["id"] == id_verifikasi),
                              jejak_verifikasi[0] if jejak_verifikasi else None)
    return render_template("konfigurasi.html",  # tampilkan halaman
                           cfg=proses.konfigurasi(),  # konfigurasi sistem dan pustaka
                           aktivitas=aktivitas, aktivitas_sesi=aktivitas_sesi, kombinasi=KOMBINASI,
                           jejak_verifikasi=jejak_verifikasi, verifikasi_pilihan=verifikasi_pilihan,
                           batch_test=_BATCH.get(session.get("kode")), batch_verif=s.get("verif_batch"),
                           en_status=en_status, en_alasan=en_alasan,
                           uji=uji, pesan=pesan, dipilih=dipilih,  # hasil uji dan pilihan
                           kelompok=kombinasi_per_algoritma())  # pilihan kombinasi


@app.route("/reset")  # alamat reset
def reset():  # fungsinya
    job = _BATCH.pop(session.get("kode"), None)  # ambil dan hapus batch
    if job:  # ada?
        job["batal"] = True                      # hentikan batch yang masih berjalan
    _SESI.pop(session.get("kode"), None)  # hapus data sesi
    session.clear()  # kosongkan cookie
    return redirect(url_for("beranda"))  # kembali ke awal


if __name__ == "__main__":  # dijalankan langsung?
    # debug=False: bila terjadi error saat demo, yang tampil halaman error biasa, bukan
    # debugger Werkzeug yang memperlihatkan kode. Untuk pengembangan: FLASK_DEBUG=1 python app.py
    import os  # untuk membaca variabel lingkungan
    app.run(host="127.0.0.1", port=5000, debug=os.environ.get("FLASK_DEBUG") == "1")  # jalankan server di komputer sendiri