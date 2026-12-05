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
dikirim ke browser.

Cara menjalankan (di WSL, venv-wsl aktif, dari folder simulator_hybrid):
    python app.py
lalu buka http://127.0.0.1:5000 di browser.
"""

import io
import re
import secrets
import zipfile
import csv
import statistics
import threading
import time
from pathlib import Path

from flask import Flask, abort, jsonify, redirect, render_template, request, send_file, session, url_for

from core import proses

KOMBINASI = proses.KOMBINASI   # daftar 17 kombinasi, diambil lewat proses.py
KODE_K = {kode: f"K{i}" for i, kode in enumerate(KOMBINASI, 1)}   # urutan sama dengan Tabel 3.11

app = Flask(__name__)
app.secret_key = secrets.token_hex(16)
app.config["MAX_CONTENT_LENGTH"] = 30 * 1024 * 1024   # batas unggah 30 MB
app.jinja_env.globals["zip"] = zip                    # dipakai template untuk menandai karakter hash yang berbeda

_SESI = {}                     # {kode_sesi: data sesi}, hanya di memori server
_BATCH = {}                    # {kode_sesi: status uji banyak citra}, dijalankan di thread terpisah
MAKS_CITRA_PER_SESI = 20       # agar memori server tidak penuh

# Urutan dan warna keluarga algoritma (untuk pilihan kombinasi, tabel, dan grafik)
URUTAN_ALGORITMA = ["ML-DSA", "Falcon", "SLH-DSA-SHA2-f", "SLH-DSA-SHA2-s", "SLH-DSA-SHAKE-f", "SLH-DSA-SHAKE-s"]
WARNA_ALGORITMA = {"ML-DSA": "#5B7DB1", "Falcon": "#E39B3A", "SLH-DSA-SHA2-f": "#5BA36B",
                   "SLH-DSA-SHA2-s": "#2E6B30", "SLH-DSA-SHAKE-f": "#B565A7", "SLH-DSA-SHAKE-s": "#7A3E73"}

# ---------------------------------------------------------------- terjemahan tampilan (KNF-02)
STATUS_EN = {"VALID": "VALID", "TIDAK VALID": "INVALID"}

# Alasan mengikuti Tabel 3.13 (Aturan Penentuan Hasil Verifikasi).
# Kunci di kiri HARUS sama persis dengan teks alasan di core/proses.py.
# Kondisi 1 (paket tidak ditemukan / tidak lengkap / kunci publik tidak tersedia) memakai alasan
# "Signature cannot be checked", diikuti penyebabnya agar pengguna tahu masalahnya.
ALASAN_EN = {
    "Tanda tangan tidak ditemukan pada citra.":
        "Signature cannot be checked: signature not found in the image.",
    "Paket tanda tangan rusak atau tidak lengkap.":
        "Signature cannot be checked: signature package is incomplete.",
    "Ditemukan lebih dari satu paket tanda tangan.":
        "Signature cannot be checked: more than one signature package was found.",
    "Kunci publik untuk kombinasi ini tidak tersedia.":
        "Signature cannot be checked: public key is not available in this session.",
    "Citra asli dan tidak berubah sejak ditandatangani.": "Image has not changed since it was signed.",
    "Kedua tanda tangan tidak cocok: citra telah berubah atau tanda tangan tidak sah.":
        "Both signatures do not match.",
    "Tanda tangan ECDSA tidak cocok.": "ECDSA signature does not match.",
    "Tanda tangan pasca-kuantum tidak cocok.": "Post-quantum signature does not match.",
}

# Keterangan tambahan untuk citra INVALID, dari perbandingan hash tersimpan dan hash dihitung ulang.
# Kunci di kiri HARUS sama persis dengan teks di core/proses.py (_keterangan). Tidak memengaruhi status.
KETERANGAN_EN = {
    "Isi berkas sama dengan saat ditandatangani; yang tidak cocok adalah tanda tangan "
    "atau kunci penandatangannya.":
        "The file content is the same as when it was signed; the signature or the signing key does not match.",
    "Hash berkas berbeda dengan hash yang tercatat di paket: isi berkas berubah sejak "
    "ditandatangani, atau paket berasal dari berkas lain.":
        "The file hash differs from the hash recorded in the package: the file has changed since it "
        "was signed, or the package comes from another file.",
}

MANIPULASI_EN = {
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
}


def en_status(status):
    return STATUS_EN.get(status, status)


def en_alasan(alasan):
    return ALASAN_EN.get(alasan, alasan)


def en_keterangan(teks):
    return KETERANGAN_EN.get(teks, teks)


app.jinja_env.globals["en_manipulasi"] = lambda nama: MANIPULASI_EN.get(nama, nama)


# ---------------------------------------------------------------- bantuan
def sesi():
    """Mengambil data sesi milik browser ini (membuat baru jika belum ada)."""
    kode = session.get("kode")
    if kode not in _SESI:
        kode = secrets.token_hex(8)
        session["kode"] = kode
        _SESI[kode] = {"kunci": {}, "keygen_ms": {}, "citra": [], "riwayat": [], "uji": None,
                       "verif_batch": None}
    return _SESI[kode]


def kunci_untuk(s, kombinasi):
    """Kunci dibangkitkan satu kali per kombinasi per sesi."""
    if kombinasi not in s["kunci"]:
        kunci, ms = proses.ukur_keygen(kombinasi)
        s["kunci"][kombinasi] = kunci
        s["keygen_ms"][kombinasi] = ms
    return s["kunci"][kombinasi]


def kunci_publik_sesi(s):
    return proses.kunci_publik(s["kunci"])


def status_dari(hasil):
    if "status" in hasil:
        return hasil["status"]
    return "VALID" if hasil.get("valid") else "TIDAK VALID"


def cocok(hasil, nama):
    """Hasil pemeriksaan satu tanda tangan: True / False / None (tidak diperiksa)."""
    return hasil.get(f"{nama}_cocok", hasil.get(nama))


def ringkas_verifikasi(hasil):
    status = status_dari(hasil)
    alasan = en_alasan(hasil.get("alasan", ""))
    if hasil.get("keterangan"):                 # penjelasan tambahan dari hash tersimpan di paket
        alasan = f"{alasan} {en_keterangan(hasil['keterangan'])}"
    return {
        "status": status,                       # status asli dari core (VALID / TIDAK VALID)
        "status_en": en_status(status),         # status yang ditampilkan (VALID / INVALID)
        "ecdsa": cocok(hasil, "ecdsa"),
        "pqc": cocok(hasil, "pqc"),
        "alasan": alasan,
        "kombinasi": hasil.get("kombinasi"),
        "nama_berkas_asal": hasil.get("nama_berkas_asal"),
        "hash_tersimpan": hasil.get("hash_tersimpan"),
        # Tabel 2.7: waktu verifikasi = pemeriksaan kedua tanda tangan saja (waktu_cek_ttd_ms);
        # None bila tanda tangan tidak sempat diperiksa (paket tidak ada / rusak / kunci tidak ada).
        "cek_ms": hasil.get("waktu_cek_ttd_ms"),
        # waktu proses verifikasi keseluruhan: baca paket + hash ulang + pemeriksaan tanda tangan
        "waktu_ms": hasil.get("waktu_verifikasi_ms", 0.0),
    }


def kombinasi_per_algoritma():
    """Mengelompokkan 17 kombinasi per keluarga algoritma, untuk pilihan di halaman Sign Image."""
    kelompok = {a: [] for a in URUTAN_ALGORITMA}
    for kode, data in KOMBINASI.items():
        kelompok.setdefault(data["algoritma"], []).append((kode, data))
    return [(a, daftar) for a, daftar in kelompok.items() if daftar]


@app.context_processor
def data_umum():
    return {"KOMBINASI": KOMBINASI, "halaman": request.endpoint}


@app.errorhandler(413)
def terlalu_besar(_):
    return render_template("pesan.html", pesan="The file exceeds the 30 MB upload limit."), 413


@app.route("/")
def beranda():
    """Halaman awal langsung diarahkan ke Sign Image (simulator tanpa dashboard)."""
    return redirect(url_for("sign"))


# ---------------------------------------------------------------- F-01 Sign Image
@app.route("/sign", methods=["GET", "POST"])
def sign():
    s = sesi()
    pesan, hasil = None, None
    if request.method == "POST":
        berkas = request.files.get("citra")
        kombinasi = request.form.get("kombinasi")
        if not berkas or not berkas.filename:
            pesan = "Please choose an image file first."
        elif Path(berkas.filename).suffix.lower() not in (".jpg", ".jpeg"):
            pesan = "Unsupported image format. Please upload a JPEG file."
        elif kombinasi not in KOMBINASI:
            pesan = "Please choose one of the hybrid combinations."
        else:
            data_asli = berkas.read()                 # file asli sebelum ditandatangani
            try:
                img = proses.buka_citra(data_asli)
            except Exception:
                img = None
                pesan = "The file cannot be read as an image."
            if img is not None:
                kunci = kunci_untuk(s, kombinasi)
                jpeg_ttd, info = proses.tandatangani_citra(img, kunci, nama_berkas=berkas.filename)
                cek = proses.verifikasi_citra(proses.buka_citra(jpeg_ttd), kunci_publik_sesi(s))
                hasil = {
                    "id": secrets.token_hex(4),
                    "nama": Path(berkas.filename).stem,
                    "kombinasi": kombinasi,
                    "lebar": img.size[0], "tinggi": img.size[1], "mode": img.mode,
                    "hash": proses.hash_hex(img),
                    "keygen_ms": s["keygen_ms"][kombinasi],
                    "hash_ms": info.get("waktu_hash_ms", 0.0),
                    "ttd_ms": info.get("waktu_tanda_tangan_ms", 0.0),
                    "simpan_ms": info.get("waktu_simpan_ms", 0.0),
                    "total_ms": info.get("waktu_total_ms", 0.0),
                    "verif_ms": cek.get("waktu_cek_ttd_ms") or 0.0,          # waktu verifikasi (Tabel 2.7)
                    "verif_total_ms": cek.get("waktu_verifikasi_ms", 0.0),   # proses verifikasi keseluruhan
                    "sig_ecdsa": info.get("ukuran_sig_ecdsa"),
                    "sig_pqc": info.get("ukuran_sig_pqc"),
                    "paket": info.get("ukuran_paket"),
                    "file_asli": info.get("ukuran_file_asli"),
                    "file_bertanda": info.get("ukuran_file_bertanda"),
                    "pertambahan": info.get("pertambahan_file"),
                    "pertambahan_persen": (100.0 * info["pertambahan_file"] / info["ukuran_file_asli"]
                                           if info.get("ukuran_file_asli") else 0.0),
                    "kunci": proses.ukuran_kunci(kunci),
                    "waktu": time.strftime("%H:%M:%S"),
                }
                s["citra"].append({"id": hasil["id"], "asli": data_asli, "file": jpeg_ttd, "info": hasil})
                s["citra"] = s["citra"][-MAKS_CITRA_PER_SESI:]
                s["riwayat"].append(hasil)
    return render_template("sign.html", pesan=pesan, hasil=hasil, kelompok=kombinasi_per_algoritma(),
                           dipilih=request.form.get("kombinasi"))


def _cari_citra(s, id_citra):
    for c in s["citra"]:
        if c["id"] == id_citra:
            return c
    abort(404)


@app.route("/unduh/<id_citra>")
def unduh(id_citra):
    c = _cari_citra(sesi(), id_citra)
    return send_file(io.BytesIO(c["file"]), mimetype="image/jpeg", as_attachment=True,
                     download_name=f"{c['info']['nama']}_signed.jpg")


@app.route("/gambar/<id_citra>")
def gambar(id_citra):
    s = sesi()
    if id_citra == "uji":
        if not s["uji"]:
            abort(404)
        data = s["uji"]
    else:
        data = _cari_citra(s, id_citra)["file"]
    try:
        return send_file(io.BytesIO(proses.pratinjau(data)), mimetype="image/jpeg")
    except Exception:
        abort(404)


@app.route("/asli/<id_citra>")
def gambar_asli(id_citra):
    """Pratinjau citra asli sebelum ditandatangani (sisi pengirim)."""
    c = _cari_citra(sesi(), id_citra)
    try:
        return send_file(io.BytesIO(proses.pratinjau(c["asli"])), mimetype="image/jpeg")
    except Exception:
        abort(404)


# ---------------------------------------------------------------- F-02 Status and Verification
# Halaman ini memperagakan alur pengiriman citra:
#   sisi pengirim : citra asli -> hash asli -> ditandatangani (sigma1 ECDSA, sigma2 PQC)
#   perjalanan    : citra dapat mengalami manipulasi (atau tidak)
#   sisi penerima : hash dihitung ulang -> sigma1 dan sigma2 diperiksa dengan kunci publik -> aturan AND
@app.route("/verifikasi", methods=["GET", "POST"])
def verifikasi():
    s = sesi()
    hasil, dipilih, jenis, pesan = None, None, "tanpa", None
    if request.method == "POST" and s["citra"]:
        dipilih = _cari_citra(s, request.form.get("citra"))
        jenis = request.form.get("manipulasi", "tanpa")
        if jenis != "tanpa" and jenis not in proses.MANIPULASI_CITRA + proses.MANIPULASI_TANDA_TANGAN:
            abort(400)
        # citra lain dengan kombinasi yang sama, untuk manipulasi "penukaran paket"
        lain = [c for c in s["citra"] if c["id"] != dipilih["id"]
                and c["info"]["kombinasi"] == dipilih["info"]["kombinasi"]]
        data_lain = lain[-1]["file"] if lain else None
        if jenis.startswith("Penukaran") and data_lain is None:
            pesan = "Package swap needs at least two images signed with the same combination."
        else:
            data_uji = proses.buat_citra_uji(jenis, dipilih["file"], data_lain)
            img_uji = proses.buka_citra(data_uji)
            hasil = ringkas_verifikasi(proses.verifikasi_citra(img_uji, kunci_publik_sesi(s)))
            # sisi pengirim: hash citra asli (dihitung saat penandatanganan)
            hasil["hash_ttd"] = dipilih["info"]["hash"]
            # sisi penerima: hash dihitung ulang dari citra yang diterima
            hasil["hash_uji"] = proses.hash_hex(img_uji)
            hasil["ada_paket"] = proses.ada_paket(img_uji)
            hasil["manipulasi"] = "None" if jenis == "tanpa" else MANIPULASI_EN.get(jenis, jenis)
            hasil["harapan"] = "VALID" if jenis == "tanpa" else "INVALID"
            # keterangan apa yang berubah, dihitung dari berkas pengirim vs berkas penerima
            hasil["perubahan"] = proses.jelaskan_perubahan(jenis, dipilih["file"], data_uji)
            s["uji"] = data_uji          # byte berkas JPEG hasil manipulasi (atau berkas apa adanya)
            if hasil["cek_ms"] is not None:    # hanya bila kedua tanda tangan benar-benar diperiksa
                s["riwayat"].append({"kombinasi": dipilih["info"]["kombinasi"], "verif_ms": hasil["cek_ms"],
                                     "verif_total_ms": hasil["waktu_ms"], "hanya_verifikasi": True})
    return render_template("verifikasi.html", hasil=hasil, dipilih=dipilih, pesan=pesan,
                           m_citra=proses.MANIPULASI_CITRA, m_ttd=proses.MANIPULASI_TANDA_TANGAN,
                           daftar=s["citra"], waktu=time.time(), jenis=jenis)


# ---------------------------------------------------------------- F-03 External File Verification
@app.route("/eksternal", methods=["GET", "POST"])
def eksternal():
    s = sesi()
    hasil, pesan, paket_info, ada_paket = None, None, None, False
    if request.method == "POST":
        berkas = request.files.get("citra")
        if not berkas or not berkas.filename:
            pesan = "Please choose an image file first."
        elif Path(berkas.filename).suffix.lower() not in (".jpg", ".jpeg"):
            pesan = "Unsupported file format. Please upload a JPEG file."
        else:
            data = berkas.read()
            try:
                img = proses.buka_citra(data)
            except Exception:
                img, pesan = None, "The file cannot be read as an image."
            if img is not None:
                paket_info = proses.info_paket(img)      # None bila paket tidak ada atau rusak
                ada_paket = proses.ada_paket(img)        # membedakan "tidak ada" dan "rusak"
                hasil = ringkas_verifikasi(proses.verifikasi_citra(img, kunci_publik_sesi(s)))
                hasil["nama"] = berkas.filename
                hasil["hash_uji"] = proses.hash_hex(img)
                s["uji"] = data
    return render_template("eksternal.html", hasil=hasil, pesan=pesan, paket=paket_info, ada_paket=ada_paket,
                           ada_kunci=bool(s["kunci"]), waktu=time.time())


# ---------------------------------------------------------------- F-04 Performance Comparison
@app.route("/kinerja")
def kinerja():
    return _tampilkan_kinerja()


def _tampilkan_kinerja(pesan_batch=None, pesan_verif=None):
    s = sesi()
    baris = []
    for k, data in KOMBINASI.items():
        ttd = [r for r in s["riwayat"] if r["kombinasi"] == k and not r.get("hanya_verifikasi")]
        ver = [r for r in s["riwayat"] if r["kombinasi"] == k and r.get("verif_ms") is not None]
        if not ttd:
            continue
        rata = lambda daftar, kunci: statistics.mean(r[kunci] for r in daftar)
        # KF-07: seluruh metrik Tabel 2.7 ditampilkan untuk setiap kombinasi yang sudah dijalankan
        baris.append({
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
    maks_ttd = max([b["ttd"] for b in baris] + [1e-9])
    maks_ver = max([b["verif"] for b in baris] + [1e-9])
    legenda = [(a, WARNA_ALGORITMA[a]) for a in URUTAN_ALGORITMA if any(b["algoritma"] == a for b in baris)]
    batch = _BATCH.get(session.get("kode"))
    return render_template("kinerja.html", baris=baris, maks_ttd=maks_ttd, maks_ver=maks_ver, legenda=legenda,
                           batch=batch, ringkasan_batch=_ringkasan_batch(batch), pesan_batch=pesan_batch,
                           verif_batch=s.get("verif_batch"), pesan_verif=pesan_verif,
                           kode_k=KODE_K, kelompok=kombinasi_per_algoritma(), maks_batch=proses.MAKS_BATCH_CITRA)


# ---------------------------------------------------------------- F-05 Batch Test (banyak citra sekaligus)
# Banyak citra (ZIP atau beberapa JPEG) diuji dengan kombinasi yang dipilih dalam satu kali proses.
# Prosesnya bisa beberapa menit (SLH-DSA varian s lambat), jadi dijalankan di thread terpisah dan
# halaman menanyakan progresnya setiap detik. Hasilnya untuk demonstrasi, bukan data Bab IV.
def _ringkasan_batch(batch):
    """Rata-rata per kombinasi dari hasil batch, urut K1-K17."""
    if not batch or not batch["baris"]:
        return []
    hasil = []
    for k in KOMBINASI:
        b = [x for x in batch["baris"] if x["kombinasi"] == k]
        if not b:
            continue
        rata = lambda kunci: statistics.mean(x[kunci] for x in b if x[kunci] is not None)
        hasil.append({
            "kombinasi": k, "kode_k": KODE_K[k], "n": len(b),
            "n_valid": sum(x["status"] == "VALID" for x in b),
            "keygen": batch["keygen_ms"].get(k, 0.0),
            "ttd": rata("waktu_tanda_tangan_ms"), "total": rata("waktu_penandatanganan_total_ms"),
            "verif": rata("waktu_cek_ttd_ms"), "verif_total": rata("waktu_verifikasi_total_ms"),
            "sig_pqc": b[-1]["sig_pqc_byte"], "persen": rata("pertambahan_file_persen"),
            "n_bertanda": sum(1 for x in batch["simpan"]["berkas"] if x[0] == k),
        })
    return hasil


def _jalankan_batch(job, daftar_citra, daftar_kombinasi):
    """Isi thread latar belakang: memanggil proses.uji_batch dan mencatat progres ke job."""
    def progres(selesai, total, keterangan):
        job.update(selesai=selesai, total=total, keterangan=keterangan)
    try:
        job["baris"], job["keygen_ms"] = proses.uji_batch(
            daftar_citra, daftar_kombinasi, progres=progres, dibatalkan=lambda: job["batal"],
            simpan=job["simpan"])
        job["status"] = "dibatalkan" if job["batal"] else "selesai"
    except Exception as e:                       # galat ditampilkan, server tetap berjalan
        job["status"], job["galat"] = "gagal", f"{type(e).__name__}: {e}"
    job["durasi_s"] = time.time() - job["mulai"]


@app.route("/kinerja/batch", methods=["POST"])
def batch_mulai():
    sesi()
    kode = session["kode"]
    lama = _BATCH.get(kode)
    if lama and lama["status"] == "berjalan":
        return _tampilkan_kinerja("A batch test is still running. Please wait or stop it first.")
    berkas = [(f.filename, f.read()) for f in request.files.getlist("berkas") if f and f.filename]
    daftar_kombinasi = [k for k in request.form.getlist("kombinasi") if k in KOMBINASI]
    if not berkas:
        return _tampilkan_kinerja("Please choose a ZIP file or several JPEG images first.")
    if not daftar_kombinasi:
        return _tampilkan_kinerja("Please choose at least one hybrid combination.")
    daftar_citra, dilewati = proses.baca_berkas_batch(berkas)
    if not daftar_citra:
        return _tampilkan_kinerja("No JPEG image could be read from the uploaded files.")
    job = {"status": "berjalan", "selesai": 0, "total": len(daftar_citra) * len(daftar_kombinasi),
           "keterangan": "", "batal": False, "galat": None, "baris": [], "keygen_ms": {},
           "n_citra": len(daftar_citra), "n_kombinasi": len(daftar_kombinasi),
           "kombinasi": daftar_kombinasi,          # agar pilihan checkbox tetap setelah halaman dimuat ulang
           "simpan": {"kunci_publik": {}, "berkas": []},   # citra bertanda tangan + kunci publik (F-06)
           "dilewati": dilewati, "mulai": time.time(), "durasi_s": None}
    _BATCH[kode] = job
    threading.Thread(target=_jalankan_batch, args=(job, daftar_citra, daftar_kombinasi), daemon=True).start()
    return redirect(url_for("kinerja") + "#batch")


@app.route("/kinerja/batch/status")
def batch_status():
    job = _BATCH.get(session.get("kode"))
    if not job:
        return jsonify({"status": "kosong"})
    return jsonify({k: job[k] for k in ("status", "selesai", "total", "keterangan", "galat")})


@app.route("/kinerja/batch/stop", methods=["POST"])
def batch_stop():
    job = _BATCH.get(session.get("kode"))
    if job and job["status"] == "berjalan":
        job["batal"] = True
    return redirect(url_for("kinerja") + "#batch")


@app.route("/kinerja/batch/unduh")
def batch_unduh():
    """Rincian hasil batch (1 baris = 1 citra x 1 kombinasi) dalam CSV."""
    job = _BATCH.get(session.get("kode"))
    if not job or not job["baris"]:
        abort(404)
    teks = io.StringIO()
    kolom = ["kode"] + list(job["baris"][0].keys())
    w = csv.DictWriter(teks, fieldnames=kolom)
    w.writeheader()
    for x in job["baris"]:
        w.writerow({"kode": KODE_K[x["kombinasi"]], **x})
    return send_file(io.BytesIO(teks.getvalue().encode("utf-8")), mimetype="text/csv",
                     as_attachment=True, download_name="batch_test_results.csv")


# ---------------------------------------------------------------- F-06 Batch Verification
# Sisi penerima untuk Batch Test: citra bertanda tangan dari batch diunduh sebagai ZIP (per kombinasi),
# boleh diubah, lalu diunggah kembali dan diverifikasi sekaligus. Status setiap citra ditentukan oleh
# aturan AND yang sama dengan halaman Status and Verification (Tabel 3.13).
def _nama_aman(teks):
    return re.sub(r"[^A-Za-z0-9._-]+", "_", teks).strip("_")


@app.route("/kinerja/batch/citra/<kode_k>")
def batch_unduh_citra(kode_k):
    """ZIP berisi citra JPEG bertanda tangan untuk satu kombinasi dari batch terakhir."""
    job = _BATCH.get(session.get("kode"))
    kombinasi = next((k for k, v in KODE_K.items() if v == kode_k), None)
    if not job or kombinasi is None:
        abort(404)
    berkas = [(nama, isi) for k, nama, isi in job["simpan"]["berkas"] if k == kombinasi]
    if not berkas:
        abort(404)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as arsip:   # JPEG sudah terkompresi
        for nama, isi in berkas:
            arsip.writestr(nama, isi)
    buf.seek(0)
    nama_zip = f"signed_{kode_k}_{_nama_aman(KOMBINASI[kombinasi]['label'])}.zip"
    return send_file(buf, mimetype="application/zip", as_attachment=True, download_name=nama_zip)


@app.route("/kinerja/batch/verifikasi", methods=["POST"])
def batch_verifikasi():
    s = sesi()
    berkas = [(f.filename, f.read()) for f in request.files.getlist("berkas_verif") if f and f.filename]
    if not berkas:
        return _tampilkan_kinerja(pesan_verif="Please choose a ZIP file or several signed JPEG images first.")
    daftar_citra, dilewati = proses.baca_berkas_batch(berkas)
    if not daftar_citra:
        return _tampilkan_kinerja(pesan_verif="No JPEG image could be read from the uploaded files.")
    # Kunci publik: dari halaman Sign Image (sesi) dan dari Batch Test terakhir.
    # Bila kombinasi yang sama ada di keduanya, kunci batch dipakai karena ZIP berasal dari batch.
    kunci_pub = dict(kunci_publik_sesi(s))
    job = _BATCH.get(session.get("kode"))
    if job:
        kunci_pub.update(job["simpan"]["kunci_publik"])
    baris = []
    for nama, hasil in proses.verifikasi_batch(daftar_citra, kunci_pub):
        r = ringkas_verifikasi(hasil)
        r["nama"] = nama
        r["kode_k"] = KODE_K.get(r["kombinasi"], "–")
        baris.append(r)
    s["verif_batch"] = {"baris": baris, "dilewati": dilewati,
                        "n_valid": sum(r["status"] == "VALID" for r in baris)}
    return redirect(url_for("kinerja") + "#verif-batch")


@app.route("/reset")
def reset():
    job = _BATCH.pop(session.get("kode"), None)
    if job:
        job["batal"] = True                      # hentikan batch yang masih berjalan
    _SESI.pop(session.get("kode"), None)
    session.clear()
    return redirect(url_for("beranda"))


if __name__ == "__main__":
    app.run(debug=True)