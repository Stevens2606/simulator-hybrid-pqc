# Simulator Hybrid Post-Quantum Digital Signature untuk Integritas Citra Medis

Simulator berbasis web untuk memperagakan dan menguji **tanda tangan digital hybrid**
(ECDSA P-256 + satu algoritma pasca-kuantum) pada citra rontgen dada berformat JPEG.
Citra dinyatakan **VALID** hanya jika **kedua tanda tangan cocok** (aturan AND).

Tugas Akhir D3 Teknologi Informasi, Institut Teknologi Del, Kelompok 17
- Steven Simanjuntak
- Tiur Juliana Sitorus
- Maria Christin Gurning

Pembimbing: Togu Novriansyah Turnip, S.S.T., M.I.M.

---

## Cara kerja singkat

**Penandatanganan (pengirim)**
1. Berkas citra JPEG dibaca sebagai deretan byte.
2. Dihitung hash SHA-256 dari seluruh byte berkas di luar segmen paket tanda tangan (APP15).
3. Hash yang sama ditandatangani dua kali: ECDSA P-256 (σ1) dan algoritma pasca-kuantum (σ2).
4. Nama kombinasi, nama berkas, hash, σ1, dan σ2 disusun menjadi satu paket biner (versi 3)
   lalu disisipkan sebagai satu segmen APP15 dengan identitas `HybridSignature`.
   Byte citra di luar segmen itu tidak diubah.

**Verifikasi (penerima)**
1. Paket dibaca dari segmen APP15. Tidak ada paket, paket rusak, atau lebih dari satu paket
   berarti TIDAK VALID (tampil sebagai INVALID di antarmuka).
2. Hash dihitung ulang dari berkas yang diterima. Hash yang tersimpan di paket tidak dipakai
   untuk memverifikasi.
3. σ1 dan σ2 diperiksa dengan kunci publik masing-masing.
4. VALID hanya jika keduanya cocok.

## Kombinasi yang diuji (17)

ECDSA P-256 dipasangkan dengan:

| Kode | Algoritma | Varian | Level NIST |
|---|---|---|---|
| K1 sampai K3 | ML-DSA | 44 / 65 / 87 | 2 / 3 / 5 |
| K4 dan K5 | Falcon (FN-DSA masih draf) | 512 / 1024 | 1 / 5 |
| K6 sampai K17 | SLH-DSA (SHA2 dan SHAKE, jenis f dan s) | 128 / 192 / 256 | 1 / 3 / 5 |

Daftar lengkap ada di `core/kombinasi.py`.

## Halaman simulator

| Halaman | Fungsi |
|---|---|
| Sign Image | Unggah JPEG, pilih kombinasi, unduh JPEG bertanda tangan |
| Status and Verification | Simulasi pengirim, perjalanan, dan penerima, dengan atau tanpa manipulasi |
| External File Verification | Verifikasi berkas JPEG dari luar simulator |
| Performance Comparison | Perbandingan waktu dan ukuran antarkombinasi pada sesi, ditambah uji batch (sampai 30 citra, hanya demonstrasi) dan Batch Verification |

Antarmuka berbahasa Inggris. Batas unggah 30 MB dan 20 citra bertanda tangan per sesi.
Data hanya disimpan di memori server selama sesi (tanpa basis data), dan cookie hanya berisi
kode sesi.

## Struktur folder

```
├── app.py                 # aplikasi Flask (rute dan halaman)
├── core/
│   ├── kombinasi.py       # daftar 17 kombinasi hybrid
│   ├── lingkungan.py      # mencatat OS, versi pustaka, dan lokasi liboqs saat program dimulai
│   ├── hybrid.py          # pembangkitan kunci, tanda tangan, verifikasi
│   ├── citra.py           # hash berkas, paket biner v3, segmen APP15
│   ├── manipulasi.py      # skenario manipulasi citra dan tanda tangan
│   └── proses.py          # proses penandatanganan dan verifikasi + pengukuran waktu
├── templates/             # tampilan HTML (Bootstrap 5)
├── sampel/, sampel_30.csv # 30 citra sampel (10 per kategori resolusi)
├── uji_fungsional.py      # pengujian fungsional
├── uji_kinerja.py         # pengujian kinerja
├── rekap_hasil.py         # tabel dan grafik untuk Bab IV
├── cek_lingkungan.py      # spesifikasi perangkat dan versi pustaka
├── cek_koneksi_linux.py   # bukti Python di Linux terhubung ke liboqs
├── cek_slh_windows.py     # pemeriksaan SLH-DSA SHA-2 (bukti Windows vs WSL)
└── dokumentasi/           # bukti SLH-DSA Windows vs WSL
```

