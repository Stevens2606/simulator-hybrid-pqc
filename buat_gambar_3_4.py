"""Membuat Gambar 3.4: contoh citra rontgen dada NORMAL dan PNEUMONIA dari dataset.

Cara pakai (dari folder simulator-hybrid-pqc):
    python buat_gambar_3_4.py
Hasil: Gambar_3.4_Contoh_Citra_Dataset.png
"""

import random  # pengacakan
from pathlib import Path  # mengolah path

import matplotlib.pyplot as plt  # membuat gambar
from PIL import Image  # membuka citra

# Lokasi dataset. Script mencoba path WSL dulu, lalu path Windows.
KANDIDAT = [Path("/mnt/d/Perkuliahan/TA/dataset/chest_xray"),  # lokasi dataset
            Path(r"D:\Perkuliahan\TA\dataset\chest_xray")]
DATASET = next((p for p in KANDIDAT if p.exists()), None)  # pakai yang ada
if DATASET is None:  # tidak ketemu?
    raise SystemExit("Folder dataset tidak ditemukan. Ubah isi KANDIDAT sesuai lokasi dataset.")  # hentikan

random.seed(17)  # angka tetap supaya citra yang terpilih selalu sama


def ambil(kelas, jumlah=2):  # ambil citra acak satu kelas
    """Mengambil beberapa citra acak dari satu kelas (gabungan train, test, val)."""
    semua = sorted(p for p in DATASET.glob(f"*/{kelas}/*.jpeg"))  # semua citra kelas itu
    return random.sample(semua, jumlah)  # pilih acak


normal = ambil("NORMAL")  # dua citra normal
pneumonia = ambil("PNEUMONIA")  # dua citra pneumonia

fig, ax = plt.subplots(1, 4, figsize=(12, 3.6))  # empat kotak gambar
for i, path in enumerate(normal + pneumonia):  # untuk tiap citra
    img = Image.open(path)  # buka
    ax[i].imshow(img.convert("L"), cmap="gray")  # tampilkan abu-abu
    ax[i].set_title(f"{path.name}\n{img.width} × {img.height} piksel", fontsize=9,  # judul: nama dan ukuran
                    fontfamily="serif")
    ax[i].axis("off")  # tanpa sumbu
    print(f"{'NORMAL' if i < 2 else 'PNEUMONIA':10s} {path.relative_to(DATASET)}  "  # tampilkan di terminal
          f"{img.width}x{img.height}  {path.stat().st_size / 1024:.2f} KB")

fig.text(0.27, 0.03, "(a) NORMAL", ha="center", fontsize=12, fontfamily="serif")  # keterangan (a)
fig.text(0.75, 0.03, "(b) PNEUMONIA", ha="center", fontsize=12, fontfamily="serif")  # keterangan (b)
plt.tight_layout(rect=(0, 0.07, 1, 1))  # rapikan
plt.savefig("Gambar_3.4_Contoh_Citra_Dataset.png", dpi=300)  # simpan
print("Selesai: Gambar_3.4_Contoh_Citra_Dataset.png")  # beri tahu