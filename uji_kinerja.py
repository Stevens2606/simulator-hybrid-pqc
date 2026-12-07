"""Pengujian kinerja pada citra sampel (rancangan pengujian kinerja di Bab III).

Untuk setiap kombinasi, setiap citra, dan setiap pengulangan:
  1. bangkitkan pasangan kunci ECDSA + pasca-kuantum
  2. tandatangani citra : hash -> ECDSA -> PQC -> paket biner -> ditanam di segmen APP15 JPEG
  3. buka JPEG bertanda tangan, lalu verifikasi : baca paket + hash ulang -> ECDSA -> PQC -> aturan AND
Waktu ECDSA dan waktu pasca-kuantum dicatat TERPISAH, sehingga pembahasan bisa
membandingkan algoritma tunggal dengan skema hybrid tanpa pengujian tambahan.

Prosedur:
  - Sebelum mengukur satu kombinasi, dilakukan 1 putaran pemanasan (warm-up) yang dibuang.
  - Urutan kombinasi dan urutan citra diacak dengan seed tetap (SEED = 42), jadi selalu sama.
  - Setiap pengukuran langsung ditulis ke berkas. Kalau terhenti, jalankan perintah yang
    sama lagi: pengukuran yang sudah ada dilewati, sisanya dilanjutkan.

Cara pakai (WSL, venv-wsl aktif, dari folder proyek; tutup aplikasi lain, charger terpasang):
    python uji_kinerja.py           # lengkap: 30 citra x 10 pengulangan   -> folder hasil/
    python uji_kinerja.py 3 2       # uji coba: 3 citra x 2 pengulangan    -> folder hasil_uji_coba/
    python uji_kinerja.py olah      # hanya mengolah ulang data mentah di folder hasil/

Berkas yang dihasilkan (di folder hasil/):
  mentah/<kode>.csv            data mentah per kombinasi, 1 baris = 1 pengukuran (ditulis bertahap)
  pengaturan.json              jumlah citra, pengulangan, seed, dan daftar kombinasi
  data_mentah.xlsx / .csv      gabungan seluruh data mentah:
                               sheet data_mentah : 1 baris = 1 pengukuran (semua metrik berjajar)
                               sheet per_operasi : 1 baris = 1 operasi pada 1 komponen algoritma
                                                   (subbab 3.8.5: klasik/pasca-kuantum x pembangkitan
                                                   kunci/penandatanganan/verifikasi)
                               sheet info_lingkungan
  data_mentah_per_operasi.csv  isi sheet per_operasi dalam CSV
  hasil_olahan.xlsx            sheet per_citra : 10 pengulangan diringkas jadi 1 nilai MEDIAN per citra
                               sheet ringkasan : per kombinasi x kategori -> n, rata-rata, SD, min, maks, median
                               sheet status    : jumlah VALID / TIDAK VALID per kombinasi
  hasil_olahan_per_citra.csv, hasil_olahan_ringkasan.csv   isi yang sama dalam CSV

Persentase pertambahan ukuran file (metrik 8, Tabel 3.25) dihitung saat pengolahan:
  pertambahan_file_persen = pertambahan_file_byte / file_asli_byte x 100

Asumsi versi: Python 3.14, liboqs 0.16.0 + liboqs-python 0.16.0.1, cryptography, Pillow,
psutil, openpyxl (untuk .xlsx; tanpa openpyxl hanya CSV yang dibuat).
"""

import csv  # CSV
import json  # JSON
import os  # fungsi sistem berkas
import platform  # informasi komputer
import random  # pengacakan
import re  # pola teks
import statistics  # statistik
import sys  # argumen perintah
import time  # waktu
from collections import defaultdict  # kamus dengan nilai awal
from datetime import datetime  # tanggal dan jam
from importlib import metadata  # versi pustaka
from pathlib import Path  # path berkas

from cryptography.hazmat.primitives import serialization  # ukuran kunci ECDSA

from core import citra, hybrid, proses  # modul inti
from core.kombinasi import KOMBINASI  # daftar kombinasi

SEED = 42  # angka acak awal tetap
ULANG_DEFAULT = 10  # jumlah pengulangan
N_CITRA_PENUH = 30  # jumlah citra penuh
FILE_SAMPEL = "sampel_30.csv"  # daftar sampel
FOLDER_SAMPEL = Path("sampel")  # folder citra

# Cara meringkas 10 pengulangan menjadi 1 nilai per citra: "median" (sesuai subbab 2.8 dan 3.8.5)
RINGKAS_PER_CITRA = "median"

