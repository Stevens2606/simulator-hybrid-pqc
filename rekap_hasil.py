"""Rekap hasil pengujian untuk Bab IV: tabel ringkasan dan grafik.

Membaca:
  - hasil_uji_fungsional.csv            (dari uji_fungsional.py, di folder proyek)
  - <folder>/hasil_olahan_per_citra.csv (dari uji_kinerja.py; 1 baris = 1 kombinasi x 1 citra,
                                         berisi MEDIAN dari 10 pengulangan)

Cara meringkas mengikuti rancangan pengujian kinerja (subbab 3.8.5):
  10 pengulangan -> 1 median per citra (sudah dikerjakan uji_kinerja.py)
  median per citra -> rata-rata dan SD (pembagi N-1) per kombinasi x kategori, N = jumlah citra

Istilah waktu yang dipakai (sama dengan laporan):
  - waktu penandatanganan = waktu_tanda_tangan_ms : ECDSA + pasca-kuantum saja (Tabel 2.7)
  - waktu verifikasi      = waktu_cek_ttd_ms      : pemeriksaan ECDSA + pasca-kuantum saja
  - waktu proses penandatanganan keseluruhan = waktu_penandatanganan_total_ms
        (hash berkas + tanda tangan + menyisipkan paket ke segmen APP15)
  - waktu proses verifikasi keseluruhan      = waktu_verifikasi_total_ms
        (baca paket + hash ulang + pemeriksaan kedua tanda tangan)

Menghasilkan folder <folder>/rekap/ berisi:
  Tabel (CSV pemisah ';' + XLSX; angka memakai koma desimal agar mudah ditempel ke Word):
    tabel_fungsional_skenario     sesuai harapan per kombinasi dan skenario
    tabel_fungsional_jenis        sesuai harapan per jenis manipulasi (semua kombinasi)
    tabel_waktu                   rata-rata ± SD waktu per kombinasi dan kategori
    tabel_waktu_komponen          waktu ECDSA dan pasca-kuantum terpisah (semua citra)
    tabel_ukuran                  ukuran kunci, tanda tangan, paket, pertambahan file
  Grafik (PNG 300 dpi):
    grafik_1_waktu_penandatanganan.png
    grafik_2_waktu_verifikasi.png
    grafik_3_komponen_penandatanganan.png   (porsi hash / ECDSA / PQC / sisip paket)
    grafik_4_waktu_keygen.png
    grafik_5_ukuran.png
    grafik_6_ecdsa_vs_pqc.png               (komponen klasik vs pasca-kuantum)
    grafik_7_pengaruh_ukuran_berkas.png     (waktu hash terhadap ukuran berkas)

Cara pakai (WSL, venv-wsl aktif, dari folder proyek):
    python rekap_hasil.py                  # data lengkap di folder hasil/
    python rekap_hasil.py hasil_uji_coba   # data uji coba

Asumsi versi: Python 3.11+ (diuji 3.11 dan dirancang untuk 3.14), matplotlib 3.x,
numpy, openpyxl 3.1 (opsional; tanpa openpyxl hanya CSV yang dibuat).
Urutan dan nama kombinasi diambil dari core/kombinasi.py, jadi kombinasi baru
otomatis ikut terekap tanpa mengubah script ini (KNF-07).
"""

import csv
import statistics as st
import sys
from collections import defaultdict
from pathlib import Path

try:
    import matplotlib
    matplotlib.use("Agg")                      # tanpa layar (WSL)
    import matplotlib.pyplot as plt
    import numpy as np
    from matplotlib.ticker import FuncFormatter, NullFormatter
except ImportError as e:
    sys.exit(f"Pustaka grafik belum terpasang ({e.name}). Pasang dengan: pip install matplotlib numpy")

from core.kombinasi import KOMBINASI

FILE_FUNGSIONAL = Path("hasil_uji_fungsional.csv")
NAMA_PER_CITRA = "hasil_olahan_per_citra.csv"
KATEGORI = ["Kecil", "Sedang", "Besar"]

