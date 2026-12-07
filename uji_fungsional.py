"""Pengujian fungsional (subbab 3.8.1 - 3.8.3) pada 30 citra sampel.

Untuk setiap kombinasi hybrid dan setiap citra di sampel_30.csv:
  1. Skenario normal            : citra ditandatangani lalu diverifikasi  -> harapan VALID
                                  + cek: byte berkas bertanda tangan di luar segmen paket
                                    sama persis dengan berkas asli (hash berkas sama)
  2. Manipulasi citra (5 jenis) : piksel diubah, disimpan sebagai JPEG     -> harapan TIDAK VALID
  3. Manipulasi tanda tangan    : paket diubah lalu diverifikasi           -> harapan TIDAK VALID
     (6 jenis, 7 kasus)

Cara pakai (di WSL, venv-wsl aktif, dari folder simulator-hybrid-pqc):
    python uji_fungsional.py              # 30 citra (lengkap)
    python uji_fungsional.py 3            # uji coba cepat: 3 citra pertama saja

Hasil:
  - ringkasan di terminal
  - hasil_uji_fungsional.csv (rincian setiap kasus; ditimpa setiap kali dijalankan)
"""

import csv  # membaca dan menulis CSV
import sys  # membaca argumen perintah
import time  # mengukur lama pengujian
from collections import defaultdict  # kamus dengan nilai awal otomatis
from pathlib import Path  # mengolah path berkas

from core import citra, hybrid, manipulasi, proses  # modul inti, sama dengan yang dipakai simulator
from core.kombinasi import KOMBINASI  # daftar 17 kombinasi


def status_dari(hasil):  # ambil status dari hasil verifikasi
    """Mengambil status VALID / TIDAK VALID dari hasil verifikasi_citra."""
    if "status" in hasil:  # ada kolom status?
        return hasil["status"]  # pakai itu
    return "VALID" if hasil.get("valid") else "TIDAK VALID"  # kalau tidak, dari kolom valid


def baca_sampel(batas=None):  # membaca daftar citra sampel
    with open("sampel_30.csv", encoding="utf-8") as f:  # buka sampel_30.csv
        data = list(csv.DictReader(f))  # tiap baris jadi dictionary
    if batas:  # uji cepat?
        data = data[:batas]  # ambil sebagian saja
    for d in data:  # untuk tiap citra
        d["path"] = Path("sampel") / d["kategori"] / Path(d["file"]).name  # susun lokasi berkasnya
        if not d["path"].exists():  # berkas tidak ada?
            sys.exit(f"File sampel tidak ditemukan: {d['path']}. Jalankan dulu ambil_sampel.py")  # hentikan program
    return data  # kembalikan daftar