# ---------------------------------------------------------------- kolom data mentah
KOLOM_ID = ["kode", "label", "algoritma", "level_nist", "kurva_ecdsa", "pqc",  # kolom identitas
            "citra", "kategori", "piksel", "mode", "ulangan",
            "status_verifikasi", "ecdsa_cocok", "pqc_cocok"]

METRIK_WAKTU = [  # metrik waktu
    # pembangkitan kunci
    "waktu_keygen_ecdsa_ms", "waktu_keygen_pqc_ms", "waktu_keygen_total_ms",
    # penandatanganan
    "waktu_hash_ms", "waktu_ttd_ecdsa_ms", "waktu_ttd_pqc_ms",
    "waktu_tanda_tangan_ms", "waktu_simpan_ms", "waktu_penandatanganan_total_ms",
    # verifikasi
    "waktu_baca_hash_ms", "waktu_verifikasi_ecdsa_ms", "waktu_verifikasi_pqc_ms",
    "waktu_cek_ttd_ms", "waktu_verifikasi_total_ms",
]
METRIK_UKURAN = [  # metrik ukuran
    "sig_ecdsa_byte", "sig_pqc_byte", "paket_byte",
    "file_asli_byte", "file_bertanda_byte", "pertambahan_file_byte",
    "kunci_ecdsa_publik_byte", "kunci_ecdsa_privat_byte",
    "kunci_pqc_publik_byte", "kunci_pqc_privat_byte",
]
METRIK = METRIK_WAKTU + METRIK_UKURAN  # semua metrik
KOLOM = KOLOM_ID + METRIK  # semua kolom

# Metrik turunan, dihitung saat pengolahan (tidak ditulis ke data mentah per kombinasi)
METRIK_TURUNAN = ["pertambahan_file_persen"]
METRIK_OLAH = METRIK + METRIK_TURUNAN
KOLOM_OLAH = KOLOM_ID + METRIK_OLAH

# Format "per operasi" untuk data mentah (subbab 3.8.5)
OPERASI = [("pembangkitan kunci", "waktu_keygen"),  # operasi dan awalan nama kolomnya
           ("penandatanganan", "waktu_ttd"),
           ("verifikasi", "waktu_verifikasi")]
KOLOM_PER_OPERASI = ["kode", "komponen", "algoritma_komponen", "citra", "kategori", "piksel",  # kolom format per operasi
                     "file_asli_byte", "ulangan", "operasi", "waktu_ms",
                     "kunci_publik_byte", "kunci_privat_byte", "tanda_tangan_byte"]


# ---------------------------------------------------------------- bantuan umum
def nama_file(kode):  # kode jadi nama berkas yang aman
    """Kode kombinasi -> nama file yang aman (mis. 'ECDSA-P256+ML-DSA-44' -> 'ECDSA-P256_ML-DSA-44')."""
    return re.sub(r"[^A-Za-z0-9_-]", "_", kode)  # ganti karakter selain huruf/angka


def bulat(x, digit=6):  # membulatkan angka
    return "" if x is None else round(x, digit)  # kosong bila tidak ada nilai


def ukuran_kunci(kunci):  # ukuran keempat kunci
    pub = kunci["ecdsa_publik"].public_bytes(serialization.Encoding.X962,  # kunci publik ECDSA jadi byte
                                             serialization.PublicFormat.UncompressedPoint)
    return {  # kembalikan dalam byte
        "kunci_ecdsa_publik_byte": len(pub),
        "kunci_ecdsa_privat_byte": (kunci["ecdsa_privat"].curve.key_size + 7) // 8,
        "kunci_pqc_publik_byte": len(kunci["pqc_publik"]),
        "kunci_pqc_privat_byte": len(kunci["pqc_privat"]),
    }


def baca_sampel():  # membaca daftar sampel
    if not Path(FILE_SAMPEL).exists():  # berkas tidak ada?
        sys.exit(f"File {FILE_SAMPEL} tidak ditemukan. Jalankan dari folder proyek.")  # hentikan
    with open(FILE_SAMPEL, encoding="utf-8") as f:  # buka
        return list(csv.DictReader(f))  # kembalikan daftar


def pilih_sampel(data, batas):  # memilih citra untuk uji coba
    """Untuk uji coba: ambil `batas` citra secara bergiliran dari tiap kategori."""
    if not batas or batas >= len(data):  # tidak dibatasi?
        return data  # pakai semua
    per_kat = defaultdict(list)  # kelompokkan per kategori
    for d in data:  # untuk tiap citra
        per_kat[d["kategori"]].append(d)  # masukkan ke kategorinya
    hasil, i = [], 0  # hasil dan giliran
    while len(hasil) < batas:  # sampai jumlah terpenuhi
        for daftar in per_kat.values():  # tiap kategori
            if i < len(daftar) and len(hasil) < batas:  # masih ada?
                hasil.append(daftar[i])  # ambil satu
        i += 1  # giliran berikutnya
    return hasil  # kembalikan


