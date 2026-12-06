"""Memisahkan grafik 5, 6, dan 7 dari rekap_hasil.py menjadi satu gambar per panel.

Alasan: setiap gambar di laporan hanya boleh memuat satu panel (satu keterangan gambar),
berlatar putih. rekap_hasil.py tidak diubah; skrip ini memakai fungsi dan gaya yang sama,
sehingga angka, warna, dan urutan kombinasinya identik dengan grafik asli.

Keluaran (di <folder>/rekap/):
    grafik_5a_ukuran_tanda_tangan_pqc.png
    grafik_5b_pertambahan_ukuran_berkas.png
    grafik_6a_waktu_penandatanganan_ecdsa_vs_pqc.png
    grafik_6b_waktu_verifikasi_ecdsa_vs_pqc.png
    grafik_7a_waktu_hash_penandatanganan.png
    grafik_7b_waktu_baca_paket_dan_hash.png

Cara pakai (di WSL, dari folder simulator, .venv aktif):
    python rekap_gambar_pisah.py            # data lengkap di folder hasil/
    python rekap_gambar_pisah.py hasil_uji_coba
"""

import sys
from pathlib import Path

import rekap_hasil as R
from rekap_hasil import plt, np


def simpan(fig, keluar, nama):
    fig.patch.set_facecolor("white")
    fig.savefig(keluar / nama, facecolor="white")
    plt.close(fig)
    print(f"  {nama}")


def grafik_5(hasil, ada, keluar):
    y = np.arange(len(ada))[::-1]
    daftar = [("sig_pqc_byte", "Tanda tangan PQC (byte, skala log)", "grafik_5a_ukuran_tanda_tangan_pqc.png"),
              ("pertambahan_file_byte", "Pertambahan ukuran berkas (byte, skala log)",
               "grafik_5b_pertambahan_ukuran_berkas.png")]
    for m, judul, nama in daftar:
        fig, ax = plt.subplots(figsize=(5.2, 0.32 * len(ada) + 1.4))
        v = [hasil[(k, "Semua")][m][0] for k in ada]
        ax.barh(y, v, 0.6, color=R.BIRU)
        for yy, vv in zip(y, v):
            ax.annotate(R.angka(vv, 0), (vv, yy), xytext=(3, 0), textcoords="offset points",
                        va="center", fontsize=6.5, color=R.TINTA)
        ax.set_xscale("log")
        ax.set_xlabel(judul)
        ax.grid(axis="y", visible=False)
        ax.margins(x=0.25)
        R.format_sumbu(ax, "x")
        ax.set_yticks(y, [R.label_pendek(k) for k in ada], fontsize=7.5)
        fig.tight_layout()
        simpan(fig, keluar, nama)


def grafik_6(hasil, ada, keluar):
    y = np.arange(len(ada))[::-1]
    nama_berkas = ["grafik_6a_waktu_penandatanganan_ecdsa_vs_pqc.png",
                   "grafik_6b_waktu_verifikasi_ecdsa_vs_pqc.png"]
    for (m_e, m_p, judul), nama in zip(R.METRIK_KOMPONEN[1:], nama_berkas):
        fig, ax = plt.subplots(figsize=(5.2, 0.32 * len(ada) + 1.6))
        for dy, m, label, warna in ((0.2, m_e, "ECDSA P-256", R.BIRU), (-0.2, m_p, "Pasca-kuantum", R.ORANYE)):
            ax.barh(y + dy, [hasil[(k, "Semua")][m][0] for k in ada], 0.38, color=warna, label=label)
        ax.set_xscale("log")
        ax.set_xlabel(f"Waktu {judul.lower()} (ms, skala log)")
        ax.grid(axis="y", visible=False)
        R.format_sumbu(ax, "x")
        ax.set_yticks(y, [R.label_pendek(k) for k in ada], fontsize=7.5)
        ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=2, fontsize=8)
        fig.tight_layout()
        simpan(fig, keluar, nama)


def grafik_7(data, keluar):
    daftar = [("waktu_hash_ms", "Waktu hash saat penandatanganan (ms)", "grafik_7a_waktu_hash_penandatanganan.png"),
              ("waktu_baca_hash_ms", "Waktu baca paket + hash ulang (ms)", "grafik_7b_waktu_baca_paket_dan_hash.png")]
    for m, judul, nama in daftar:
        fig, ax = plt.subplots(figsize=(4.8, 3.8))
        for kat in R.KATEGORI:
            titik = [(r["file_asli_byte"] / 1024, r[m]) for r in data
                     if r["kategori"] == kat and r.get(m) is not None and r["file_asli_byte"]]
            if titik:
                xs, ys = zip(*titik)
                ax.scatter(xs, ys, s=12, color=R.WARNA_KAT[kat], label=f"Kategori {kat}",
                           edgecolor="white", linewidth=0.4, alpha=0.85)
        ax.set_xlabel("Ukuran berkas asli (KB)")
        ax.set_ylabel(judul)
        R.format_sumbu(ax, "x")
        R.format_sumbu(ax, "y")
        ax.legend(loc="upper left", fontsize=7.5)
        fig.tight_layout()
        simpan(fig, keluar, nama)


if __name__ == "__main__":
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("hasil")
    if not folder.is_dir():
        sys.exit(f"Folder {folder}/ tidak ditemukan. Jalankan dulu uji_kinerja.py.")
    keluar = folder / "rekap"
    keluar.mkdir(exist_ok=True)
    data = R.muat_kinerja(folder)
    hasil = R.kelompokkan(data)
    ada = [k for k in R.KOMBINASI if (k, "Semua") in hasil]
    print("Membuat gambar per panel:")
    grafik_5(hasil, ada, keluar)
    grafik_6(hasil, ada, keluar)
    grafik_7(data, keluar)
    print(f"Selesai. Enam gambar tersimpan di folder {keluar}/")