# Warna: palet kategorikal yang sudah dicek aman untuk buta warna (urutan tetap).
BIRU, ORANYE, TOSKA, KUNING = "#257de0", "#f47230", "#00b894", "#f2a600"
WARNA_KAT = {"Kecil": BIRU, "Sedang": ORANYE, "Besar": TOSKA}
TINTA, TINTA_2, GARIS = "#191919", "#666666", "#e3e6ea"

plt.rcParams.update({
    "font.family": "serif", "font.size": 9, "axes.edgecolor": GARIS, "axes.labelcolor": TINTA,
    "xtick.color": TINTA_2, "ytick.color": TINTA_2, "axes.spines.top": False,
    "axes.spines.right": False, "axes.grid": True, "grid.color": GARIS, "grid.linewidth": 0.6,
    "axes.axisbelow": True, "legend.frameon": False, "savefig.dpi": 300, "savefig.bbox": "tight",
})

METRIK_WAKTU = [
    ("waktu_keygen_total_ms", "Waktu pembangkitan kunci"),
    ("waktu_tanda_tangan_ms", "Waktu penandatanganan (ECDSA + PQC)"),
    ("waktu_cek_ttd_ms", "Waktu verifikasi (ECDSA + PQC)"),
    ("waktu_penandatanganan_total_ms", "Waktu proses penandatanganan keseluruhan"),
    ("waktu_verifikasi_total_ms", "Waktu proses verifikasi keseluruhan"),
]
METRIK_KOMPONEN = [
    ("waktu_keygen_ecdsa_ms", "waktu_keygen_pqc_ms", "Pembangkitan kunci"),
    ("waktu_ttd_ecdsa_ms", "waktu_ttd_pqc_ms", "Penandatanganan"),
    ("waktu_verifikasi_ecdsa_ms", "waktu_verifikasi_pqc_ms", "Verifikasi"),
]
METRIK_UKURAN = [
    ("kunci_ecdsa_publik_byte", "Kunci publik ECDSA"),
    ("kunci_ecdsa_privat_byte", "Kunci privat ECDSA"),
    ("kunci_pqc_publik_byte", "Kunci publik PQC"),
    ("kunci_pqc_privat_byte", "Kunci privat PQC"),
    ("sig_ecdsa_byte", "Tanda tangan ECDSA"),
    ("sig_pqc_byte", "Tanda tangan PQC"),
    ("paket_byte", "Paket tanda tangan (biner)"),
    ("pertambahan_file_byte", "Pertambahan ukuran file"),
]


# ---------------------------------------------------------------- bantuan
def angka(x, des=3):
    """Format angka gaya Indonesia: 1234.5 -> 1.234,500"""
    s = f"{x:,.{des}f}"
    return s.replace(",", "_").replace(".", ",").replace("_", ".")


def angka_en(x, des=3):
    """Format angka gaya Inggris untuk grafik: 1234.5 -> 1,234.500"""
    return f"{x:,.{des}f}"


# Seluruh gambar laporan berbahasa Inggris (keputusan tim), sehingga label dan format angka
# pada GRAFIK memakai bahasa dan format Inggris. Tabel CSV/XLSX tetap format Indonesia.
KAT_EN = {"Kecil": "Small", "Sedang": "Medium", "Besar": "Large"}


def format_sumbu(ax, sumbu="y"):
    """Angka sumbu grafik memakai format Inggris (titik desimal, koma ribuan)."""
    def f(v, _):
        if v <= 0:
            return "0"
        return angka_en(v, 0) if v >= 1 and float(v).is_integer() else angka_en(v, 3 if v < 0.1 else 1)
    poros = ax.yaxis if sumbu == "y" else ax.xaxis
    poros.set_major_formatter(FuncFormatter(f))
    poros.set_minor_formatter(NullFormatter())   # tanpa label "3x10^1" pada skala log