def path_citra(d):  # lokasi berkas citra
    return FOLDER_SAMPEL / d["kategori"] / Path(d["file"]).name  # sampel/kategori/nama


def urutan_kategori():  # urutan kategori untuk tabel
    """Urutan kategori mengikuti kemunculan di sampel_30.csv (untuk merapikan tabel olahan)."""
    try:  # coba
        urut = []  # wadah
        for d in baca_sampel():  # untuk tiap sampel
            if d["kategori"] not in urut:  # kategori baru?
                urut.append(d["kategori"])  # catat
        return urut  # kembalikan
    except SystemExit:  # sampel tidak ada
        return []  # daftar kosong


# ---------------------------------------------------------------- pengaturan & lanjutan
def cek_pengaturan(folder, ulang, n_citra):  # mencegah data tercampur
    """Pastikan data lama di folder ini dibuat dengan pengaturan yang sama."""
    file = folder / "pengaturan.json"  # berkas pengaturan
    sekarang = {  # pengaturan sekarang
        "ulang": ulang, "n_citra": n_citra, "seed": SEED,
        "kombinasi": {k: {"pqc": v["pqc"], "ecdsa": hybrid.nama_kurva(k)} for k, v in KOMBINASI.items()},
    }
    if file.exists():  # sudah ada pengaturan lama?
        lama = json.loads(file.read_text(encoding="utf-8"))  # baca
        for kunci in ("ulang", "n_citra", "seed"):  # bandingkan tiga nilai
            if lama.get(kunci) != sekarang[kunci]:  # berbeda?
                sys.exit(f"Folder {folder}/ berisi data dengan {kunci}={lama.get(kunci)}, "  # hentikan
                         f"sedangkan sekarang {kunci}={sekarang[kunci]}.\n"
                         f"Pindahkan atau hapus folder {folder}/ dulu, lalu jalankan lagi.")
        for kode, isi in lama.get("kombinasi", {}).items():  # periksa tiap kombinasi lama
            if kode in sekarang["kombinasi"] and sekarang["kombinasi"][kode] != isi:  # isinya berubah?
                sys.exit(f"Kombinasi {kode} di kombinasi.py berubah sejak data lama dibuat "  # hentikan
                         f"({isi} -> {sekarang['kombinasi'][kode]}).\n"
                         f"Data lama tidak bisa dicampur. Pindahkan folder {folder}/ dulu.")
        # kombinasi baru (crypto-agility) boleh ditambahkan; yang lama tetap dicatat
        sekarang["kombinasi"] = {**lama.get("kombinasi", {}), **sekarang["kombinasi"]}  # gabungkan lama dan baru
    file.write_text(json.dumps(sekarang, indent=2), encoding="utf-8")  # simpan pengaturan


def baca_mentah(path):  # membaca data mentah
    """Baca data mentah satu kombinasi. Baris yang rusak (mis. terpotong saat listrik mati) dibuang."""
    if not path.exists():  # belum ada?
        return []  # daftar kosong
    with open(path, newline="", encoding="utf-8") as f:  # buka CSV
        r = csv.DictReader(f)  # pembaca CSV
        if r.fieldnames != KOLOM:  # kolomnya beda format?
            sys.exit(f"Kolom pada {path} berbeda dengan format sekarang. "  # hentikan
                     f"Pindahkan file itu (data format lama), lalu jalankan lagi.")
        return [b for b in r  # hanya baris yang utuh
                if None not in b.values() and b["status_verifikasi"] in ("VALID", "TIDAK VALID")]


# ---------------------------------------------------------------- satu pengukuran
def satu_pengukuran(img, kode):  # satu kali pengukuran
    kunci, wk = proses.ukur_keygen_rinci(kode)  # ukur pembuatan kunci
    jpeg_ttd, info = proses.tandatangani_citra(img, kunci)  # tanda tangani
    img_bertanda = citra.buka_citra(jpeg_ttd)                # seperti penerima membuka file JPEG
    hasil = proses.verifikasi_citra(img_bertanda, {kode: hybrid.kunci_publik_dari(kunci)})  # verifikasi
    return kunci, wk, info, hasil  # kembalikan semua hasil


