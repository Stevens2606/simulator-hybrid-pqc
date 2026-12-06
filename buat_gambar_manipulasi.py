"""Membuat gambar contoh lima jenis manipulasi citra (subbab 3.8.2).

Memakai fungsi manipulasi yang SAMA dengan pengujian (core/manipulasi.py),
pada satu citra sampel kategori Besar.

Baris atas  : citra asli dan hasil kelima manipulasi.
Baris bawah : peta perbedaan |asli - hasil|, diperkuat agar perubahan kecil terlihat.
Label gambar berbahasa Inggris, sesuai keputusan tim untuk seluruh gambar laporan.
Letak piksel pada manipulasi satu piksel ditandai lingkaran biru.

Cara pakai (di WSL, venv-wsl aktif, dari folder simulator_hybrid):
    python buat_gambar_manipulasi.py
Hasil: Gambar_Manipulasi_Citra.png
"""

import csv
import io
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from PIL import Image

from core import citra, manipulasi

# Ambil citra sampel pertama kategori Besar dari sampel_30.csv
with open("sampel_30.csv", encoding="utf-8") as f:
    baris = next(d for d in csv.DictReader(f) if d["kategori"] == "Besar")
path = Path("sampel") / "Besar" / Path(baris["file"]).name
# Dibuka persis seperti pada pengujian (tanpa convert), agar tabel kuantisasi JPEG asli
# ikut terbawa dan hasil manipulasinya sama dengan yang diuji. Seluruh sampel bermode L.
asli = citra.buka_citra(str(path))
paket = None  # tanpa paket: hanya tampilan piksel yang dibandingkan
print("Citra contoh:", path, asli.size)

# Seluruh gambar laporan berbahasa Inggris (keputusan tim)
judul = ["Original image", "Single pixel change", "Added spot", "Brightness and contrast",
         "Edge cropping", "JPEG recompression"]
# letak piksel yang diubah pada manipulasi (b), dari fungsi yang sama dengan pengujian
px, py = manipulasi.titik_satu_piksel(asli.width, asli.height)
hasil = [asli]
for fungsi in manipulasi.MANIPULASI_CITRA.values():
    hasil.append(Image.open(io.BytesIO(fungsi(asli, paket))).convert("L"))

a0 = np.array(asli, dtype=np.int16)
plt.rcParams["font.family"] = "serif"
fig, ax = plt.subplots(2, 6, figsize=(16, 6.2))
for i, (img, t) in enumerate(zip(hasil, judul)):
    ax[0, i].imshow(img, cmap="gray", vmin=0, vmax=255)
    ax[0, i].set_title(f"({chr(97 + i)}) {t}", fontsize=10)
    ax[0, i].axis("off")
    a1 = np.array(img, dtype=np.int16)
    if i == 0:
        ax[1, i].text(0.5, 0.5, "Bottom row:\ndifference map\n|original − result|\n(brighter =\nlarger change)",
                      ha="center", va="center", fontsize=10)
    elif a1.shape != a0.shape:
        ax[1, i].text(0.5, 0.5, f"Size changed\n{asli.width} × {asli.height}\n→ "
                      f"{img.width} × {img.height}", ha="center", va="center", fontsize=10)
    else:
        beda = np.abs(a1 - a0)
        n = int((beda > 0).sum())
        ax[1, i].imshow(beda / max(beda.max(), 1), cmap="hot", vmin=0, vmax=1)
        ax[1, i].set_title(f"{n:,} pixels changed", fontsize=9)
    if i == 1:  # satu piksel terlalu kecil untuk terlihat: letaknya ditandai lingkaran di kedua baris
        for baris_ax in (ax[0, i], ax[1, i]):
            baris_ax.scatter([px], [py], s=260, facecolors="none", edgecolors="#00BFFF", linewidths=1.8)
    ax[1, i].axis("off")
plt.tight_layout()
plt.savefig("Gambar_Manipulasi_Citra.png", dpi=300)
print("Tersimpan: Gambar_Manipulasi_Citra.png")