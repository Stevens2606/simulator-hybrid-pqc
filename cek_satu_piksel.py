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

import csv
import sys
from pathlib import Path

import numpy as np

from core import citra, manipulasi


def nilai_piksel(img, x, y):
    """Nilai intensitas piksel (x, y); untuk citra RGB diambil kanal terbesar."""
    return int(np.max(np.asarray(img)[y, x]))


def main(daftar_delta):
    try:
        with open("sampel_30.csv", encoding="utf-8") as f:
            sampel = list(csv.DictReader(f))
    except FileNotFoundError:
        sys.exit("sampel_30.csv tidak ditemukan. Jalankan dari folder proyek.")

    baris, ringkasan = [], {d: 0 for d in daftar_delta}
    for d in sampel:
        path = Path("sampel") / d["kategori"] / Path(d["file"]).name
        if not path.exists():
            sys.exit(f"File sampel tidak ditemukan: {path}")
        img = citra.buka_citra(path.read_bytes())
        x, y = manipulasi.titik_satu_piksel(img.size[0], img.size[1])
        asli = nilai_piksel(img, x, y)
        for delta in daftar_delta:
            hasil = citra.buka_citra(manipulasi.ubah_satu_piksel(img, None, delta=delta))
            baru = nilai_piksel(hasil, x, y)
            bertahan = baru != asli
            ringkasan[delta] += bertahan
            baris.append({"citra": path.name, "kategori": d["kategori"], "delta": delta,
                          "nilai_asli": asli, "nilai_setelah_simpan": baru,
                          "bertahan": "Ya" if bertahan else "Tidak"})

    with open("cek_satu_piksel.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(baris[0].keys()))
        w.writeheader()
        w.writerows(baris)

    print(f"Jumlah citra: {len(sampel)}")
    for delta in daftar_delta:
        print(f"  delta {delta:>3}: perubahan bertahan pada {ringkasan[delta]:>2} dari {len(sampel)} citra")
    print("Rincian: cek_satu_piksel.csv")


if __name__ == "__main__":
    try:
        delta = [int(a) for a in sys.argv[1:]] or [10, 20, 25, 30, 50]
    except ValueError:
        sys.exit("Delta harus bilangan bulat, contoh: python cek_satu_piksel.py 10 30")
    main(delta)