def susun_baris(kode, d, r, kunci, wk, info, hasil):  # menyusun satu baris data
    k = KOMBINASI[kode]  # data kombinasi
    return {  # satu baris CSV
        "kode": kode, "label": k.get("label", kode), "algoritma": k.get("algoritma", ""),
        "level_nist": k.get("level_nist", ""), "kurva_ecdsa": hybrid.nama_kurva(kode),
        "pqc": k["pqc"],
        "citra": Path(d["file"]).name, "kategori": d["kategori"],
        "piksel": d.get("piksel", ""), "mode": d.get("mode", ""), "ulangan": r,
        "status_verifikasi": hasil["status"],
        "ecdsa_cocok": hasil["ecdsa_cocok"], "pqc_cocok": hasil["pqc_cocok"],

        "waktu_keygen_ecdsa_ms": bulat(wk["keygen_ecdsa_ms"]),
        "waktu_keygen_pqc_ms": bulat(wk["keygen_pqc_ms"]),
        "waktu_keygen_total_ms": bulat(wk["keygen_total_ms"]),

        "waktu_hash_ms": bulat(info["waktu_hash_ms"]),
        "waktu_ttd_ecdsa_ms": bulat(info["waktu_ttd_ecdsa_ms"]),
        "waktu_ttd_pqc_ms": bulat(info["waktu_ttd_pqc_ms"]),
        "waktu_tanda_tangan_ms": bulat(info["waktu_tanda_tangan_ms"]),
        "waktu_simpan_ms": bulat(info["waktu_simpan_ms"]),
        "waktu_penandatanganan_total_ms": bulat(info["waktu_total_ms"]),

        "waktu_baca_hash_ms": bulat(hasil["waktu_baca_hash_ms"]),
        "waktu_verifikasi_ecdsa_ms": bulat(hasil["waktu_verifikasi_ecdsa_ms"]),
        "waktu_verifikasi_pqc_ms": bulat(hasil["waktu_verifikasi_pqc_ms"]),
        "waktu_cek_ttd_ms": bulat(hasil["waktu_cek_ttd_ms"]),
        "waktu_verifikasi_total_ms": bulat(hasil["waktu_verifikasi_ms"]),

        "sig_ecdsa_byte": info["ukuran_sig_ecdsa"], "sig_pqc_byte": info["ukuran_sig_pqc"],
        "paket_byte": info["ukuran_paket"],
        "file_asli_byte": info["ukuran_file_asli"], "file_bertanda_byte": info["ukuran_file_bertanda"],
        "pertambahan_file_byte": info["pertambahan_file"],
        **ukuran_kunci(kunci),
    }


def cek_kondisi_laptop():  # peringatan sebelum menguji
    try:  # coba
        import psutil  # baca info laptop
        baterai = psutil.sensors_battery()  # status baterai
        if baterai is not None and not baterai.power_plugged:  # charger tidak terpasang?
            print("PERINGATAN: charger tidak terpasang. Pasang charger agar kinerja CPU stabil.\n")  # beri peringatan
    except Exception:  # tidak tersedia
        pass   # di WSL informasi baterai sering tidak tersedia
    print("Pastikan aplikasi lain sudah ditutup (end task) sebelum pengujian lengkap.\n")  # pesan pengingat


