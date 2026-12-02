# Bukti: SLH-DSA SHA2 gagal diverifikasi di Windows, berhasil di WSL 2 (2 Des 2026)

Skrip: cek_slh_windows.py. Lingkungan: Windows 11 (Python 3.12.10) dan WSL 2 Ubuntu (Python 3.14.4),
keduanya liboqs 0.16.0 dan liboqs-python 0.16.0.1.

| Algoritma | Ukuran tanda tangan (byte) | Windows | WSL 2 |
|---|---|---|---|
| ML-DSA-44 / 65 / 87 | 2420 / 3309 / 4627 | Berhasil | Berhasil |
| Falcon-512 / 1024 | 655-657 / 1268-1271 | Berhasil | Berhasil |
| SLH-DSA-SHA2-128f / 192f / 256f | 17088 / 35664 / 49856 | Gagal | Berhasil |
| SLH-DSA-SHA2-128s / 192s / 256s | 7856 / 16224 / 29792 | Gagal | Berhasil |
| SLH-DSA-SHAKE-128f / 192f / 256f | 17088 / 35664 / 49856 | Berhasil | Berhasil |
| SLH-DSA-SHAKE-128s / 192s / 256s | 7856 / 16224 / 29792 | Berhasil | Berhasil |

Gagal = tanda tangan yang sah dinyatakan tidak cocok saat diverifikasi.
