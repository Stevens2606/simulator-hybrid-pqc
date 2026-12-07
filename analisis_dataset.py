"""Analisis struktur dataset Chest X-Ray Images (Pneumonia) untuk subbab 3.3.1.

Menghitung jumlah citra per folder (train/test/val) dan per kelas (NORMAL/PNEUMONIA),
format file, mode warna, serta file lain yang bukan citra.

Cara pakai (di WSL, venv-wsl aktif, dari folder simulator-hybrid-pqc):
    python analisis_dataset.py
"""

from collections import Counter  # alat menghitung
from pathlib import Path  # mengolah path

from PIL import Image  # membuka gambar

KANDIDAT = [Path("/mnt/d/Perkuliahan/TA/belajarTA/dataset/chest_xray"),  # kemungkinan lokasi dataset
            Path("/mnt/d/Perkuliahan/TA/dataset/chest_xray"),
            Path(r"D:\Perkuliahan\TA\dataset\chest_xray")]
DATASET = next((p for p in KANDIDAT if p.exists()), None)  # pakai yang ada
if DATASET is None:  # tidak ketemu?
    raise SystemExit("Folder dataset tidak ditemukan. Ubah isi KANDIDAT sesuai lokasi dataset.")  # hentikan

FOLDER = ["train", "test", "val"]  # tiga folder dataset
KELAS = ["NORMAL", "PNEUMONIA"]  # dua kelas
EKSTENSI_CITRA = {".jpeg", ".jpg", ".png"}  # jenis berkas citra

jumlah = {}                  # (folder, kelas) -> jumlah citra
mode_per_kelas = {k: Counter() for k in KELAS}  # hitungan mode warna
format_file = Counter()  # hitungan format
bukan_citra = []  # berkas bukan citra

for f in FOLDER:  # untuk tiap folder
    for k in KELAS:  # untuk tiap kelas
        n = 0  # penghitung
        for p in sorted((DATASET / f / k).iterdir()):  # periksa tiap berkas
            if p.suffix.lower() not in EKSTENSI_CITRA:  # bukan citra?
                bukan_citra.append(str(p.relative_to(DATASET)))  # catat
                continue  # lewati
            with Image.open(p) as img:  # buka gambar
                mode_per_kelas[k][img.mode] += 1  # hitung mode warna
                format_file[img.format] += 1  # hitung format
            n += 1  # tambah jumlah
        jumlah[(f, k)] = n  # simpan jumlah

# File lain di luar subfolder kelas (misalnya .DS_Store)
for p in DATASET.rglob("*"):  # telusuri seluruh dataset
    if p.is_file() and p.suffix.lower() not in EKSTENSI_CITRA:  # berkas bukan citra?
        r = str(p.relative_to(DATASET))  # path relatif
        if r not in bukan_citra:  # belum tercatat?
            bukan_citra.append(r)  # catat

print("=== Jumlah citra per folder dan kelas ===")  # judul
print(f"{'Folder':8s} {'NORMAL':>8s} {'PNEUMONIA':>10s} {'Jumlah':>8s}")  # judul kolom
for f in FOLDER:  # untuk tiap folder
    a, b = jumlah[(f, "NORMAL")], jumlah[(f, "PNEUMONIA")]  # jumlah dua kelas
    print(f"{f:8s} {a:8d} {b:10d} {a + b:8d}")  # tampilkan
tn = sum(jumlah[(f, "NORMAL")] for f in FOLDER)  # total NORMAL
tp = sum(jumlah[(f, "PNEUMONIA")] for f in FOLDER)  # total PNEUMONIA
print(f"{'Total':8s} {tn:8d} {tp:10d} {tn + tp:8d}")  # baris total

print("\n=== Format file (dibaca dari isi file, bukan nama) ===")  # judul format
for k, v in format_file.items():  # tiap format
    print(f"{k}: {v}")  # tampilkan

print("\n=== Mode warna per kelas ===")  # judul mode
print("(L = grayscale 8-bit, RGB = 3 kanal warna)")  # keterangan
for k in KELAS:  # tiap kelas
    print(f"{k:10s} " + ", ".join(f"{m}: {n}" for m, n in sorted(mode_per_kelas[k].items())))  # tampilkan

print("\n=== File yang bukan citra ===")  # judul
print(f"Jumlah: {len(bukan_citra)}")  # jumlahnya
for r in bukan_citra:  # tiap berkas
    print("  " + r)  # tampilkan