# ---------------------------------------------------------------- pengujian
def jalankan(batas, ulang, folder):  # alur utama pengukuran
    folder_mentah = folder / "mentah"  # folder data mentah
    folder_mentah.mkdir(parents=True, exist_ok=True)  # buat bila belum ada

    sampel = pilih_sampel(baca_sampel(), batas)  # ambil sampel
    for d in sampel:  # untuk tiap citra
        if not path_citra(d).exists():  # berkas tidak ada?
            sys.exit(f"Citra tidak ditemukan: {path_citra(d)}")  # hentikan
    cek_pengaturan(folder, ulang, len(sampel))  # cek pengaturan
    cek_kondisi_laptop()  # cek kondisi laptop

    urutan = list(KOMBINASI)  # daftar kombinasi
    # Urutan kombinasi diacak dengan seed tetap (SEED = 42): acak, tetapi selalu sama bila diulang.
    random.Random(SEED).shuffle(urutan)  # acak urutan dengan seed tetap

    target = len(sampel) * ulang  # pengukuran per kombinasi
    total = len(urutan) * target  # total pengukuran
    print(f"{len(sampel)} citra x {ulang} pengulangan x {len(urutan)} kombinasi = {total} pengukuran")  # tampilkan rencana
    print(f"Hasil disimpan di folder {folder}/\n")  # lokasi hasil

    sudah_ada = {kode: baca_mentah(folder_mentah / f"{nama_file(kode)}.csv") for kode in urutan}  # baca data yang sudah ada
    sisa_total = sum(max(target - len(b), 0) for b in sudah_ada.values())  # hitung sisanya
    if sisa_total < total:  # ada yang sudah dikerjakan?
        print(f"Melanjutkan: {total - sisa_total} pengukuran sudah ada, {sisa_total} tersisa.\n")  # beri tahu

    mulai, dikerjakan, tidak_valid = time.time(), 0, 0  # penghitung
    for no, kode in enumerate(urutan, 1):  # untuk tiap kombinasi
        path = folder_mentah / f"{nama_file(kode)}.csv"  # berkas CSV-nya
        lama = sudah_ada[kode]  # data lama
        # Pasangan (nama citra, nomor ulangan) yang sudah ada di CSV dilewati, jadi pengujian
        # yang terhenti bisa dilanjutkan dengan perintah yang sama.
        selesai = {(b["citra"], int(b["ulangan"])) for b in lama}  # pasangan (citra, ulangan) yang sudah ada
        if len(selesai) >= target:  # sudah lengkap?
            print(f"[{no}/{len(urutan)}] {kode}: sudah lengkap, dilewati")  # beri tahu
            continue  # lewati
        print(f"[{no}/{len(urutan)}] {kode}: {target - len(selesai)} pengukuran", flush=True)  # tampilkan sisa

        # tulis ulang file dengan baris yang utuh saja, lalu lanjutkan menambah baris
        with open(path, "w", newline="", encoding="utf-8") as f:  # buka untuk ditulis ulang
            w = csv.DictWriter(f, fieldnames=KOLOM)  # penulis CSV
            w.writeheader()  # judul kolom
            w.writerows(lama)  # tulis baris lama yang utuh

        urutan_citra = list(sampel)  # salin daftar citra
        random.Random(f"{SEED}:{kode}").shuffle(urutan_citra)  # acak urutan citra

        # pemanasan 1 kali, hasilnya dibuang
        # Pemanasan (warm-up): satu putaran dibuang agar biaya awal (inisialisasi pustaka, cache) tidak mengotori
        # pengukuran pertama.
        satu_pengukuran(citra.buka_citra(str(path_citra(urutan_citra[0]))), kode)

        with open(path, "a", newline="", encoding="utf-8") as f:  # buka untuk menambah baris
            w = csv.DictWriter(f, fieldnames=KOLOM)  # penulis CSV
            for d in urutan_citra:  # untuk tiap citra
                nama = Path(d["file"]).name  # nama berkas
                belum = [r for r in range(1, ulang + 1) if (nama, r) not in selesai]  # ulangan yang belum ada
                if not belum:  # tidak ada?
                    continue  # lewati
                img = citra.buka_citra(str(path_citra(d)))  # buka citra
                for r in belum:  # untuk tiap ulangan
                    # Setiap pengulangan membangkitkan kunci BARU, lalu menandatangani dan memverifikasi. Jadi waktu keygen,
                    # tanda tangan, dan verifikasi diukur pada setiap pengulangan, dengan ECDSA dan PQC dicatat terpisah.
                    kunci, wk, info, hasil = satu_pengukuran(img, kode)  # ukur
                    baris = susun_baris(kode, d, r, kunci, wk, info, hasil)  # susun baris
                    w.writerow(baris)  # tulis
                    f.flush()  # kirim ke sistem
                    os.fsync(f.fileno())          # agar tidak hilang kalau laptop mati

                    dikerjakan += 1  # tambah penghitung
                    tidak_valid += baris["status_verifikasi"] != "VALID"  # hitung yang tidak valid
                    if dikerjakan % 50 == 0 or dikerjakan == sisa_total:  # setiap 50 pengukuran
                        lalu = time.time() - mulai  # waktu berjalan
                        perkiraan = lalu / dikerjakan * (sisa_total - dikerjakan)  # perkiraan sisa
                        print(f"    {dikerjakan}/{sisa_total} | berjalan {lalu / 60:.1f} menit | "  # tampilkan progres
                              f"perkiraan sisa {perkiraan / 60:.1f} menit", flush=True)

    print(f"\nPengukuran selesai dalam {(time.time() - mulai) / 60:.1f} menit.")  # tampilkan lama total
    if tidak_valid:  # ada yang tidak valid?
        print(f"PERINGATAN: {tidak_valid} verifikasi tidak VALID. Cek kolom status_verifikasi.")  # peringatan
    olah(folder)  # olah hasilnya


# ---------------------------------------------------------------- pengolahan
def ke_angka(b):  # teks CSV ke angka
    """Ubah teks dari CSV menjadi angka untuk kolom metrik."""
    hasil = dict(b)  # salin baris
    for m in METRIK:  # untuk tiap metrik
        hasil[m] = float(b[m]) if b[m] not in ("", None) else None  # ubah ke angka
    hasil["ulangan"] = int(b["ulangan"])  # nomor ulangan
    asli, tambah = hasil.get("file_asli_byte"), hasil.get("pertambahan_file_byte")  # ukuran asli dan tambahan
    hasil["pertambahan_file_persen"] = (100 * tambah / asli) if asli and tambah is not None else None  # hitung persentase
    try:  # coba
        hasil["level_nist"] = int(b["level_nist"])  # level jadi angka
    except (TypeError, ValueError):  # bukan angka
        pass  # biarkan
    return hasil  # kembalikan