## Lingkungan

**Seluruh sistem dijalankan di Linux, yaitu Ubuntu pada WSL 2**: server Flask, pustaka
kriptografi, dan semua skrip pengujian. Tidak ada bagian yang dijalankan di Windows.

Alur pemanggilan pustaka:

```
ECDSA : core/hybrid.py -> cryptography
PQC   : core/hybrid.py -> liboqs-python (modul oqs) -> liboqs (file .so, bahasa C)
```

| Perangkat lunak | Versi |
|---|---|
| Python | 3.14 |
| Flask | 3.1.3 |
| liboqs / liboqs-python | 0.16.0 / 0.16.0.1 |
| cryptography | 50.0.2 |
| Pillow / NumPy | 12.3.0 / 2.5.4 |
| Bootstrap / Bootstrap Icons (CDN) | 5.3.3 / 1.11.3 |

Versi yang benar-benar terpasang di komputer masing-masing bisa dilihat dengan
`python cek_koneksi_linux.py` (lihat bawah).

Catatan: pada percobaan awal, enam varian SLH-DSA berbasis SHA-2 selalu gagal diverifikasi
saat dijalankan langsung di Windows, sedangkan di WSL 2 seluruh 17 kombinasi berhasil.
Penyebab pastinya belum diketahui. Buktinya ada di `dokumentasi/`.

## Menjalankan simulator

```bash
cd <folder proyek>
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python cek_koneksi_linux.py      # pastikan Python terhubung ke liboqs
python app.py
```

Buka `http://127.0.0.1:5000` di peramban (perlu internet untuk Bootstrap).

Setiap kali `app.py`, `uji_fungsional.py`, atau `uji_kinerja.py` dimulai, terminal mencetak
tiga baris `[Lingkungan]` berisi sistem operasi (Linux, Ubuntu, WSL 2), versi Python dan
pustaka, serta file `liboqs.so` yang dimuat. Baris ini dicetak ke stderr dan tidak
mengubah hasil proses.

`cek_koneksi_linux.py` menampilkan sistem operasi, versi pustaka, file `liboqs.so` yang
dimuat, ketersediaan 17 algoritma, dan satu putaran kunci, tanda tangan, verifikasi.
Tambahkan `--semua` untuk mencoba seluruh 17 kombinasi.

## Menjalankan pengujian

```bash
python uji_fungsional.py            # 30 citra, 13 kasus per citra
python uji_fungsional.py 3          # uji coba cepat: 3 citra
python uji_kinerja.py               # lengkap: 30 citra x 10 pengulangan -> folder hasil/
python uji_kinerja.py 3 2           # uji coba: 3 citra x 2 pengulangan -> folder hasil_uji_coba/
python uji_kinerja.py olah          # hanya mengolah ulang data mentah di folder hasil/
python rekap_hasil.py               # tabel dan grafik dari folder hasil/
```

Kalau pengukuran kinerja terhenti, jalankan perintah yang sama lagi: pengukuran yang sudah
ada dilewati dan sisanya dilanjutkan. Saat mengukur, laptop terhubung ke pengisi daya dan
aplikasi lain ditutup.

## Dataset

Chest X-Ray Images (Pneumonia), Kaggle: 5.856 citra JPEG. Sampel pengujian 30 citra
(10 Kecil, 10 Sedang, 10 Besar menurut jumlah piksel), seed 42, daftarnya di `sampel_30.csv`.
