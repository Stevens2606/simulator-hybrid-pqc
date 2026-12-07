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

import csv  # membaca CSV
import statistics as st  # statistik
import sys  # argumen perintah
from collections import defaultdict  # kamus dengan nilai awal
from pathlib import Path  # mengolah path

try:  # coba muat pustaka grafik
    import matplotlib  # matplotlib
    matplotlib.use("Agg")                      # tanpa layar (WSL)
    import matplotlib.pyplot as plt  # membuat grafik
    import numpy as np  # NumPy
    from matplotlib.ticker import FuncFormatter, NullFormatter  # format angka sumbu
except ImportError as e:  # belum terpasang
    sys.exit(f"Pustaka grafik belum terpasang ({e.name}). Pasang dengan: pip install matplotlib numpy")  # hentikan

from core.kombinasi import KOMBINASI  # daftar kombinasi

FILE_FUNGSIONAL = Path("hasil_uji_fungsional.csv")  # hasil uji fungsional
NAMA_PER_CITRA = "hasil_olahan_per_citra.csv"  # hasil olahan kinerja
KATEGORI = ["Kecil", "Sedang", "Besar"]  # urutan kategori

# Warna: palet kategorikal yang sudah dicek aman untuk buta warna (urutan tetap).
BIRU, ORANYE, TOSKA, KUNING = "#257de0", "#f47230", "#00b894", "#f2a600"  # warna grafik
WARNA_KAT = {"Kecil": BIRU, "Sedang": ORANYE, "Besar": TOSKA}  # warna per kategori
TINTA, TINTA_2, GARIS = "#191919", "#666666", "#e3e6ea"  # warna teks dan garis

plt.rcParams.update({  # gaya seluruh grafik
    "font.family": "serif", "font.size": 9, "axes.edgecolor": GARIS, "axes.labelcolor": TINTA,
    "xtick.color": TINTA_2, "ytick.color": TINTA_2, "axes.spines.top": False,
    "axes.spines.right": False, "axes.grid": True, "grid.color": GARIS, "grid.linewidth": 0.6,
    "axes.axisbelow": True, "legend.frameon": False, "savefig.dpi": 300, "savefig.bbox": "tight",
})