def statistik(nilai):  # ringkasan statistik
    """Ringkasan sesuai subbab 3.8.5: rata-rata (Pers. 2.1), SD (Pers. 2.2, pembagi N-1),
    minimum, maksimum, dan median sebagai pendamping."""
    n = len(nilai)  # jumlah data
    if n == 0:  # kosong?
        return {"n": 0, "rata_rata": None, "sd": None, "min": None, "maks": None, "median": None}  # semua None
    sd = statistics.stdev(nilai) if n > 1 else 0.0          # SD sampel (pembagi n-1)
    return {"n": n, "rata_rata": statistics.fmean(nilai), "sd": sd,  # rata-rata dan SD
            "min": min(nilai), "maks": max(nilai), "median": statistics.median(nilai)}


def per_operasi(semua):  # susun ulang per operasi
    """Menyusun ulang data mentah: 1 pengukuran -> 6 baris (3 operasi x 2 komponen), subbab 3.8.5."""
    def bulat_byte(x):  # membulatkan ukuran
        return int(x) if x is not None else None  # jadi bilangan bulat
    hasil = []  # wadah
    for b in semua:  # untuk tiap pengukuran
        nama_pqc = b["label"].split(" + ", 1)[-1]  # nama algoritma PQC
        komponen = [("klasik", f"ECDSA {b['kurva_ecdsa']}", "ecdsa", "sig_ecdsa_byte"),  # komponen klasik
                    ("pasca-kuantum", nama_pqc, "pqc", "sig_pqc_byte")]  # komponen pasca-kuantum
        for operasi, awalan in OPERASI:  # tiga operasi
            for jenis, nama, akhiran, kolom_sig in komponen:  # dua komponen
                hasil.append({  # satu baris
                    "kode": b["kode"], "komponen": jenis, "algoritma_komponen": nama,
                    "citra": b["citra"], "kategori": b["kategori"], "piksel": b["piksel"],
                    "file_asli_byte": bulat_byte(b["file_asli_byte"]), "ulangan": b["ulangan"],
                    "operasi": operasi, "waktu_ms": b[f"{awalan}_{akhiran}_ms"],
                    "kunci_publik_byte": bulat_byte(b[f"kunci_{akhiran}_publik_byte"]),
                    "kunci_privat_byte": bulat_byte(b[f"kunci_{akhiran}_privat_byte"]),
                    "tanda_tangan_byte": bulat_byte(b[kolom_sig]),
                })
    return hasil  # kembalikan


def ringkas(nilai):  # meringkas 10 ulangan
    if not nilai:  # kosong?
        return None  # tidak ada nilai
    return statistics.median(nilai) if RINGKAS_PER_CITRA == "median" else statistics.fmean(nilai)  # median (atau rata-rata)


def info_lingkungan(folder):  # mencatat lingkungan uji
    def versi(paket):  # versi satu pustaka
        try:  # coba
            return metadata.version(paket)  # ambil versinya
        except metadata.PackageNotFoundError:  # tidak terpasang
            return "-"  # tanda strip
    baris = [("tanggal_olah", datetime.now().strftime("%Y-%m-%d %H:%M:%S")),  # data komputer
             ("python", platform.python_version()),
             ("sistem", platform.platform()),
             ("prosesor", platform.processor() or "-"),
             ("jumlah_cpu_logis", os.cpu_count())]
    try:  # coba
        import oqs  # pustaka PQC
        baris.append(("liboqs", oqs.oqs_version()))  # versi liboqs
        baris.append(("liboqs-python", oqs.oqs_python_version()))  # versi pembungkus Python
    except Exception:  # gagal
        baris.append(("liboqs", "-"))  # tanda strip
    for p in ("cryptography", "pillow", "psutil", "openpyxl"):  # pustaka lain
        baris.append((p, versi(p)))  # catat versinya
    try:  # coba
        import psutil  # info sistem
        baris.append(("ram_total_gb", round(psutil.virtual_memory().total / 1024 ** 3, 2)))  # besar RAM
    except Exception:  # gagal
        pass  # abaikan
    file = folder / "pengaturan.json"  # berkas pengaturan
    if file.exists():  # ada?
        p = json.loads(file.read_text(encoding="utf-8"))  # baca
        baris += [("seed", p.get("seed")), ("pengulangan_per_citra", p.get("ulang")),  # tambahkan seed dan jumlah
                  ("jumlah_citra", p.get("n_citra"))]
    baris.append(("ringkasan_per_citra", RINGKAS_PER_CITRA))  # cara meringkas
    return [{"butir": a, "nilai": b} for a, b in baris]  # kembalikan sebagai tabel


