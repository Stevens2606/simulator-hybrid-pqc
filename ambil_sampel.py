"""Mengambil citra sampel: 10 citra acak dari setiap kategori resolusi (seed 42), total 30 citra.

Untuk subbab 3.3.3. Membutuhkan dataset_kategori.csv hasil kategori_dataset.py.
Hasil:
  - ringkasan komposisi sampel di terminal
  - sampel_30.csv          (daftar 30 citra sampel, dipakai oleh script pengujian)
  - folder sampel/         (salinan 30 citra sampel, nama file asli dipertahankan)

Cara pakai (di WSL, venv-wsl aktif, dari folder simulator_hybrid):
    python ambil_sampel.py

Catatan: sampel lama (90 citra, 30 per kategori) disimpan di arsip/sampel_90.csv dan arsip/sampel_90/.
"""

import csv
import random
import shutil
from pathlib import Path

SEED = 42
PER_KATEGORI = 10
KATEGORI = ["Kecil", "Sedang", "Besar"]
TOTAL = PER_KATEGORI * len(KATEGORI)
NAMA_CSV = f"sampel_{TOTAL}.csv"
FOLDER_SAMPEL = Path("sampel")

KANDIDAT = [Path("/mnt/d/Perkuliahan/TA/belajarTA/dataset/chest_xray"),
            Path(r"D:\Perkuliahan\TA\belajarTA\dataset\chest_xray"),
            Path("/mnt/d/Perkuliahan/TA/dataset/chest_xray"),
            Path(r"D:\Perkuliahan\TA\dataset\chest_xray")]
DATASET = next((p for p in KANDIDAT if p.exists()), None)
if DATASET is None:
    raise SystemExit("Folder dataset tidak ditemukan. Ubah isi KANDIDAT sesuai lokasi dataset.")
if not Path("dataset_kategori.csv").exists():
    raise SystemExit("dataset_kategori.csv belum ada. Jalankan dulu: python kategori_dataset.py")
if FOLDER_SAMPEL.exists() and any(FOLDER_SAMPEL.rglob("*.*")):
    raise SystemExit("Folder sampel/ masih berisi file. Pindahkan dulu ke arsip agar tidak tercampur.")


def angka(n):
    return f"{n:,}".replace(",", ".")


with open("dataset_kategori.csv", encoding="utf-8") as f:
    semua = list(csv.DictReader(f))

# Satu generator acak dengan seed tetap, dipakai berurutan Kecil -> Sedang -> Besar,
# sehingga sampel yang terpilih selalu sama setiap kali script dijalankan.
rng = random.Random(SEED)
sampel = []
for k in KATEGORI:
    kelompok = sorted((d for d in semua if d["kategori"] == k), key=lambda d: d["file"])
    terpilih = sorted(rng.sample(kelompok, PER_KATEGORI), key=lambda d: int(d["piksel"]))
    sampel.extend(terpilih)

# Ringkasan komposisi
print(f"Dataset: {DATASET}")
print(f"Seed: {SEED}, {PER_KATEGORI} citra per kategori, total {len(sampel)} citra\n")
print(f"{'Kategori':8s} | {'NORMAL':>6s} {'PNEU':>5s} | {'L':>3s} {'RGB':>4s} | "
      f"{'Jumlah piksel (min - maks)':27s} | {'Rata-rata piksel':>16s} | Ukuran file (KB)")
for k in KATEGORI:
    g = [d for d in sampel if d["kategori"] == k]
    px = [int(d["piksel"]) for d in g]
    kb = [float(d["ukuran_kb"]) for d in g]
    nn = sum(d["kelas"] == "NORMAL" for d in g)
    rgb = sum(d["mode"] == "RGB" for d in g)
    print(f"{k:8s} | {nn:6d} {len(g) - nn:5d} | {len(g) - rgb:3d} {rgb:4d} | "
          f"{angka(min(px)):>11s} - {angka(max(px)):>13s} | {angka(round(sum(px) / len(px))):>16s} | "
          f"{min(kb):.2f} - {max(kb):.2f}")
nn = sum(d["kelas"] == "NORMAL" for d in sampel)
rgb = sum(d["mode"] == "RGB" for d in sampel)
px_semua = [int(d["piksel"]) for d in sampel]
print(f"{'Total':8s} | {nn:6d} {len(sampel) - nn:5d} | {len(sampel) - rgb:3d} {rgb:4d} | "
      f"{'':27s} | {angka(round(sum(px_semua) / len(px_semua))):>16s} |")

# Simpan daftar sampel
with open(NAMA_CSV, "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=["no"] + list(sampel[0].keys()))
    w.writeheader()
    for i, d in enumerate(sampel, 1):
        w.writerow({"no": i, **d})
print(f"\nTersimpan: {NAMA_CSV}")

# Salin citra sampel ke folder sampel/<kategori>/
for d in sampel:
    tujuan = FOLDER_SAMPEL / d["kategori"]
    tujuan.mkdir(parents=True, exist_ok=True)
    shutil.copy2(DATASET / d["file"], tujuan / Path(d["file"]).name)
print(f"Tersalin: {len(sampel)} citra ke folder sampel/Kecil, sampel/Sedang, sampel/Besar")