METRIK_WAKTU = [  # metrik waktu dan namanya
    ("waktu_keygen_total_ms", "Waktu pembangkitan kunci"),
    ("waktu_tanda_tangan_ms", "Waktu penandatanganan (ECDSA + PQC)"),
    ("waktu_cek_ttd_ms", "Waktu verifikasi (ECDSA + PQC)"),
    ("waktu_penandatanganan_total_ms", "Waktu proses penandatanganan keseluruhan"),
    ("waktu_verifikasi_total_ms", "Waktu proses verifikasi keseluruhan"),
]
METRIK_KOMPONEN = [  # pasangan ECDSA dan PQC
    ("waktu_keygen_ecdsa_ms", "waktu_keygen_pqc_ms", "Pembangkitan kunci"),
    ("waktu_ttd_ecdsa_ms", "waktu_ttd_pqc_ms", "Penandatanganan"),
    ("waktu_verifikasi_ecdsa_ms", "waktu_verifikasi_pqc_ms", "Verifikasi"),
]
METRIK_UKURAN = [  # metrik ukuran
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
def angka(x, des=3):  # angka gaya Indonesia
    """Format angka gaya Indonesia: 1234.5 -> 1.234,500"""
    s = f"{x:,.{des}f}"  # format dulu
    return s.replace(",", "_").replace(".", ",").replace("_", ".")  # tukar titik dan koma


def angka_en(x, des=3):  # angka gaya Inggris
    """Format angka gaya Inggris untuk grafik: 1234.5 -> 1,234.500"""
    return f"{x:,.{des}f}"  # format


# Seluruh gambar laporan berbahasa Inggris (keputusan tim), sehingga label dan format angka
# pada GRAFIK memakai bahasa dan format Inggris. Tabel CSV/XLSX tetap format Indonesia.
KAT_EN = {"Kecil": "Small", "Sedang": "Medium", "Besar": "Large"}


def format_sumbu(ax, sumbu="y"):  # format sumbu grafik
    """Angka sumbu grafik memakai format Inggris (titik desimal, koma ribuan)."""
    def f(v, _):  # fungsi per nilai
        if v <= 0:  # nol atau negatif?
            return "0"  # tulis 0
        return angka_en(v, 0) if v >= 1 and float(v).is_integer() else angka_en(v, 3 if v < 0.1 else 1)  # jumlah desimal sesuai besar nilai
    poros = ax.yaxis if sumbu == "y" else ax.xaxis  # pilih sumbu
    poros.set_major_formatter(FuncFormatter(f))  # pasang format
    poros.set_minor_formatter(NullFormatter())   # tanpa label "3x10^1" pada skala log


# Kode K1-K17 mengikuti urutan entri di kombinasi.py, yang sama dengan urutan Tabel 3.11.
# Jika urutan kombinasi.py diubah, periksa kembali kesesuaiannya dengan Tabel 3.11.
KODE_K = {kode: f"K{i}" for i, kode in enumerate(KOMBINASI, 1)}


def label_pendek(kode):  # label kombinasi singkat
    """'ECDSA-P256+SLH-DSA-SHA2-128f' -> 'K6 SLH-DSA-SHA2-128f' (ECDSA sama di semua kombinasi)."""
    return f"{KODE_K[kode]} " + KOMBINASI[kode]["label"].split(" + ", 1)[-1]  # nomor K + nama PQC


def baca(path):  # membaca CSV
    if not Path(path).exists():  # tidak ada?
        return None  # kembalikan None
    with open(path, encoding="utf-8") as f:  # buka
        return list(csv.DictReader(f))  # baca semua


def tulis(keluar, nama, kolom, baris):  # menyimpan tabel
    """Simpan tabel sebagai CSV (';') dan XLSX dengan nama yang sama."""
    with open(keluar / f"{nama}.csv", "w", newline="", encoding="utf-8-sig") as f:  # buat CSV
        w = csv.writer(f, delimiter=";")  # pemisah titik koma
        w.writerow(kolom)  # judul
        w.writerows(baris)  # isi
    try:  # coba
        from openpyxl import Workbook  # pustaka Excel
        from openpyxl.styles import Alignment, Font  # gaya sel
    except ImportError:  # tidak terpasang
        print(f"  (openpyxl belum terpasang, {nama} hanya disimpan sebagai CSV)")  # beri tahu
        return  # berhenti
    wb = Workbook()  # buku kerja
    ws = wb.active  # lembar aktif
    ws.title = nama[:31]  # nama lembar (maks 31)
    ws.append(kolom)  # judul
    for b in baris:  # tiap baris
        ws.append([str(x) for x in b])  # isi sebagai teks
    for sel in ws[1]:  # tiap sel judul
        sel.font = Font(bold=True)  # tebalkan
    for kol in ws.columns:  # tiap kolom
        lebar = max(len(str(s.value or "")) for s in kol)  # teks terpanjang
        ws.column_dimensions[kol[0].column_letter].width = min(lebar + 2, 60)  # atur lebar
        for s in kol:  # tiap sel
            s.alignment = Alignment(vertical="top")  # rata atas
    ws.freeze_panes = "A2"  # bekukan judul
    wb.save(keluar / f"{nama}.xlsx")  # simpan


def ringkas(nilai):  # rata-rata, SD, N
    """(rata-rata, SD sampel pembagi N-1, N) - sesuai Persamaan 2.1 dan 2.2."""
    if not nilai:  # kosong?
        return None  # tidak ada
    return (st.fmean(nilai), st.stdev(nilai) if len(nilai) > 1 else 0.0, len(nilai))  # hitung


def ke_float(x):  # teks ke angka
    try:  # coba
        return float(x)  # ubah
    except (TypeError, ValueError):  # bukan angka
        return None  # None


def simpan(fig, keluar, nama):  # menyimpan grafik
    fig.savefig(keluar / nama)  # simpan
    plt.close(fig)  # tutup
    print(f"  {nama}")  # beri tahu


# ---------------------------------------------------------------- fungsional
def rekap_fungsional(keluar):  # rekap uji fungsional
    data = baca(FILE_FUNGSIONAL)  # baca hasil
    if data is None:  # belum ada?
        print(f"Fungsional: {FILE_FUNGSIONAL} belum ada, dilewati (jalankan uji_fungsional.py).")  # beri tahu
        return  # berhenti
    if not data:  # kosong?
        print(f"Fungsional: {FILE_FUNGSIONAL} kosong, dilewati.")  # beri tahu
        return  # berhenti

    per_skenario = defaultdict(lambda: [0, 0])  # hitungan per skenario
    per_jenis = defaultdict(lambda: [0, 0])  # per jenis
    hash_sama = defaultdict(lambda: [0, 0])  # hash tetap sama
    alasan = {}  # alasan per jenis
    for r in data:  # untuk tiap kasus
        ok = r["sesuai"] == "Ya"  # sesuai harapan?
        for kum, kunci in ((per_skenario, (r["kombinasi"], r["skenario"])),  # dua hitungan
                           (per_jenis, (r["skenario"], r["jenis"]))):
            kum[kunci][0] += ok  # tambah yang sesuai
            kum[kunci][1] += 1  # tambah total
        alasan.setdefault((r["skenario"], r["jenis"]), r.get("alasan", ""))  # simpan alasan pertama
        if r["skenario"] == "Normal":  # skenario normal?
            hash_sama[r["kombinasi"]][0] += str(r["hash_tetap_sama"]).lower() in ("true", "1", "ya")  # hitung hash yang sama
            hash_sama[r["kombinasi"]][1] += 1  # hitung total

    def sel(ok, n):  # format "x/y (persen)"
        return f"{ok}/{n} ({angka(100 * ok / n, 1)}%)" if n else "-"  # tulis

    # baris = kombinasi (17 kombinasi terlalu lebar bila dijadikan kolom)
    skenario = ["Normal", "Manipulasi citra", "Manipulasi tanda tangan"]  # tiga skenario
    ada = [k for k in KOMBINASI if any(r["kombinasi"] == k for r in data)]  # kombinasi yang ada datanya
    baris = []  # baris tabel
    for k in ada:  # tiap kombinasi
        baris.append([label_pendek(k)] + [sel(*per_skenario[(k, s)]) for s in skenario]  # satu baris
                     + [f"{hash_sama[k][0]}/{hash_sama[k][1]}"])
    tulis(keluar, "tabel_fungsional_skenario",  # simpan tabel skenario
          ["Kode dan kombinasi (ECDSA P-256 +)"] + skenario + ["Hash berkas tetap sama (normal)"], baris)

    baris = [[s, j, sel(*per_jenis[(s, j)]), alasan[(s, j)]]  # baris per jenis
             for s, j in dict.fromkeys((r["skenario"], r["jenis"]) for r in data)]
    tulis(keluar, "tabel_fungsional_jenis",  # simpan tabel jenis
          ["Skenario", "Jenis", f"Sesuai harapan ({len(ada)} kombinasi)", "Alasan yang ditampilkan"], baris)

    total_ok = sum(r["sesuai"] == "Ya" for r in data)  # total yang sesuai
    print(f"Fungsional: {total_ok}/{len(data)} kasus sesuai harapan, {len(ada)} kombinasi")  # tampilkan
    lain = sorted({r["kombinasi"] for r in data} - set(KOMBINASI))  # kombinasi tak dikenal
    if lain:  # ada?
        print(f"  PERINGATAN: kombinasi di data tetapi tidak ada di kombinasi.py: {', '.join(lain)}")  # peringatan


# ---------------------------------------------------------------- kinerja
def muat_kinerja(folder):  # memuat data kinerja
    path = folder / NAMA_PER_CITRA  # lokasi berkas
    data = baca(path)  # baca
    if not data:  # kosong?
        sys.exit(f"{path} belum ada atau kosong. Jalankan dulu: python uji_kinerja.py "  # hentikan
                 f"(atau 'python uji_kinerja.py olah' bila data mentah sudah lengkap).")
    wajib = {"kode", "kategori", "citra", "n_tidak_valid", "file_asli_byte"} | \
            {m for m, _ in METRIK_WAKTU + METRIK_UKURAN}
    kurang = wajib - set(data[0])  # kolom yang kurang
    if kurang:  # ada?
        sys.exit(f"Kolom berikut tidak ada di {path}: {', '.join(sorted(kurang))}. "  # hentikan
                 f"Pastikan uji_kinerja.py versi terbaru yang dipakai.")
    for r in data:  # tiap baris
        for k, v in list(r.items()):  # tiap kolom
            if k not in ("kode", "label", "algoritma", "kurva_ecdsa", "pqc", "citra", "kategori", "mode"):  # bukan kolom teks?
                r[k] = ke_float(v)  # ubah ke angka

    tidak_valid = [r for r in data if r["n_tidak_valid"]]  # cari yang tidak valid
    if tidak_valid:  # ada?
        print(f"  PERINGATAN: {len(tidak_valid)} pasangan kombinasi-citra punya pengukuran TIDAK VALID. "  # peringatan
              f"Periksa sheet status di hasil_olahan.xlsx sebelum memakai angkanya.")
    return data  # kembalikan


def kelompokkan(data):  # mengelompokkan data
    """{(kode, kategori|'Semua'): {metrik: (rata, sd, n)}} dari median per citra."""
    semua_metrik = [m for m, _ in METRIK_WAKTU + METRIK_UKURAN] + \
                   [m for a, b, _ in METRIK_KOMPONEN for m in (a, b)] + \
                   ["waktu_hash_ms", "waktu_simpan_ms", "waktu_baca_hash_ms",
                    "waktu_ttd_ecdsa_ms", "waktu_ttd_pqc_ms", "pertambahan_file_persen"]
    grup = defaultdict(lambda: defaultdict(list))  # wadah bertingkat
    for r in data:  # tiap baris
        for kat in (r["kategori"], "Semua"):  # kategorinya dan "Semua"
            for m in semua_metrik:  # tiap metrik
                if r.get(m) is not None:  # ada nilai?
                    grup[(r["kode"], kat)][m].append(r[m])  # masukkan
    return {g: {m: ringkas(v) for m, v in ms.items()} for g, ms in grup.items()}  # ringkas tiap kelompok


def rekap_kinerja(folder, keluar):  # membuat tabel kinerja
    data = muat_kinerja(folder)  # muat data
    hasil = kelompokkan(data)  # kelompokkan
    ada = [k for k in KOMBINASI if (k, "Semua") in hasil]  # kombinasi yang ada
    belum = [k for k in KOMBINASI if k not in ada]  # yang belum
    if belum:  # ada?
        print(f"  Catatan: kombinasi yang belum ada datanya: {', '.join(belum)}")  # beri tahu

    def rs(k, kat, m, des=3):  # format rata ± SD
        v = hasil.get((k, kat), {}).get(m)  # ambil nilai
        return f"{angka(v[0], des)} ± {angka(v[1], des)}" if v else "-"  # tulis

    # tabel waktu: baris = kombinasi x kategori, kolom = metrik
    baris = []  # baris tabel
    for k in ada:  # tiap kombinasi
        for kat in KATEGORI + ["Semua"]:  # tiap kategori
            if (k, kat) in hasil:  # ada datanya?
                n = hasil[(k, kat)]["waktu_tanda_tangan_ms"][2]  # jumlah citra
                baris.append([label_pendek(k), kat, n] + [rs(k, kat, m) for m, _ in METRIK_WAKTU])  # satu baris
    tulis(keluar, "tabel_waktu", ["Kode dan kombinasi (ECDSA P-256 +)", "Kategori", "N citra"]  # simpan tabel waktu
          + [f"{nama} (ms)" for _, nama in METRIK_WAKTU], baris)

    # tabel komponen: ECDSA vs PQC (semua citra)
    baris = []  # baris tabel
    for k in ada:  # tiap kombinasi
        b = [label_pendek(k)]  # label
        for m_e, m_p, _ in METRIK_KOMPONEN:  # tiga operasi
            b += [rs(k, "Semua", m_e), rs(k, "Semua", m_p)]  # ECDSA dan PQC
        baris.append(b)  # tambahkan
    kolom = ["Kode dan kombinasi (ECDSA P-256 +)"]  # judul kolom
    for _, _, nama in METRIK_KOMPONEN:  # tiap operasi
        kolom += [f"{nama} ECDSA (ms)", f"{nama} PQC (ms)"]  # dua kolom
    tulis(keluar, "tabel_waktu_komponen", kolom, baris)  # simpan tabel komponen

    # tabel ukuran (byte): ukuran kunci/paket tetap, tanda tangan ECDSA dan Falcon bisa bervariasi
    baris = []  # baris tabel
    for k in ada:  # tiap kombinasi
        b = [label_pendek(k)]  # label
        for m, _ in METRIK_UKURAN:  # tiap metrik ukuran
            v = [r[m] for r in data if r["kode"] == k and r[m] is not None]  # kumpulkan nilai
            if not v:  # kosong?
                b.append("-")  # strip
            elif min(v) == max(v):  # ukurannya tetap?
                b.append(angka(v[0], 0))  # tulis satu angka
            else:  # bervariasi
                b.append(f"{angka(st.fmean(v), 1)} ({angka(min(v), 0)}–{angka(max(v), 0)})")  # rata-rata (min–maks)
        b.append(rs(k, "Semua", "pertambahan_file_persen", 2))  # persen pertambahan
        baris.append(b)  # tambahkan
    tulis(keluar, "tabel_ukuran", ["Kode dan kombinasi (ECDSA P-256 +)"]  # simpan tabel ukuran
          + [f"{nama} (byte)" for _, nama in METRIK_UKURAN] + ["Pertambahan ukuran file (%)"], baris)

    buat_grafik(data, hasil, ada, keluar)  # buat grafik
    print(f"Kinerja: {len(data)} baris per citra dari {len(ada)} kombinasi direkap")  # beri tahu


# ---------------------------------------------------------------- grafik
def batang_per_kategori(ax, hasil, ada, metrik, satuan):  # batang per kategori
    """Sumbu x = kombinasi, 3 batang per kombinasi (warna = kategori), sumbu y logaritmik.
    Skala log dipakai karena SLH-DSA varian s bisa ribuan kali lebih lambat dari ML-DSA."""
    x = np.arange(len(ada))  # posisi kombinasi
    lebar = 0.27  # lebar batang
    for i, kat in enumerate(KATEGORI):  # tiap kategori
        rata = [hasil.get((k, kat), {}).get(metrik, (np.nan, 0, 0))[0] for k in ada]  # rata-rata
        sd = [hasil.get((k, kat), {}).get(metrik, (0, 0, 0))[1] for k in ada]  # simpangan baku
        # error bar bawah dipotong agar tidak menembus nol di skala log
        bawah = [min(s, r * 0.999) if r == r else 0 for r, s in zip(rata, sd)]  # batas bawah galat
        ax.bar(x + (i - 1) * lebar, rata, lebar - 0.03, color=WARNA_KAT[kat], label=f"{KAT_EN[kat]} images",  # gambar batang
               yerr=[bawah, sd], error_kw={"elinewidth": 0.6, "capsize": 1.5, "ecolor": TINTA_2})
    ax.set_yscale("log")  # skala logaritmik
    ax.set_xticks(x, [label_pendek(k) for k in ada], rotation=55, ha="right", fontsize=7.5)  # label kombinasi
    ax.set_ylabel(f"{satuan} (ms, log scale)")  # label sumbu y
    ax.legend(loc="upper left", ncol=3, fontsize=8)  # legenda
    format_sumbu(ax, "y")  # format angka


def buat_grafik(data, hasil, ada, keluar):  # membuat tujuh grafik
    lebar_fig = max(7.5, 0.5 * len(ada) + 1.5)  # lebar gambar

    # 1 & 2. waktu tanda tangan dan waktu verifikasi (inti kriptografi saja)
    for nama, metrik, judul in (("grafik_1_waktu_penandatanganan.png", "waktu_tanda_tangan_ms", "Signing time"),  # grafik 1 dan 2
                                ("grafik_2_waktu_verifikasi.png", "waktu_cek_ttd_ms", "Verification time")):
        fig, ax = plt.subplots(figsize=(lebar_fig, 4.2))  # siapkan
        batang_per_kategori(ax, hasil, ada, metrik, judul)  # gambar batang
        simpan(fig, keluar, nama)  # simpan

    # 3. porsi komponen proses penandatanganan (100%), total ditulis di ujung batang
    komponen = [("waktu_hash_ms", "File hash", BIRU),  # empat komponen
                ("waktu_ttd_ecdsa_ms", "ECDSA signing", ORANYE),
                ("waktu_ttd_pqc_ms", "PQC signing", TOSKA),
                ("waktu_simpan_ms", "Insert APP15 package", KUNING)]
    fig, ax = plt.subplots(figsize=(7.5, 0.32 * len(ada) + 1.4))  # siapkan
    y = np.arange(len(ada))[::-1]  # posisi tegak
    nilai = np.array([[hasil[(k, "Semua")][m][0] for m, _, _ in komponen] for k in ada])  # rata-rata tiap komponen
    total = nilai.sum(axis=1)  # jumlahnya
    porsi = nilai / total[:, None] * 100  # ubah ke persen
    kiri = np.zeros(len(ada))  # posisi awal batang
    for j, (_, label, warna) in enumerate(komponen):  # tiap komponen
        ax.barh(y, porsi[:, j], 0.7, left=kiri, color=warna, label=label, edgecolor="white", linewidth=1)  # batang bertumpuk
        kiri += porsi[:, j]  # geser
    for yy, t in zip(y, total):  # tiap kombinasi
        ax.annotate(f"{angka_en(t, 2)} ms", (100, yy), xytext=(4, 0), textcoords="offset points",  # tulis total
                    va="center", fontsize=7, color=TINTA)
    ax.set_yticks(y, [label_pendek(k) for k in ada], fontsize=7.5)  # label
    ax.set_xlim(0, 100)  # 0 sampai 100
    # angka di kanan = jumlah rata-rata keempat komponen, sehingga dapat sedikit berbeda dari
    # waktu proses keseluruhan pada Tabel 4.5 (yang juga memuat penyusunan paket dan overhead lain)
    ax.set_xlabel("Share of signing process time (%); value at right: sum of the four components")  # label sumbu
    ax.grid(axis="y", visible=False)  # tanpa garis bantu y
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=4, fontsize=7.5)  # legenda
    simpan(fig, keluar, "grafik_3_komponen_penandatanganan.png")  # simpan

    # 4. waktu pembangkitan kunci (semua citra)
    fig, ax = plt.subplots(figsize=(7.5, 0.32 * len(ada) + 1.2))  # siapkan
    rata = [hasil[(k, "Semua")]["waktu_keygen_total_ms"][0] for k in ada]  # rata-rata keygen
    sd = [hasil[(k, "Semua")]["waktu_keygen_total_ms"][1] for k in ada]  # simpangan baku
    ax.barh(y, rata, 0.6, color=BIRU,  # batang mendatar
            xerr=[[min(s, r * 0.999) for r, s in zip(rata, sd)], sd],
            error_kw={"elinewidth": 0.6, "capsize": 1.5, "ecolor": TINTA_2})
    ax.set_xscale("log")  # skala log
    ax.set_yticks(y, [label_pendek(k) for k in ada], fontsize=7.5)  # label
    ax.set_xlabel("Key generation time (ms, log scale)")  # label sumbu
    ax.grid(axis="y", visible=False)  # tanpa garis bantu
    format_sumbu(ax, "x")  # format angka
    simpan(fig, keluar, "grafik_4_waktu_keygen.png")  # simpan

    # 5. ukuran tanda tangan PQC dan pertambahan ukuran file (dua grafik, satu sumbu masing-masing)
    # Label kombinasi ditampilkan di sisi kiri KEDUA grafik (arahan pembimbing: tiap grafik
    # harus bisa dibaca sendiri, tidak meminjam label grafik di sebelahnya).
    fig, axs = plt.subplots(1, 2, figsize=(11, 0.32 * len(ada) + 1.4))  # dua grafik berdampingan
    for ax, (m, judul) in zip(axs, [("sig_pqc_byte", "PQC signature size (bytes, log scale)"),  # tiap grafik
                                    ("pertambahan_file_byte", "File size increase (bytes, log scale)")]):
        v = [hasil[(k, "Semua")][m][0] for k in ada]  # nilainya
        ax.barh(y, v, 0.6, color=BIRU)  # batang
        for yy, vv in zip(y, v):  # tiap batang
            ax.annotate(angka_en(vv, 0), (vv, yy), xytext=(3, 0), textcoords="offset points",  # tulis angkanya
                        va="center", fontsize=6.5, color=TINTA)
        ax.set_xscale("log")  # skala log
        ax.set_xlabel(judul)  # label
        ax.grid(axis="y", visible=False)  # tanpa garis bantu
        ax.margins(x=0.25)  # ruang di kanan
        format_sumbu(ax, "x")  # format angka
    for ax in axs:  # kedua grafik
        ax.set_yticks(y, [label_pendek(k) for k in ada], fontsize=7.5)  # pasang label
    fig.tight_layout()  # rapikan
    simpan(fig, keluar, "grafik_5_ukuran.png")  # simpan

    # 6. komponen klasik vs pasca-kuantum (tanda tangan dan verifikasi, semua citra)
    # Label kombinasi ditampilkan di sisi kiri KEDUA grafik (lihat catatan grafik 5).
    fig, axs = plt.subplots(1, 2, figsize=(11, 0.32 * len(ada) + 1.4))  # dua grafik
    for ax, (m_e, m_p, judul) in zip(axs, METRIK_KOMPONEN[1:]):  # tanda tangan dan verifikasi
        judul = {"Penandatanganan": "Signing", "Verifikasi": "Verification"}[judul]  # judul Inggris
        for dy, m, label, warna in ((0.2, m_e, "ECDSA P-256", BIRU), (-0.2, m_p, "Post-quantum", ORANYE)):  # ECDSA dan PQC
            ax.barh(y + dy, [hasil[(k, "Semua")][m][0] for k in ada], 0.38, color=warna, label=label)  # batang
        ax.set_xscale("log")  # skala log
        ax.set_xlabel(f"{judul} time (ms, log scale)")  # label
        ax.grid(axis="y", visible=False)  # tanpa garis bantu
        format_sumbu(ax, "x")  # format angka
    for ax in axs:  # kedua grafik
        ax.set_yticks(y, [label_pendek(k) for k in ada], fontsize=7.5)  # pasang label
    fig.legend(*axs[0].get_legend_handles_labels(), loc="upper center", ncol=2, fontsize=8,  # satu legenda bersama
               bbox_to_anchor=(0.5, 1.0), frameon=False)
    fig.tight_layout(rect=(0, 0, 1, 0.95))  # rapikan
    simpan(fig, keluar, "grafik_6_ecdsa_vs_pqc.png")  # simpan

    # 7. pengaruh ukuran berkas: hash dihitung atas seluruh byte berkas, jadi sumbu x = ukuran berkas.
    #    Satu titik = 1 citra x 1 kombinasi (median 10 pengulangan); warna = kategori resolusi.
    fig, axs = plt.subplots(1, 2, figsize=(9, 3.8))  # dua grafik sebar
    for ax, (m, judul) in zip(axs, [("waktu_hash_ms", "Hash time during signing (ms)"),  # tiap grafik
                                    ("waktu_baca_hash_ms", "Package read + hash recomputation time (ms)")]):
        for kat in KATEGORI:  # tiap kategori
            titik = [(r["file_asli_byte"] / 1024, r[m]) for r in data  # pasangan ukuran dan waktu
                     if r["kategori"] == kat and r.get(m) is not None and r["file_asli_byte"]]
            if titik:  # ada data?
                xs, ys = zip(*titik)  # pisahkan x dan y
                ax.scatter(xs, ys, s=12, color=WARNA_KAT[kat], label=f"{KAT_EN[kat]} images",  # gambar titik
                           edgecolor="white", linewidth=0.4, alpha=0.85)
        ax.set_xlabel("Original file size (KB)")  # label x
        ax.set_ylabel(judul)  # label y
        format_sumbu(ax, "x")  # format x
        format_sumbu(ax, "y")  # format y
    axs[0].legend(loc="upper left", fontsize=7.5)  # legenda
    fig.tight_layout()  # rapikan
    simpan(fig, keluar, "grafik_7_pengaruh_ukuran_berkas.png")  # simpan


# ---------------------------------------------------------------- titik masuk
if __name__ == "__main__":  # dijalankan langsung?
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("hasil")  # folder dari argumen, atau hasil/
    if not folder.is_dir():  # tidak ada?
        sys.exit(f"Folder {folder}/ tidak ditemukan. Jalankan dulu uji_kinerja.py.")  # hentikan
    keluar = folder / "rekap"  # folder keluaran
    keluar.mkdir(exist_ok=True)  # buat
    try:  # coba
        rekap_fungsional(keluar)  # rekap fungsional
        rekap_kinerja(folder, keluar)  # rekap kinerja
    except KeyboardInterrupt:  # dihentikan pengguna
        sys.exit("\nDihentikan.")  # keluar
    print(f"Selesai. Tabel dan grafik tersimpan di folder {keluar}/")  # beri tahu
