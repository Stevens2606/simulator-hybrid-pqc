"""Membagi seluruh citra dataset ke kategori Kecil, Sedang, Besar berdasarkan jumlah piksel (tertil).

Untuk subbab 3.3.2. Hasil:
  - tabel distribusi di terminal
  - dataset_kategori.csv  (daftar seluruh citra + kategorinya, dipakai lagi saat pengambilan sampel)
  - Gambar_3.6_Distribusi_Resolusi.png

Cara pakai (di WSL, venv-wsl aktif, dari folder simulator-hybrid-pqc):
    python kategori_dataset.py
"""

import csv  # menulis CSV
from pathlib import Path  # mengolah path

import matplotlib.pyplot as plt  # membuat grafik
from PIL import Image  # membuka gambar

KANDIDAT = [Path("/mnt/d/Perkuliahan/TA/belajarTA/dataset/chest_xray"),  # kemungkinan lokasi dataset
            Path("/mnt/d/Perkuliahan/TA/dataset/chest_xray"),
            Path(r"D:\Perkuliahan\TA\dataset\chest_xray")]
DATASET = next((p for p in KANDIDAT if p.exists()), None)  # pakai yang ada
if DATASET is None:  # tidak ketemu?
    raise SystemExit("Folder dataset tidak ditemukan. Ubah isi KANDIDAT sesuai lokasi dataset.")  # hentikan

KATEGORI = ["Kecil", "Sedang", "Besar"]  # nama kategori


def angka(n):  # format angka
    """Format angka gaya Indonesia: 1234567 -> 1.234.567"""
    return f"{n:,}".replace(",", ".")  # titik sebagai pemisah ribuan


# 1. Baca ukuran setiap citra (hanya header, cepat)
data = []  # wadah data
for p in sorted(DATASET.glob("*/*/*.jpeg")):  # semua citra .jpeg
    with Image.open(p) as img:  # buka
        w, h = img.size  # lebar dan tinggi
        mode = img.mode  # mode warna
    data.append({  # catat data citra
        "file": str(p.relative_to(DATASET)).replace("\\", "/"),
        "kelas": p.parent.name,
        "lebar": w, "tinggi": h, "piksel": w * h,
        "mode": mode,
        "ukuran_kb": round(p.stat().st_size / 1024, 2),
    })

# 2. Urutkan berdasarkan jumlah piksel, lalu bagi tiga sama banyak (tertil)
data.sort(key=lambda d: (d["piksel"], d["file"]))  # urutkan menurut jumlah piksel
n = len(data)  # jumlah citra
batas = [0, n // 3, 2 * n // 3, n]  # batas tiga bagian sama banyak
for i, k in enumerate(KATEGORI):  # untuk tiap kategori
    for d in data[batas[i]:batas[i + 1]]:  # citra di rentang itu
        d["kategori"] = k  # beri label kategori

# 3. Tabel distribusi
print(f"Jumlah citra: {angka(n)}\n")  # tampilkan jumlah
print(f"{'Kategori':8s} | {'Jumlah piksel':27s} | {'Contoh resolusi (min - maks)':31s} | "  # judul tabel
      f"{'NORMAL':>6s} {'PNEU':>5s} {'RGB':>4s} {'Jml':>5s} | Ukuran file (KB)")
for k in KATEGORI:  # untuk tiap kategori
    g = [d for d in data if d["kategori"] == k]  # citra kategori itu
    pmin, pmaks = g[0], g[-1]  # terkecil dan terbesar
    nn = sum(d["kelas"] == "NORMAL" for d in g)  # jumlah NORMAL
    rgb = sum(d["mode"] == "RGB" for d in g)  # jumlah RGB
    kb = [d["ukuran_kb"] for d in g]  # ukuran berkas
    print(f"{k:8s} | {angka(pmin['piksel']):>11s} - {angka(pmaks['piksel']):>13s} | "  # tampilkan baris
          f"{pmin['lebar']} x {pmin['tinggi']} - {pmaks['lebar']} x {pmaks['tinggi']:<12} | "
          f"{nn:6d} {len(g) - nn:5d} {rgb:4d} {len(g):5d} | {min(kb):.2f} - {max(kb):.2f}")

# Cek apakah ada nilai piksel yang sama persis di perbatasan kategori
for i in (1, 2):  # periksa dua perbatasan
    a, b = data[batas[i] - 1], data[batas[i]]  # citra di kiri dan kanan batas
    if a["piksel"] == b["piksel"]:  # pikselnya sama?
        print(f"\nCatatan: batas {KATEGORI[i - 1]}/{KATEGORI[i]} jatuh di jumlah piksel yang sama "  # beri catatan
              f"({angka(a['piksel'])}).")

# 4. Simpan daftar lengkap untuk tahap pengambilan sampel
with open("dataset_kategori.csv", "w", newline="", encoding="utf-8") as f:  # buat CSV
    w = csv.DictWriter(f, fieldnames=list(data[0].keys()))  # penulis
    w.writeheader()  # judul
    w.writerows(data)  # isi
print("\nTersimpan: dataset_kategori.csv")  # beri tahu

# 5. Gambar distribusi jumlah piksel dengan batas tertil
plt.rcParams["font.family"] = "serif"  # huruf serif
mp = [d["piksel"] / 1e6 for d in data]  # piksel dalam juta
b1, b2 = data[batas[1]]["piksel"] / 1e6, data[batas[2]]["piksel"] / 1e6  # nilai dua batas
fig, ax = plt.subplots(figsize=(9, 4))  # siapkan gambar
ax.hist(mp, bins=60, color="#5B7DB1", edgecolor="white")  # histogram
ax.axvspan(min(mp), b1, color="#D4EDDA", alpha=0.6, zorder=0)  # warna area Kecil
ax.axvspan(b1, b2, color="#FFF3CD", alpha=0.6, zorder=0)  # warna area Sedang
ax.axvspan(b2, max(mp), color="#F8D7DA", alpha=0.6, zorder=0)  # warna area Besar
for x in (b1, b2):  # dua garis batas
    ax.axvline(x, color="#33415C", linestyle="--", linewidth=1.2)  # gambar garis
puncak = ax.get_ylim()[1]  # tinggi grafik
ax.text((min(mp) + b1) / 2, puncak * 0.92, "Kecil", ha="center", fontsize=11, fontweight="bold")  # label Kecil
ax.text((b1 + b2) / 2, puncak * 0.92, "Sedang", ha="center", fontsize=11, fontweight="bold")  # label Sedang
ax.text((b2 + max(mp)) / 2, puncak * 0.92, "Besar", ha="center", fontsize=11, fontweight="bold")  # label Besar
ax.set_xlabel("Jumlah piksel (juta piksel)")  # label sumbu x
ax.set_ylabel("Jumlah citra")  # label sumbu y
ax.spines[["top", "right"]].set_visible(False)  # sembunyikan garis tepi
plt.tight_layout()  # rapikan
plt.savefig("Gambar_3.6_Distribusi_Resolusi.png", dpi=300)  # simpan gambar
print("Tersimpan: Gambar_3.6_Distribusi_Resolusi.png")  # beri tahu