def tulis_csv(path, kolom, baris):  # menulis CSV
    with open(path, "w", newline="", encoding="utf-8") as f:  # buka berkas
        w = csv.DictWriter(f, fieldnames=kolom, extrasaction="ignore")  # penulis
        w.writeheader()  # judul
        w.writerows(baris)  # isi


def tulis_xlsx(path, sheets):  # menulis Excel
    """sheets: {nama_sheet: (kolom, daftar_baris_dict)}"""
    try:  # coba
        from openpyxl import Workbook  # pustaka Excel
        from openpyxl.styles import Font  # huruf tebal
    except ImportError:  # tidak terpasang
        print(f"openpyxl tidak terpasang, {path.name} tidak dibuat (CSV tetap ada). "  # beri tahu
              f"Pasang dengan: pip install openpyxl")
        return  # berhenti
    wb = Workbook()  # buku kerja baru
    wb.remove(wb.active)  # hapus lembar bawaan
    for nama, (kolom, baris) in sheets.items():  # untuk tiap lembar
        ws = wb.create_sheet(nama)  # buat lembar
        ws.append(kolom)  # judul kolom
        for sel in ws[1]:  # tiap sel judul
            sel.font = Font(bold=True)  # tebalkan
        for b in baris:  # tiap baris
            ws.append([b.get(k) for k in kolom])  # isi
        ws.freeze_panes = "A2"  # bekukan baris judul
    wb.save(path)  # simpan


