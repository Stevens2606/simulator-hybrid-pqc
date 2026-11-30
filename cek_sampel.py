"""Mengecek isi sampel_30.csv: jumlah per kategori, label, mode, dan rentang piksel."""

import csv
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

from PIL import Image

NAMA_CSV = sys.argv[1] if len(sys.argv) > 1 else "sampel_30.csv"


def cari_file(baris):
    """Mencari file citra: dari kolom 'file', atau dari folder sampel/<kategori>/."""
    asli = Path(baris["file"])
    for p in (asli, Path("sampel") / baris["kategori"] / asli.name):
        if p.exists():
            return p
    return None


def label_dari(path_teks):
    teks = path_teks.upper()
    if "PNEUMONIA" in teks or "BACTERIA" in teks or "VIRUS" in teks:
        return "PNEUMONIA"
    return "NORMAL"


with open(NAMA_CSV, encoding="utf-8") as f:
    data = list(csv.DictReader(f))

print(f"File: {NAMA_CSV} | {len(data)} baris | kolom: {list(data[0].keys())}\n")

piksel = defaultdict(list)
label = defaultdict(Counter)
mode = Counter()
hilang, ganda = [], [n for n, c in Counter(Path(d["file"]).name for d in data).items() if c > 1]

for d in data:
    p = cari_file(d)
    if p is None:
        hilang.append(d["file"])
        continue
    with Image.open(p) as img:
        lebar, tinggi = img.size
        mode[img.mode] += 1
    piksel[d["kategori"]].append(lebar * tinggi)
    label[d["kategori"]][label_dari(d["file"])] += 1

print(f"{'Kategori':9} {'n':>3} {'min piksel':>12} {'maks piksel':>12} {'rata-rata':>12} {'NORMAL':>7} {'PNEUMONIA':>10}")
for k in piksel:
    v = piksel[k]
    print(f"{k:9} {len(v):>3} {min(v):>12,} {max(v):>12,} {statistics.fmean(v):>12,.0f} "
          f"{label[k]['NORMAL']:>7} {label[k]['PNEUMONIA']:>10}")

print(f"\nMode citra   : {dict(mode)}")
print(f"File hilang  : {len(hilang)} {hilang[:5]}")
print(f"Nama ganda   : {len(ganda)} {ganda[:5]}")