"""Membuat gambar contoh lima jenis manipulasi citra (subbab 3.8.2).

Memakai fungsi manipulasi yang SAMA dengan pengujian (core/manipulasi.py),
pada satu citra sampel kategori Besar.

Baris atas  : citra asli dan hasil kelima manipulasi.
Baris bawah : peta perbedaan |asli - hasil|, diperkuat agar perubahan kecil terlihat.
Label gambar berbahasa Inggris, sesuai keputusan tim untuk seluruh gambar laporan.
Letak piksel pada manipulasi satu piksel ditandai lingkaran biru.

Cara pakai (di WSL, venv-wsl aktif, dari folder simulator-hybrid-pqc):
    python buat_gambar_manipulasi.py
Hasil: Gambar_Manipulasi_Citra.png
"""

import csv  # membaca CSV
import io  # bytes sebagai berkas
from pathlib import Path  # mengolah path

import matplotlib.pyplot as plt  # membuat gambar
import numpy as np  # mengolah piksel
from PIL import Image  # membuka citra

from core import citra, manipulasi  # modul inti

# Ambil citra sampel pertama kategori Besar dari sampel_30.csv
with open("sampel_30.csv", encoding="utf-8") as f:  # buka daftar sampel
    baris = next(d for d in csv.DictReader(f) if d["kategori"] == "Besar")  # sampel Besar pertama
path = Path("sampel") / "Besar" / Path(baris["file"]).name  # lokasinya
# Dibuka persis seperti pada pengujian (tanpa convert), agar tabel kuantisasi JPEG asli
# ikut terbawa dan hasil manipulasinya sama dengan yang diuji. Seluruh sampel bermode L.
asli = citra.buka_citra(str(path))  # buka citra asli
paket = None  # tanpa paket: hanya tampilan piksel yang dibandingkan
print("Citra contoh:", path, asli.size)  # tampilkan

# Seluruh gambar laporan berbahasa Inggris (keputusan tim)
judul = ["Original image", "Single pixel change", "Added spot", "Brightness and contrast",  # judul tiap kolom
         "Edge cropping", "JPEG recompression"]
# letak piksel yang diubah pada manipulasi (b), dari fungsi yang sama dengan pengujian
px, py = manipulasi.titik_satu_piksel(asli.width, asli.height)  # titik piksel yang diubah
hasil = [asli]  # mulai dari citra asli
for fungsi in manipulasi.MANIPULASI_CITRA.values():  # lima manipulasi
    hasil.append(Image.open(io.BytesIO(fungsi(asli, paket))).convert("L"))  # simpan hasilnya

a0 = np.array(asli, dtype=np.int16)  # citra asli sebagai angka
plt.rcParams["font.family"] = "serif"  # huruf serif
fig, ax = plt.subplots(2, 6, figsize=(16, 6.2))  # 2 baris x 6 kolom
for i, (img, t) in enumerate(zip(hasil, judul)):  # untuk tiap kolom
    ax[0, i].imshow(img, cmap="gray", vmin=0, vmax=255)  # tampilkan citra
    ax[0, i].set_title(f"({chr(97 + i)}) {t}", fontsize=10)  # judul (a), (b), ...
    ax[0, i].axis("off")  # tanpa sumbu
    a1 = np.array(img, dtype=np.int16)  # hasil sebagai angka
    if i == 0:  # kolom pertama?
        ax[1, i].text(0.5, 0.5, "Bottom row:\ndifference map\n|original − result|\n(brighter =\nlarger change)",  # tulis penjelasan
                      ha="center", va="center", fontsize=10)
    elif a1.shape != a0.shape:  # ukuran berubah (dipotong)?
        ax[1, i].text(0.5, 0.5, f"Size changed\n{asli.width} × {asli.height}\n→ "  # tulis ukurannya
                      f"{img.width} × {img.height}", ha="center", va="center", fontsize=10)
    else:  # selain itu
        beda = np.abs(a1 - a0)  # selisih piksel
        n = int((beda > 0).sum())  # jumlah piksel berubah
        ax[1, i].imshow(beda / max(beda.max(), 1), cmap="hot", vmin=0, vmax=1)  # tampilkan peta beda
        ax[1, i].set_title(f"{n:,} pixels changed", fontsize=9)  # judul jumlah
    if i == 1:  # satu piksel terlalu kecil untuk terlihat: letaknya ditandai lingkaran di kedua baris
        for baris_ax in (ax[0, i], ax[1, i]):  # kedua baris
            baris_ax.scatter([px], [py], s=260, facecolors="none", edgecolors="#00BFFF", linewidths=1.8)  # lingkari titiknya
    ax[1, i].axis("off")  # tanpa sumbu
plt.tight_layout()  # rapikan
plt.savefig("Gambar_Manipulasi_Citra.png", dpi=300)  # simpan
print("Tersimpan: Gambar_Manipulasi_Citra.png")  # beri tahu