def olah(folder):  # mengolah data mentah
    folder_mentah = folder / "mentah"  # folder data
    urut_kode = {k: i for i, k in enumerate(KOMBINASI)}  # urutan kombinasi
    urut_kat = {k: i for i, k in enumerate(urutan_kategori())}  # urutan kategori

    semua = []  # wadah semua data
    for kode in KOMBINASI:  # untuk tiap kombinasi
        semua += [ke_angka(b) for b in baca_mentah(folder_mentah / f"{nama_file(kode)}.csv")]  # baca dan ubah ke angka
    if not semua:  # kosong?
        print(f"Belum ada data mentah di {folder_mentah}/.")  # beri tahu
        return  # berhenti

    kunci_urut = lambda b: (urut_kode.get(b["kode"], 999), urut_kat.get(b["kategori"], 999),  # aturan pengurutan
                            b["citra"], b.get("ulangan", 0))
    semua.sort(key=kunci_urut)  # urutkan

    # 1) data mentah gabungan
    lingkungan = info_lingkungan(folder)  # info lingkungan
    operasi = per_operasi(semua)  # format per operasi
    tulis_csv(folder / "data_mentah.csv", KOLOM_OLAH, semua)  # tulis data gabungan
    tulis_csv(folder / "data_mentah_per_operasi.csv", KOLOM_PER_OPERASI, operasi)  # tulis per operasi
    tulis_xlsx(folder / "data_mentah.xlsx",  # tulis Excel
               {"data_mentah": (KOLOM_OLAH, semua), "per_operasi": (KOLOM_PER_OPERASI, operasi),
                "info_lingkungan": (["butir", "nilai"], lingkungan)})

    # 2) per citra: pengulangan diringkas menjadi satu nilai per citra
    grup = defaultdict(list)  # kelompokkan
    for b in semua:  # tiap pengukuran
        grup[(b["kode"], b["citra"])].append(b)  # per kombinasi dan citra
    kolom_id_citra = ["kode", "label", "algoritma", "level_nist", "kurva_ecdsa", "pqc",
                      "citra", "kategori", "piksel", "mode"]
    per_citra = []  # wadah per citra
    for daftar in grup.values():  # tiap kelompok
        baris = {k: daftar[0][k] for k in kolom_id_citra}  # identitas citra
        baris["n_ulangan"] = len(daftar)  # jumlah ulangan
        baris["n_tidak_valid"] = sum(b["status_verifikasi"] != "VALID" for b in daftar)  # jumlah tidak valid
        for m in METRIK_OLAH:  # tiap metrik
            baris[m] = ringkas([b[m] for b in daftar if b[m] is not None])  # ambil median
        per_citra.append(baris)  # tambahkan
    per_citra.sort(key=kunci_urut)  # urutkan
    kolom_per_citra = kolom_id_citra + ["n_ulangan", "n_tidak_valid"] + METRIK_OLAH

    # 3) ringkasan per kombinasi x kategori (dan "semua" kategori), N = jumlah citra
    kelompok = defaultdict(list)  # kelompokkan lagi
    for b in per_citra:  # tiap citra
        kelompok[(b["kode"], b["kategori"])].append(b)  # per kombinasi dan kategori
        kelompok[(b["kode"], "semua")].append(b)  # dan gabungan semua kategori
    ringkasan = []  # wadah ringkasan
    for (kode, kategori), daftar in kelompok.items():  # tiap kelompok
        k0 = daftar[0]  # contoh baris
        for m in METRIK_OLAH:  # tiap metrik
            s = statistik([b[m] for b in daftar if b[m] is not None])  # hitung statistik
            ringkasan.append({"kode": kode, "label": k0["label"], "algoritma": k0["algoritma"],  # catat
                              "level_nist": k0["level_nist"], "kurva_ecdsa": k0["kurva_ecdsa"],
                              "kategori": kategori, "metrik": m, **s})
    urut_kat_semua = {**urut_kat, "semua": 998}  # "semua" ditaruh terakhir
    urut_metrik = {m: i for i, m in enumerate(METRIK_OLAH)}  # urutan metrik
    ringkasan.sort(key=lambda b: (urut_kode.get(b["kode"], 999), urut_kat_semua.get(b["kategori"], 999),  # urutkan
                                  urut_metrik[b["metrik"]]))
    kolom_ringkasan = ["kode", "label", "algoritma", "level_nist", "kurva_ecdsa", "kategori", "metrik",
                       "n", "rata_rata", "sd", "min", "maks", "median"]

    # 4) status verifikasi per kombinasi
    status = []  # wadah status
    for kode in KOMBINASI:  # tiap kombinasi
        baris_k = [b for b in semua if b["kode"] == kode]  # ambil barisnya
        if baris_k:  # ada data?
            valid = sum(b["status_verifikasi"] == "VALID" for b in baris_k)  # hitung yang valid
            status.append({"kode": kode, "label": baris_k[0]["label"], "jumlah_pengukuran": len(baris_k),  # catat
                           "valid": valid, "tidak_valid": len(baris_k) - valid})
    kolom_status = ["kode", "label", "jumlah_pengukuran", "valid", "tidak_valid"]

    tulis_csv(folder / "hasil_olahan_per_citra.csv", kolom_per_citra, per_citra)  # tulis hasil per citra
    tulis_csv(folder / "hasil_olahan_ringkasan.csv", kolom_ringkasan, ringkasan)  # tulis ringkasan
    tulis_xlsx(folder / "hasil_olahan.xlsx", {  # tulis Excel
        "ringkasan": (kolom_ringkasan, ringkasan),
        "per_citra": (kolom_per_citra, per_citra),
        "status": (kolom_status, status),
        "info_lingkungan": (["butir", "nilai"], lingkungan),
    })

    belum = [k for k in KOMBINASI if not any(b["kode"] == k for b in status)]  # kombinasi tanpa data
    print(f"\nData diolah: {len(semua)} pengukuran dari {len(status)} kombinasi.")  # tampilkan jumlah
    if belum:  # ada yang kosong?
        print(f"Kombinasi yang belum ada datanya: {', '.join(belum)}")  # sebutkan
    print(f"Berkas: {folder}/data_mentah.xlsx dan {folder}/hasil_olahan.xlsx (beserta versi CSV)")  # lokasi berkas


# ---------------------------------------------------------------- titik masuk
if __name__ == "__main__":  # dijalankan langsung?
    argumen = [a for a in sys.argv[1:] if a != "lanjut"]   # "lanjut" tidak perlu lagi, otomatis

    if argumen and argumen[0] == "olah":  # perintah olah?
        olah(Path("hasil"))  # olah saja
        sys.exit(0)  # selesai

    try:  # coba
        batas = int(argumen[0]) if argumen else None  # jumlah citra
        ulang = int(argumen[1]) if len(argumen) > 1 else ULANG_DEFAULT  # jumlah ulangan
    except ValueError:  # argumen bukan angka
        sys.exit("Pemakaian: python uji_kinerja.py [jumlah_citra] [pengulangan]  |  python uji_kinerja.py olah")  # tampilkan cara pakai

    penuh = batas in (None, N_CITRA_PENUH) and ulang == ULANG_DEFAULT  # uji lengkap atau uji coba?
    try:  # coba
        jalankan(batas, ulang, Path("hasil") if penuh else Path("hasil_uji_coba"))  # jalankan, folder sesuai jenis uji
    except KeyboardInterrupt:  # dihentikan dengan Ctrl+C
        print("\nDihentikan. Data yang sudah tercatat aman; jalankan perintah yang sama untuk melanjutkan.")