# Simulator Hybrid Post-Quantum Digital Signature untuk Integritas Citra Medis

Simulator berbasis web untuk memperagakan dan menguji **tanda tangan digital hybrid**
(ECDSA P-256 + satu algoritma pasca-kuantum) pada citra rontgen dada berformat JPEG.
Citra dinyatakan **VALID** hanya jika **kedua tanda tangan cocok** (aturan AND).

Tugas Akhir D3 Teknologi Informasi, Institut Teknologi Del
- Steven Simanjuntak
- Tiur Juliana Sitorus
- Maria Christin Gurning

Pembimbing: Togu Novriansyah Turnip, S.S.T., M.I.M.

---

## Cara kerja singkat

**Penandatanganan (pengirim)**
1. Byte berkas JPEG dibaca apa adanya (tidak didekode, tidak dikompres ulang).
2. Dihitung hash H = SHA-256 atas seluruh byte berkas.
3. Disusun pesan M = SHA-256(penanda | versi | nama kombinasi | nama berkas | H), supaya metadata
   paket ikut terlindungi. Pesan M yang sama ditandatangani dua kali: ECDSA P-256 (σ1) dan
   algoritma pasca-kuantum (σ2).
4. Paket biner (versi, nama kombinasi, nama berkas, hash, σ1, σ2) ditanam sebagai satu
   segmen APP15 berpenanda `HybridSignature` di dalam berkas JPEG. Hasilnya tetap satu berkas JPEG.

**Verifikasi (penerima)**
1. Paket dibaca dari segmen APP15 (tidak ada, rusak, atau lebih dari satu → TIDAK VALID).
2. Segmen paket dicabut, lalu hash H' dihitung ulang dari sisa byte berkas, dan M' disusun dari
   nama di paket dan H' (bukan dari hash yang tercatat di paket).
3. σ1 dan σ2 diperiksa terhadap M' dengan kunci publik masing-masing.
4. VALID hanya jika keduanya cocok **dan** hash yang tercatat di paket sama dengan H'.

Kunci publik disimpan di memori server selama sesi browser. Distribusi kunci publik ke pihak
lain berada di luar lingkup penelitian.

## Kombinasi yang diuji (17)

ECDSA P-256 dipasangkan dengan:

| Algoritma | Varian | Level NIST |
|---|---|---|
| ML-DSA | 44 / 65 / 87 | 2 / 3 / 5 |
| Falcon | 512 / 1024 | 1 / 5 |
| SLH-DSA (SHA2 dan SHAKE, varian s dan f) | 128 / 192 / 256 | 1 / 3 / 5 |

Daftar lengkap ada di `core/kombinasi.py`. Menambah parameter set cukup mengubah berkas itu.

## Halaman simulator

| Halaman | Fungsi |
|---|---|
| Sign Image | Unggah JPEG, pilih kombinasi, hasilkan JPEG bertanda tangan |
| Status and Verification | Simulasi pengirim → perjalanan → penerima, dengan atau tanpa gangguan (parameter gangguan dapat diatur, disertai peta perbedaan dan zoom) |
| External File Verification | Verifikasi berkas JPEG bertanda tangan yang diunggah |
| Performance Comparison | Perbandingan waktu dan ukuran antarkombinasi, Batch Test, dan Batch Verification |
| Configuration | Konfigurasi sistem dan pustaka yang dipakai, serta uji pemanggilan pustaka |

Antarmuka berbahasa Inggris. Data hanya disimpan selama sesi (tanpa basis data).

## Struktur folder

```
simulator-hybrid-pqc/
├── app.py                 # aplikasi Flask (simulator web)
├── core/
│   ├── kombinasi.py       # daftar 17 kombinasi hybrid
│   ├── hybrid.py          # pembangkitan kunci, tanda tangan, verifikasi (aturan AND)
│   ├── citra.py           # hash berkas, paket biner, segmen APP15 JPEG
│   ├── manipulasi.py      # skenario manipulasi citra dan tanda tangan
│   ├── lingkungan.py      # konfigurasi sistem/pustaka + uji pemanggilan pustaka
│   └── proses.py          # alur penandatanganan/verifikasi + pengukuran waktu
├── templates/             # tampilan HTML (Bootstrap 5)
├── sampel/                # 30 citra sampel (Kecil, Sedang, Besar)
├── uji_fungsional.py      # pengujian fungsional
├── uji_kinerja.py         # pengujian kinerja
└── rekap_hasil.py         # tabel dan grafik hasil pengujian
```

## Lingkungan

Dijalankan di **Ubuntu pada WSL 2**.

| Perangkat lunak | Versi |
|---|---|
| Python | 3.14 |
| Flask / Werkzeug | 3.1.3 / 3.1.9 |
| liboqs / liboqs-python | 0.16.0 / 0.16.0.1 |
| cryptography | 50.0.2 |
| Pillow / NumPy | 12.3.0 / 2.5.4 |
| Bootstrap / Bootstrap Icons (CDN) | 5.3.3 / 1.11.3 |

Versi lengkap ada di `requirements-lock.txt`.

## Menjalankan simulator

```bash
cd ~/simulator-hybrid-pqc          # sesuaikan dengan lokasi folder
source venv-wsl/bin/activate
python app.py                      # mode debug: FLASK_DEBUG=1 python app.py
```

Buka `http://127.0.0.1:5000` di browser (perlu internet untuk Bootstrap).

## Menjalankan pengujian

```bash
python uji_fungsional.py           # 17 kombinasi × 30 citra × 13 kasus
python uji_fungsional.py 3         # uji coba cepat: 3 citra pertama
python uji_kinerja.py 3 2          # uji coba singkat: 3 citra × 2 ulangan
python uji_kinerja.py              # pengujian penuh: 30 citra × 10 ulangan
                                   # (bila terhenti, jalankan perintah yang sama untuk melanjutkan)
python uji_kinerja.py olah         # mengolah data mentah menjadi ringkasan
```

Saat pengukuran kinerja: laptop terhubung ke pengisi daya dan aplikasi lain ditutup.

## Dataset

Chest X-Ray Images (Pneumonia), Kaggle. 30 citra sampel (10 Kecil, 10 Sedang, 10 Besar);
daftarnya ada di `sampel_30.csv`.
