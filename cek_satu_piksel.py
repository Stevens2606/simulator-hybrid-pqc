"""Mengecek apakah perubahan satu piksel bertahan setelah citra disimpan ulang sebagai JPEG.

Untuk setiap citra di sampel_30.csv dan setiap besar perubahan (delta), piksel di tengah citra
diubah dengan fungsi yang sama dengan pengujian fungsional (manipulasi.ubah_satu_piksel), berkas
disimpan sebagai JPEG, lalu nilai piksel itu dibaca kembali dari berkas hasil. Perubahan dianggap
BERTAHAN bila nilai piksel di berkas hasil berbeda dari nilai aslinya.

Cara pakai (di WSL, venv aktif, dari folder proyek):
    python cek_satu_piksel.py                # delta 10 20 25 30 50
    python cek_satu_piksel.py 10 30          # delta tertentu saja

Hasil: ringkasan di terminal dan cek_satu_piksel.csv (rincian per citra).
"""

import csv  # menulis CSV
import sys  # argumen perintah
from pathlib import Path  # mengolah path

import numpy as np  # mengolah piksel

from core import citra, manipulasi  # modul inti yang sama dengan pengujian


def nilai_piksel(img, x, y):  # membaca nilai satu piksel
    """Nilai intensitas piksel (x, y); untuk citra RGB diambil kanal terbesar."""
    return int(np.max(np.asarray(img)[y, x]))  # ambil kanal terbesar


def main(daftar_delta):  # alur utama
    try:  # coba
        with open("sampel_30.csv", encoding="utf-8") as f:  # buka daftar sampel
            sampel = list(csv.DictReader(f))  # baca
    except FileNotFoundError:  # tidak ada
        sys.exit("sampel_30.csv tidak ditemukan. Jalankan dari folder proyek.")  # hentikan

    baris, ringkasan = [], {d: 0 for d in daftar_delta}  # rincian dan hitungan per delta
    for d in sampel:  # untuk tiap citra
        path = Path("sampel") / d["kategori"] / Path(d["file"]).name  # lokasi berkas
        if not path.exists():  # tidak ada?
            sys.exit(f"File sampel tidak ditemukan: {path}")  # hentikan
        img = citra.buka_citra(path.read_bytes())  # buka citra
        x, y = manipulasi.titik_satu_piksel(img.size[0], img.size[1])  # titik tengah
        asli = nilai_piksel(img, x, y)  # nilai sebelum
        for delta in daftar_delta:  # untuk tiap delta
            hasil = citra.buka_citra(manipulasi.ubah_satu_piksel(img, None, delta=delta))  # ubah piksel lalu simpan JPEG
            baru = nilai_piksel(hasil, x, y)  # nilai setelah disimpan
            bertahan = baru != asli  # berubah?
            ringkasan[delta] += bertahan  # hitung yang bertahan
            baris.append({"citra": path.name, "kategori": d["kategori"], "delta": delta,  # catat
                          "nilai_asli": asli, "nilai_setelah_simpan": baru,
                          "bertahan": "Ya" if bertahan else "Tidak"})

    with open("cek_satu_piksel.csv", "w", newline="", encoding="utf-8") as f:  # buat CSV hasil
        w = csv.DictWriter(f, fieldnames=list(baris[0].keys()))  # penulis
        w.writeheader()  # judul
        w.writerows(baris)  # isi

    print(f"Jumlah citra: {len(sampel)}")  # jumlah citra
    for delta in daftar_delta:  # tiap delta
        print(f"  delta {delta:>3}: perubahan bertahan pada {ringkasan[delta]:>2} dari {len(sampel)} citra")  # tampilkan hasil
    print("Rincian: cek_satu_piksel.csv")  # lokasi rincian


if __name__ == "__main__":  # dijalankan langsung?
    try:  # coba
        delta = [int(a) for a in sys.argv[1:]] or [10, 20, 25, 30, 50]  # delta dari argumen, atau bawaan
    except ValueError:  # bukan angka
        sys.exit("Delta harus bilangan bulat, contoh: python cek_satu_piksel.py 10 30")  # hentikan
    main(delta)  # jalankan