# Kode K1-K17 mengikuti urutan entri di kombinasi.py, yang sama dengan urutan Tabel 3.11.
# Jika urutan kombinasi.py diubah, periksa kembali kesesuaiannya dengan Tabel 3.11.
KODE_K = {kode: f"K{i}" for i, kode in enumerate(KOMBINASI, 1)}


def label_pendek(kode):
    """'ECDSA-P256+SLH-DSA-SHA2-128f' -> 'K6 SLH-DSA-SHA2-128f' (ECDSA sama di semua kombinasi)."""
    return f"{KODE_K[kode]} " + KOMBINASI[kode]["label"].split(" + ", 1)[-1]


def baca(path):
    if not Path(path).exists():
        return None
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def tulis(keluar, nama, kolom, baris):
    """Simpan tabel sebagai CSV (';') dan XLSX dengan nama yang sama."""
    with open(keluar / f"{nama}.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(kolom)
        w.writerows(baris)
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font
    except ImportError:
        print(f"  (openpyxl belum terpasang, {nama} hanya disimpan sebagai CSV)")
        return
    wb = Workbook()
    ws = wb.active
    ws.title = nama[:31]
    ws.append(kolom)
    for b in baris:
        ws.append([str(x) for x in b])
    for sel in ws[1]:
        sel.font = Font(bold=True)
    for kol in ws.columns:
        lebar = max(len(str(s.value or "")) for s in kol)
        ws.column_dimensions[kol[0].column_letter].width = min(lebar + 2, 60)
        for s in kol:
            s.alignment = Alignment(vertical="top")
    ws.freeze_panes = "A2"
    wb.save(keluar / f"{nama}.xlsx")


def ringkas(nilai):
    """(rata-rata, SD sampel pembagi N-1, N) - sesuai Persamaan 2.1 dan 2.2."""
    if not nilai:
        return None
    return (st.fmean(nilai), st.stdev(nilai) if len(nilai) > 1 else 0.0, len(nilai))


def ke_float(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def simpan(fig, keluar, nama):
    fig.savefig(keluar / nama)
    plt.close(fig)
    print(f"  {nama}")


# ---------------------------------------------------------------- fungsional
def rekap_fungsional(keluar):
    data = baca(FILE_FUNGSIONAL)
    if data is None:
        print(f"Fungsional: {FILE_FUNGSIONAL} belum ada, dilewati (jalankan uji_fungsional.py).")
        return
    if not data:
        print(f"Fungsional: {FILE_FUNGSIONAL} kosong, dilewati.")
        return

    per_skenario = defaultdict(lambda: [0, 0])
    per_jenis = defaultdict(lambda: [0, 0])
    hash_sama = defaultdict(lambda: [0, 0])
    alasan = {}
    for r in data:
        ok = r["sesuai"] == "Ya"
        for kum, kunci in ((per_skenario, (r["kombinasi"], r["skenario"])),
                           (per_jenis, (r["skenario"], r["jenis"]))):
            kum[kunci][0] += ok
            kum[kunci][1] += 1
        alasan.setdefault((r["skenario"], r["jenis"]), r.get("alasan", ""))
        if r["skenario"] == "Normal":
            hash_sama[r["kombinasi"]][0] += str(r["hash_tetap_sama"]).lower() in ("true", "1", "ya")
            hash_sama[r["kombinasi"]][1] += 1

    def sel(ok, n):
        return f"{ok}/{n} ({angka(100 * ok / n, 1)}%)" if n else "-"

    # baris = kombinasi (17 kombinasi terlalu lebar bila dijadikan kolom)
    skenario = ["Normal", "Manipulasi citra", "Manipulasi tanda tangan"]
    ada = [k for k in KOMBINASI if any(r["kombinasi"] == k for r in data)]
    baris = []
    for k in ada:
        baris.append([label_pendek(k)] + [sel(*per_skenario[(k, s)]) for s in skenario]
                     + [f"{hash_sama[k][0]}/{hash_sama[k][1]}"])
    tulis(keluar, "tabel_fungsional_skenario",
          ["Kode dan kombinasi (ECDSA P-256 +)"] + skenario + ["Hash berkas tetap sama (normal)"], baris)

    baris = [[s, j, sel(*per_jenis[(s, j)]), alasan[(s, j)]]
             for s, j in dict.fromkeys((r["skenario"], r["jenis"]) for r in data)]
    tulis(keluar, "tabel_fungsional_jenis",
          ["Skenario", "Jenis", f"Sesuai harapan ({len(ada)} kombinasi)", "Alasan yang ditampilkan"], baris)

    total_ok = sum(r["sesuai"] == "Ya" for r in data)
    print(f"Fungsional: {total_ok}/{len(data)} kasus sesuai harapan, {len(ada)} kombinasi")
    lain = sorted({r["kombinasi"] for r in data} - set(KOMBINASI))
    if lain:
        print(f"  PERINGATAN: kombinasi di data tetapi tidak ada di kombinasi.py: {', '.join(lain)}")


# ---------------------------------------------------------------- kinerja
def muat_kinerja(folder):
    path = folder / NAMA_PER_CITRA
    data = baca(path)
    if not data:
        sys.exit(f"{path} belum ada atau kosong. Jalankan dulu: python uji_kinerja.py "
                 f"(atau 'python uji_kinerja.py olah' bila data mentah sudah lengkap).")
    wajib = {"kode", "kategori", "citra", "n_tidak_valid", "file_asli_byte"} | \
            {m for m, _ in METRIK_WAKTU + METRIK_UKURAN}
    kurang = wajib - set(data[0])
    if kurang:
        sys.exit(f"Kolom berikut tidak ada di {path}: {', '.join(sorted(kurang))}. "
                 f"Pastikan uji_kinerja.py versi terbaru yang dipakai.")
    for r in data:
        for k, v in list(r.items()):
            if k not in ("kode", "label", "algoritma", "kurva_ecdsa", "pqc", "citra", "kategori", "mode"):
                r[k] = ke_float(v)

    tidak_valid = [r for r in data if r["n_tidak_valid"]]
    if tidak_valid:
        print(f"  PERINGATAN: {len(tidak_valid)} pasangan kombinasi-citra punya pengukuran TIDAK VALID. "
              f"Periksa sheet status di hasil_olahan.xlsx sebelum memakai angkanya.")
    return data


def kelompokkan(data):
    """{(kode, kategori|'Semua'): {metrik: (rata, sd, n)}} dari median per citra."""
    semua_metrik = [m for m, _ in METRIK_WAKTU + METRIK_UKURAN] + \
                   [m for a, b, _ in METRIK_KOMPONEN for m in (a, b)] + \
                   ["waktu_hash_ms", "waktu_simpan_ms", "waktu_baca_hash_ms",
                    "waktu_ttd_ecdsa_ms", "waktu_ttd_pqc_ms", "pertambahan_file_persen"]
    grup = defaultdict(lambda: defaultdict(list))
    for r in data:
        for kat in (r["kategori"], "Semua"):
            for m in semua_metrik:
                if r.get(m) is not None:
                    grup[(r["kode"], kat)][m].append(r[m])
    return {g: {m: ringkas(v) for m, v in ms.items()} for g, ms in grup.items()}


def rekap_kinerja(folder, keluar):
    data = muat_kinerja(folder)
    hasil = kelompokkan(data)
    ada = [k for k in KOMBINASI if (k, "Semua") in hasil]
    belum = [k for k in KOMBINASI if k not in ada]
    if belum:
        print(f"  Catatan: kombinasi yang belum ada datanya: {', '.join(belum)}")

    def rs(k, kat, m, des=3):
        v = hasil.get((k, kat), {}).get(m)
        return f"{angka(v[0], des)} ± {angka(v[1], des)}" if v else "-"

    # tabel waktu: baris = kombinasi x kategori, kolom = metrik
    baris = []
    for k in ada:
        for kat in KATEGORI + ["Semua"]:
            if (k, kat) in hasil:
                n = hasil[(k, kat)]["waktu_tanda_tangan_ms"][2]
                baris.append([label_pendek(k), kat, n] + [rs(k, kat, m) for m, _ in METRIK_WAKTU])
    tulis(keluar, "tabel_waktu", ["Kode dan kombinasi (ECDSA P-256 +)", "Kategori", "N citra"]
          + [f"{nama} (ms)" for _, nama in METRIK_WAKTU], baris)

    # tabel komponen: ECDSA vs PQC (semua citra)
    baris = []
    for k in ada:
        b = [label_pendek(k)]
        for m_e, m_p, _ in METRIK_KOMPONEN:
            b += [rs(k, "Semua", m_e), rs(k, "Semua", m_p)]
        baris.append(b)
    kolom = ["Kode dan kombinasi (ECDSA P-256 +)"]
    for _, _, nama in METRIK_KOMPONEN:
        kolom += [f"{nama} ECDSA (ms)", f"{nama} PQC (ms)"]
    tulis(keluar, "tabel_waktu_komponen", kolom, baris)

    # tabel ukuran (byte): ukuran kunci/paket tetap, tanda tangan ECDSA dan Falcon bisa bervariasi
    baris = []
    for k in ada:
        b = [label_pendek(k)]
        for m, _ in METRIK_UKURAN:
            v = [r[m] for r in data if r["kode"] == k and r[m] is not None]
            if not v:
                b.append("-")
            elif min(v) == max(v):
                b.append(angka(v[0], 0))
            else:
                b.append(f"{angka(st.fmean(v), 1)} ({angka(min(v), 0)}–{angka(max(v), 0)})")
        b.append(rs(k, "Semua", "pertambahan_file_persen", 2))
        baris.append(b)
    tulis(keluar, "tabel_ukuran", ["Kode dan kombinasi (ECDSA P-256 +)"]
          + [f"{nama} (byte)" for _, nama in METRIK_UKURAN] + ["Pertambahan ukuran file (%)"], baris)

    buat_grafik(data, hasil, ada, keluar)
    print(f"Kinerja: {len(data)} baris per citra dari {len(ada)} kombinasi direkap")


# ---------------------------------------------------------------- grafik
def batang_per_kategori(ax, hasil, ada, metrik, satuan):
    """Sumbu x = kombinasi, 3 batang per kombinasi (warna = kategori), sumbu y logaritmik.
    Skala log dipakai karena SLH-DSA varian s bisa ribuan kali lebih lambat dari ML-DSA."""
    x = np.arange(len(ada))
    lebar = 0.27
    for i, kat in enumerate(KATEGORI):
        rata = [hasil.get((k, kat), {}).get(metrik, (np.nan, 0, 0))[0] for k in ada]
        sd = [hasil.get((k, kat), {}).get(metrik, (0, 0, 0))[1] for k in ada]
        # error bar bawah dipotong agar tidak menembus nol di skala log
        bawah = [min(s, r * 0.999) if r == r else 0 for r, s in zip(rata, sd)]
        ax.bar(x + (i - 1) * lebar, rata, lebar - 0.03, color=WARNA_KAT[kat], label=f"{KAT_EN[kat]} images",
               yerr=[bawah, sd], error_kw={"elinewidth": 0.6, "capsize": 1.5, "ecolor": TINTA_2})
    ax.set_yscale("log")
    ax.set_xticks(x, [label_pendek(k) for k in ada], rotation=55, ha="right", fontsize=7.5)
    ax.set_ylabel(f"{satuan} (ms, log scale)")
    ax.legend(loc="upper left", ncol=3, fontsize=8)
    format_sumbu(ax, "y")


def buat_grafik(data, hasil, ada, keluar):
    lebar_fig = max(7.5, 0.5 * len(ada) + 1.5)

    # 1 & 2. waktu tanda tangan dan waktu verifikasi (inti kriptografi saja)
    for nama, metrik, judul in (("grafik_1_waktu_penandatanganan.png", "waktu_tanda_tangan_ms", "Signing time"),
                                ("grafik_2_waktu_verifikasi.png", "waktu_cek_ttd_ms", "Verification time")):
        fig, ax = plt.subplots(figsize=(lebar_fig, 4.2))
        batang_per_kategori(ax, hasil, ada, metrik, judul)
        simpan(fig, keluar, nama)

    # 3. porsi komponen proses penandatanganan (100%), total ditulis di ujung batang
    komponen = [("waktu_hash_ms", "File hash", BIRU),
                ("waktu_ttd_ecdsa_ms", "ECDSA signing", ORANYE),
                ("waktu_ttd_pqc_ms", "PQC signing", TOSKA),
                ("waktu_simpan_ms", "Insert APP15 package", KUNING)]
    fig, ax = plt.subplots(figsize=(7.5, 0.32 * len(ada) + 1.4))
    y = np.arange(len(ada))[::-1]
    nilai = np.array([[hasil[(k, "Semua")][m][0] for m, _, _ in komponen] for k in ada])
    total = nilai.sum(axis=1)
    porsi = nilai / total[:, None] * 100
    kiri = np.zeros(len(ada))
    for j, (_, label, warna) in enumerate(komponen):
        ax.barh(y, porsi[:, j], 0.7, left=kiri, color=warna, label=label, edgecolor="white", linewidth=1)
        kiri += porsi[:, j]
    for yy, t in zip(y, total):
        ax.annotate(f"{angka_en(t, 2)} ms", (100, yy), xytext=(4, 0), textcoords="offset points",
                    va="center", fontsize=7, color=TINTA)
    ax.set_yticks(y, [label_pendek(k) for k in ada], fontsize=7.5)
    ax.set_xlim(0, 100)
    # angka di kanan = jumlah rata-rata keempat komponen, sehingga dapat sedikit berbeda dari
    # waktu proses keseluruhan pada Tabel 4.5 (yang juga memuat penyusunan paket dan overhead lain)
    ax.set_xlabel("Share of signing process time (%); value at right: sum of the four components")
    ax.grid(axis="y", visible=False)
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=4, fontsize=7.5)
    simpan(fig, keluar, "grafik_3_komponen_penandatanganan.png")

    # 4. waktu pembangkitan kunci (semua citra)
    fig, ax = plt.subplots(figsize=(7.5, 0.32 * len(ada) + 1.2))
    rata = [hasil[(k, "Semua")]["waktu_keygen_total_ms"][0] for k in ada]
    sd = [hasil[(k, "Semua")]["waktu_keygen_total_ms"][1] for k in ada]
    ax.barh(y, rata, 0.6, color=BIRU,
            xerr=[[min(s, r * 0.999) for r, s in zip(rata, sd)], sd],
            error_kw={"elinewidth": 0.6, "capsize": 1.5, "ecolor": TINTA_2})
    ax.set_xscale("log")
    ax.set_yticks(y, [label_pendek(k) for k in ada], fontsize=7.5)
    ax.set_xlabel("Key generation time (ms, log scale)")
    ax.grid(axis="y", visible=False)
    format_sumbu(ax, "x")
    simpan(fig, keluar, "grafik_4_waktu_keygen.png")

    # 5. ukuran tanda tangan PQC dan pertambahan ukuran file (dua grafik, satu sumbu masing-masing)
    # Label kombinasi ditampilkan di sisi kiri KEDUA grafik (arahan pembimbing: tiap grafik
    # harus bisa dibaca sendiri, tidak meminjam label grafik di sebelahnya).
    fig, axs = plt.subplots(1, 2, figsize=(11, 0.32 * len(ada) + 1.4))
    for ax, (m, judul) in zip(axs, [("sig_pqc_byte", "PQC signature size (bytes, log scale)"),
                                    ("pertambahan_file_byte", "File size increase (bytes, log scale)")]):
        v = [hasil[(k, "Semua")][m][0] for k in ada]
        ax.barh(y, v, 0.6, color=BIRU)
        for yy, vv in zip(y, v):
            ax.annotate(angka_en(vv, 0), (vv, yy), xytext=(3, 0), textcoords="offset points",
                        va="center", fontsize=6.5, color=TINTA)
        ax.set_xscale("log")
        ax.set_xlabel(judul)
        ax.grid(axis="y", visible=False)
        ax.margins(x=0.25)
        format_sumbu(ax, "x")
    for ax in axs:
        ax.set_yticks(y, [label_pendek(k) for k in ada], fontsize=7.5)
    fig.tight_layout()
    simpan(fig, keluar, "grafik_5_ukuran.png")

    # 6. komponen klasik vs pasca-kuantum (tanda tangan dan verifikasi, semua citra)
    # Label kombinasi ditampilkan di sisi kiri KEDUA grafik (lihat catatan grafik 5).
    fig, axs = plt.subplots(1, 2, figsize=(11, 0.32 * len(ada) + 1.4))
    for ax, (m_e, m_p, judul) in zip(axs, METRIK_KOMPONEN[1:]):
        judul = {"Penandatanganan": "Signing", "Verifikasi": "Verification"}[judul]
        for dy, m, label, warna in ((0.2, m_e, "ECDSA P-256", BIRU), (-0.2, m_p, "Post-quantum", ORANYE)):
            ax.barh(y + dy, [hasil[(k, "Semua")][m][0] for k in ada], 0.38, color=warna, label=label)
        ax.set_xscale("log")
        ax.set_xlabel(f"{judul} time (ms, log scale)")
        ax.grid(axis="y", visible=False)
        format_sumbu(ax, "x")
    for ax in axs:
        ax.set_yticks(y, [label_pendek(k) for k in ada], fontsize=7.5)
    fig.legend(*axs[0].get_legend_handles_labels(), loc="upper center", ncol=2, fontsize=8,
               bbox_to_anchor=(0.5, 1.0), frameon=False)
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    simpan(fig, keluar, "grafik_6_ecdsa_vs_pqc.png")

    # 7. pengaruh ukuran berkas: hash dihitung atas seluruh byte berkas, jadi sumbu x = ukuran berkas.
    #    Satu titik = 1 citra x 1 kombinasi (median 10 pengulangan); warna = kategori resolusi.
    fig, axs = plt.subplots(1, 2, figsize=(9, 3.8))
    for ax, (m, judul) in zip(axs, [("waktu_hash_ms", "Hash time during signing (ms)"),
                                    ("waktu_baca_hash_ms", "Package read + hash recomputation time (ms)")]):
        for kat in KATEGORI:
            titik = [(r["file_asli_byte"] / 1024, r[m]) for r in data
                     if r["kategori"] == kat and r.get(m) is not None and r["file_asli_byte"]]
            if titik:
                xs, ys = zip(*titik)
                ax.scatter(xs, ys, s=12, color=WARNA_KAT[kat], label=f"{KAT_EN[kat]} images",
                           edgecolor="white", linewidth=0.4, alpha=0.85)
        ax.set_xlabel("Original file size (KB)")
        ax.set_ylabel(judul)
        format_sumbu(ax, "x")
        format_sumbu(ax, "y")
    axs[0].legend(loc="upper left", fontsize=7.5)
    fig.tight_layout()
    simpan(fig, keluar, "grafik_7_pengaruh_ukuran_berkas.png")


# ---------------------------------------------------------------- titik masuk
if __name__ == "__main__":
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("hasil")
    if not folder.is_dir():
        sys.exit(f"Folder {folder}/ tidak ditemukan. Jalankan dulu uji_kinerja.py.")
    keluar = folder / "rekap"
    keluar.mkdir(exist_ok=True)
    try:
        rekap_fungsional(keluar)
        rekap_kinerja(folder, keluar)
    except KeyboardInterrupt:
        sys.exit("\nDihentikan.")
    print(f"Selesai. Tabel dan grafik tersimpan di folder {keluar}/")