def jalankan(batas=None):  # alur utama pengujian
    sampel = baca_sampel(batas)  # baca sampel
    if len(sampel) < 2:  # kurang dari 2 citra?
        sys.exit("Butuh minimal 2 citra (untuk uji penukaran paket).")  # hentikan

    baris = []  # rincian semua kasus
    ringkasan = defaultdict(lambda: [0, 0])   # (kombinasi, skenario) -> [sesuai, total]
    per_jenis = defaultdict(lambda: [0, 0])   # (kombinasi, jenis)    -> [sesuai, total]
    hash_sama = defaultdict(lambda: [0, 0])   # kombinasi -> [sama, total]
    mulai = time.time()  # waktu mulai

    # Per kombinasi: 30 citra x 13 kasus (1 normal + 5 manipulasi citra + 7 manipulasi tanda tangan).
    # Total 17 x 30 x 13 = 6.630 pengujian. Kunci dibangkitkan sekali per kombinasi.
    for kombinasi in KOMBINASI:  # untuk tiap kombinasi
        print(f"Menguji {kombinasi} ...", flush=True)  # tampilkan progres
        kunci = hybrid.bangkitkan_kunci(kombinasi)  # satu pasang kunci per kombinasi
        kunci_publik = {kombinasi: hybrid.kunci_publik_dari(kunci)}  # kunci publik untuk verifikasi

        # 1) tandatangani semua citra dulu (paket citra lain dibutuhkan untuk uji penukaran)
        bertanda = []  # citra yang sudah ditandatangani
        for d in sampel:  # untuk tiap citra
            img_asli = citra.buka_citra(str(d["path"]))  # buka citra asli
            jpeg_ttd, _ = proses.tandatangani_citra(img_asli, kunci)  # tanda tangani
            img_ttd = citra.buka_citra(jpeg_ttd)      # dibaca ulang dari byte (seolah diunduh)
            # Cek tambahan skenario normal: bila segmen paket dicabut, byte berkas bertanda tangan harus SAMA PERSIS
            # dengan berkas asli. Ini bukti penanaman paket tidak mengubah data gambar (17 x 30 = 510 berkas).
            sama = (citra.cabut_paket(jpeg_ttd) == img_asli.berkas_jpeg  # paket dicabut = berkas asli?
                    and citra.hitung_hash(img_ttd) == citra.hitung_hash(img_asli))  # dan hash-nya sama?
            hash_sama[kombinasi][0] += sama  # hitung yang sama
            hash_sama[kombinasi][1] += 1  # hitung total
            bertanda.append((d, jpeg_ttd, img_ttd, citra.baca_paket(img_ttd), sama))  # simpan untuk tahap kedua

        # 2) jalankan semua kasus untuk setiap citra
        for i, (d, jpeg_ttd, img_ttd, paket, sama) in enumerate(bertanda):  # untuk tiap citra bertanda
            # Paket dari citra BERIKUTNYA (melingkar) dipakai untuk uji "penukaran paket dari citra lain".
            paket_lain = bertanda[(i + 1) % len(bertanda)][3]  # paket citra berikutnya
            # skenario normal memakai file JPEG bertanda tangan apa adanya (tanpa disimpan ulang)
            kasus = [("Normal", "Tanpa perubahan", jpeg_ttd, "VALID")]  # kasus 1: normal
            for jenis, fungsi in manipulasi.MANIPULASI_CITRA.items():  # lima manipulasi citra
                kasus.append(("Manipulasi citra", jenis, fungsi(img_ttd, paket), "TIDAK VALID"))  # harapannya TIDAK VALID
            for jenis, fungsi in manipulasi.MANIPULASI_TANDA_TANGAN.items():  # tujuh manipulasi tanda tangan
                kasus.append(("Manipulasi tanda tangan", jenis,  # tambahkan kasusnya
                              fungsi(img_ttd, paket, paket_citra_lain=paket_lain), "TIDAK VALID"))

            for skenario, jenis, data_file, harapan in kasus:  # jalankan 13 kasus
                hasil = proses.verifikasi_citra(citra.buka_citra(data_file), kunci_publik)  # verifikasi
                status = status_dari(hasil)  # ambil status
                # Lulus bila status hasil SAMA dengan harapan. Pada skenario normal harapannya VALID; pada semua
                # manipulasi harapannya TIDAK VALID, jadi "sesuai" tidak sama dengan "VALID".
                sesuai = status == harapan  # sesuai harapan?
                for kumpulan, kunci_ring in ((ringkasan, (kombinasi, skenario)),  # perbarui dua ringkasan
                                             (per_jenis, (kombinasi, jenis))):
                    kumpulan[kunci_ring][0] += sesuai  # tambah yang sesuai
                    kumpulan[kunci_ring][1] += 1  # tambah total
                baris.append({  # catat satu baris hasil
                    "kombinasi": kombinasi, "citra": Path(d["file"]).name, "kategori": d["kategori"],
                    "kelas": d["kelas"], "skenario": skenario, "jenis": jenis,
                    "hash_tetap_sama": sama if skenario == "Normal" else "",
                    "harapan": harapan, "hasil": status, "sesuai": "Ya" if sesuai else "TIDAK",
                    "ecdsa_cocok": hasil.get("ecdsa_cocok", hasil.get("ecdsa", "")),
                    "pqc_cocok": hasil.get("pqc_cocok", hasil.get("pqc", "")),
                    "alasan": hasil.get("alasan", ""),
                    "keterangan": hasil.get("keterangan", ""),
                })

    with open("hasil_uji_fungsional.csv", "w", newline="", encoding="utf-8") as f:  # simpan ke CSV (menimpa berkas lama)
        w = csv.DictWriter(f, fieldnames=list(baris[0].keys()))  # penulis CSV
        w.writeheader()  # tulis judul kolom
        w.writerows(baris)  # tulis semua baris

    print(f"\nJumlah citra: {len(sampel)} | waktu total: {time.time() - mulai:.1f} detik")  # tampilkan jumlah dan waktu
    print("Rincian setiap kasus: hasil_uji_fungsional.csv\n")

    print("=== Berkas bertanda tangan di luar segmen paket = berkas asli (hash sama) ===")  # judul bagian hash
    for k, (ok, total) in hash_sama.items():  # untuk tiap kombinasi
        print(f"  {k:32} {ok}/{total}")  # tampilkan sama/total

    print("\n=== Ringkasan per skenario (sesuai harapan) ===")  # judul ringkasan
    for (k, s), (ok, total) in ringkasan.items():  # untuk tiap skenario
        print(f"  {k:32} {s:26} {ok:>5}/{total:<5} ({100 * ok / total:5.1f}%)")  # tampilkan persentase

    print("\n=== Rincian per jenis manipulasi ===")  # judul rincian
    for (k, j), (ok, total) in per_jenis.items():  # untuk tiap jenis
        print(f"  {k:32} {j:46} {ok:>3}/{total:<3}")  # tampilkan

    gagal = [b for b in baris if b["sesuai"] != "Ya"] + \
        [1 for ok, total in hash_sama.values() if ok != total]  # kasus gagal, termasuk hash yang tidak sama
    print("\nSEMUA KASUS SESUAI HARAPAN" if not gagal  # kesimpulan akhir
          else f"\nADA {len(gagal)} KASUS TIDAK SESUAI, cek hasil_uji_fungsional.csv")


if __name__ == "__main__":  # dijalankan langsung?
    jalankan(int(sys.argv[1]) if len(sys.argv) > 1 else None)  # angka di perintah = jumlah citra