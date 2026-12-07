"""Mengambil citra sampel: 10 citra acak dari setiap kategori resolusi (seed 42), total 30 citra.

Untuk subbab 3.3.3. Membutuhkan dataset_kategori.csv hasil kategori_dataset.py.
Hasil:
  - ringkasan komposisi sampel di terminal
  - sampel_30.csv          (daftar 30 citra sampel, dipakai oleh script pengujian)
  - folder sampel/         (salinan 30 citra sampel, nama file asli dipertahankan)

Cara pakai (di WSL, venv-wsl aktif, dari folder simulator-hybrid-pqc):
    python ambil_sampel.py

Catatan: sampel lama (90 citra, 30 per kategori) disimpan di arsip/sampel_90.csv dan arsip/sampel_90/.
"""

import csv  # membaca dan menulis CSV
import random  # pengacakan
import shutil  # menyalin berkas
from pathlib import Path  # mengolah path

SEED = 42  # seed tetap agar sampel selalu sama
PER_KATEGORI = 10  # jumlah citra per kategori
KATEGORI = ["Kecil", "Sedang", "Besar"]  # tiga kategori resolusi
TOTAL = PER_KATEGORI * len(KATEGORI)  # total sampel
NAMA_CSV = f"sampel_{TOTAL}.csv"  # nama berkas daftar sampel
FOLDER_SAMPEL = Path("sampel")  # folder salinan citra

KANDIDAT = [Path("/mnt/d/Perkuliahan/TA/belajarTA/dataset/chest_xray"),  # kemungkinan lokasi dataset
            Path(r"D:\Perkuliahan\TA\belajarTA\dataset\chest_xray"),
            Path("/mnt/d/Perkuliahan/TA/dataset/chest_xray"),
            Path(r"D:\Perkuliahan\TA\dataset\chest_xray")]
DATASET = next((p for p in KANDIDAT if p.exists()), None)  # pakai lokasi pertama yang ada
if DATASET is None:  # tidak ketemu?
    raise SystemExit("Folder dataset tidak ditemukan. Ubah isi KANDIDAT sesuai lokasi dataset.")  # hentikan
if not Path("dataset_kategori.csv").exists():  # hasil kategori belum ada?
    raise SystemExit("dataset_kategori.csv belum ada. Jalankan dulu: python kategori_dataset.py")  # hentikan
if FOLDER_SAMPEL.exists() and any(FOLDER_SAMPEL.rglob("*.*")):  # folder sampel masih berisi?
    raise SystemExit("Folder sampel/ masih berisi file. Pindahkan dulu ke arsip agar tidak tercampur.")  # hentikan agar tidak tercampur


def angka(n):  # format angka gaya Indonesia
    return f"{n:,}".replace(",", ".")  # ganti koma jadi titik


with open("dataset_kategori.csv", encoding="utf-8") as f:  # buka daftar seluruh citra
    semua = list(csv.DictReader(f))  # baca semua baris

# Satu generator acak dengan seed tetap, dipakai berurutan Kecil -> Sedang -> Besar,
# sehingga sampel yang terpilih selalu sama setiap kali script dijalankan.
rng = random.Random(SEED)  # generator acak berseed
sampel = []  # wadah sampel
for k in KATEGORI:  # untuk tiap kategori
    kelompok = sorted((d for d in semua if d["kategori"] == k), key=lambda d: d["file"])  # citra kategori itu, diurutkan
    terpilih = sorted(rng.sample(kelompok, PER_KATEGORI), key=lambda d: int(d["piksel"]))  # pilih 10 acak
    sampel.extend(terpilih)  # tambahkan ke sampel

# Ringkasan komposisi
print(f"Dataset: {DATASET}")  # tampilkan lokasi dataset
print(f"Seed: {SEED}, {PER_KATEGORI} citra per kategori, total {len(sampel)} citra\n")  # tampilkan seed dan jumlah
print(f"{'Kategori':8s} | {'NORMAL':>6s} {'PNEU':>5s} | {'L':>3s} {'RGB':>4s} | "  # judul tabel
      f"{'Jumlah piksel (min - maks)':27s} | {'Rata-rata piksel':>16s} | Ukuran file (KB)")
for k in KATEGORI:  # untuk tiap kategori
    g = [d for d in sampel if d["kategori"] == k]  # sampel kategori itu
    px = [int(d["piksel"]) for d in g]  # jumlah piksel
    kb = [float(d["ukuran_kb"]) for d in g]  # ukuran berkas
    nn = sum(d["kelas"] == "NORMAL" for d in g)  # jumlah NORMAL
    rgb = sum(d["mode"] == "RGB" for d in g)  # jumlah RGB
    print(f"{k:8s} | {nn:6d} {len(g) - nn:5d} | {len(g) - rgb:3d} {rgb:4d} | "  # tampilkan satu baris
          f"{angka(min(px)):>11s} - {angka(max(px)):>13s} | {angka(round(sum(px) / len(px))):>16s} | "
          f"{min(kb):.2f} - {max(kb):.2f}")
nn = sum(d["kelas"] == "NORMAL" for d in sampel)  # total NORMAL
rgb = sum(d["mode"] == "RGB" for d in sampel)  # total RGB
px_semua = [int(d["piksel"]) for d in sampel]  # semua jumlah piksel
print(f"{'Total':8s} | {nn:6d} {len(sampel) - nn:5d} | {len(sampel) - rgb:3d} {rgb:4d} | "  # baris total
      f"{'':27s} | {angka(round(sum(px_semua) / len(px_semua))):>16s} |")

# Simpan daftar sampel
with open(NAMA_CSV, "w", newline="", encoding="utf-8") as f:  # buat sampel_30.csv
    w = csv.DictWriter(f, fieldnames=["no"] + list(sampel[0].keys()))  # penulis CSV
    w.writeheader()  # judul kolom
    for i, d in enumerate(sampel, 1):  # nomori mulai 1
        w.writerow({"no": i, **d})  # tulis baris
print(f"\nTersimpan: {NAMA_CSV}")  # beri tahu

# Salin citra sampel ke folder sampel/<kategori>/
for d in sampel:  # untuk tiap sampel
    tujuan = FOLDER_SAMPEL / d["kategori"]  # folder tujuan
    tujuan.mkdir(parents=True, exist_ok=True)  # buat bila belum ada
    shutil.copy2(DATASET / d["file"], tujuan / Path(d["file"]).name)  # salin citra
print(f"Tersalin: {len(sampel)} citra ke folder sampel/Kecil, sampel/Sedang, sampel/Besar")  # beri tahu