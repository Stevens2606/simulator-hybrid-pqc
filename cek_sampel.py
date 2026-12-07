"""Mengecek isi sampel_30.csv: jumlah per kategori, label, mode, dan rentang piksel."""

import csv  # membaca CSV
import statistics  # statistik
import sys  # argumen perintah
from collections import Counter, defaultdict  # alat menghitung
from pathlib import Path  # mengolah path

from PIL import Image  # membuka gambar

NAMA_CSV = sys.argv[1] if len(sys.argv) > 1 else "sampel_30.csv"  # berkas dari argumen, atau bawaan


def cari_file(baris):  # mencari lokasi citra
    """Mencari file citra: dari kolom 'file', atau dari folder sampel/<kategori>/."""
    asli = Path(baris["file"])  # path asli
    for p in (asli, Path("sampel") / baris["kategori"] / asli.name):  # dua kemungkinan lokasi
        if p.exists():  # ada?
            return p  # kembalikan
    return None  # tidak ditemukan


def label_dari(path_teks):  # menentukan label dari nama
    teks = path_teks.upper()  # huruf besar semua
    if "PNEUMONIA" in teks or "BACTERIA" in teks or "VIRUS" in teks:  # penanda pneumonia?
        return "PNEUMONIA"  # PNEUMONIA
    return "NORMAL"  # selain itu NORMAL


with open(NAMA_CSV, encoding="utf-8") as f:  # buka CSV
    data = list(csv.DictReader(f))  # baca semua

print(f"File: {NAMA_CSV} | {len(data)} baris | kolom: {list(data[0].keys())}\n")  # ringkasan berkas

piksel = defaultdict(list)  # piksel per kategori
label = defaultdict(Counter)  # label per kategori
mode = Counter()  # hitungan mode
hilang, ganda = [], [n for n, c in Counter(Path(d["file"]).name for d in data).items() if c > 1]  # berkas hilang dan nama ganda

for d in data:  # untuk tiap baris
    p = cari_file(d)  # cari berkas
    if p is None:  # tidak ada?
        hilang.append(d["file"])  # catat
        continue  # lewati
    with Image.open(p) as img:  # buka gambar
        lebar, tinggi = img.size  # ukurannya
        mode[img.mode] += 1  # hitung mode
    piksel[d["kategori"]].append(lebar * tinggi)  # catat piksel
    label[d["kategori"]][label_dari(d["file"])] += 1  # hitung label

print(f"{'Kategori':9} {'n':>3} {'min piksel':>12} {'maks piksel':>12} {'rata-rata':>12} {'NORMAL':>7} {'PNEUMONIA':>10}")  # judul tabel
for k in piksel:  # tiap kategori
    v = piksel[k]  # datanya
    print(f"{k:9} {len(v):>3} {min(v):>12,} {max(v):>12,} {statistics.fmean(v):>12,.0f} "  # tampilkan
          f"{label[k]['NORMAL']:>7} {label[k]['PNEUMONIA']:>10}")

print(f"\nMode citra   : {dict(mode)}")  # mode warna
print(f"File hilang  : {len(hilang)} {hilang[:5]}")  # berkas hilang
print(f"Nama ganda   : {len(ganda)} {ganda[:5]}")  # nama ganda