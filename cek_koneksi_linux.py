"""Bukti bahwa Python di Linux (WSL 2) benar-benar terhubung ke liboqs.

Rantai pemanggilannya:
    ECDSA : kode kita (core/hybrid.py) -> cryptography
    PQC   : kode kita (core/hybrid.py) -> liboqs-python (modul oqs) -> liboqs (file .so, bahasa C)

Cara pakai (terminal WSL 2 Ubuntu, venv aktif, dari folder proyek):
    python cek_koneksi_linux.py            # satu kombinasi dari tiap keluarga algoritma
    python cek_koneksi_linux.py --semua    # seluruh 17 kombinasi (SLH-DSA jenis s agak lama)

Hasilnya bisa ditangkap layar sebagai bukti untuk laporan (Gambar 3.7 dan subbab 4.1).
Kode keluar 0 kalau semua lulus, 1 kalau ada yang gagal.
"""

import hashlib
import os
import platform
import ssl
import sys
from importlib.metadata import PackageNotFoundError, version

GARIS = "=" * 66
ada_gagal = False


def judul(teks):
    print(f"\n{GARIS}\n{teks}\n{GARIS}")


def versi_paket(nama):
    try:
        return version(nama)
    except PackageNotFoundError:
        return "tidak terpasang"


def baca_os_release():
    """Nama distribusi Linux, misalnya Ubuntu 24.04."""
    try:
        with open("/etc/os-release", encoding="utf-8") as f:
            for baris in f:
                if baris.startswith("PRETTY_NAME="):
                    return baris.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    return "-"


def lokasi_liboqs():
    """Mencari file liboqs (.so) yang benar-benar dimuat proses Python ini.

    Linux mencatat semua pustaka yang dimuat di /proc/self/maps, jadi ini
    bukti langsung bahwa Python memanggil file C milik liboqs.
    """
    jalur = []
    try:
        with open("/proc/self/maps", encoding="utf-8") as f:
            for baris in f:
                bagian = baris.split(None, 5)
                if len(bagian) < 6:
                    continue
                path = bagian[5].strip()
                nama = os.path.basename(path).lower()
                if "oqs" in nama and ".so" in nama and path not in jalur:
                    jalur.append(path)
    except OSError:
        pass
    return jalur


# ------------------------------------------------------------ 1. sistem operasi
judul("1. Sistem operasi")
kernel = platform.release()
print("Sistem          :", platform.system())
print("Distribusi      :", baca_os_release())
print("Kernel          :", kernel)
if "wsl2" in kernel.lower():
    print("Lingkungan      : WSL 2 (Linux di dalam Windows)")
elif "microsoft" in kernel.lower() or os.environ.get("WSL_DISTRO_NAME"):
    print("Lingkungan      : WSL (cek apakah ini WSL 2)")
else:
    print("Lingkungan      : bukan WSL (Linux biasa)")

if platform.system() != "Linux":
    print("\nGAGAL: ini bukan Linux. Seluruh sistem harus dijalankan di Linux (WSL 2 Ubuntu).")
    sys.exit(1)

# ------------------------------------------------------------ 2. memuat liboqs
judul("2. Python memuat liboqs lewat liboqs-python")
try:
    import oqs
except Exception as e:  # liboqs tidak ditemukan atau gagal dimuat
    print("GAGAL: modul oqs (liboqs-python) tidak bisa dimuat.")
    print("Penyebab:", type(e).__name__, e)
    sys.exit(1)

print("Python          :", platform.python_version())
print("liboqs-python   :", versi_paket("liboqs-python"))
print("  modul Python  :", getattr(oqs, "__file__", "-"))
print("liboqs (C)      :", oqs.oqs_version())
jalur = lokasi_liboqs()
if jalur:
    for p in jalur:
        print("  file C dimuat :", p)
else:
    print("  file C dimuat : tidak terlihat di /proc/self/maps (catatan saja, bukan kegagalan)")
print("cryptography    :", versi_paket("cryptography"))
print("OpenSSL         :", ssl.OPENSSL_VERSION)

# ------------------------------------------------------------ 3. mekanisme PQC
judul("3. Algoritma pasca-kuantum yang tersedia di liboqs")
from core.kombinasi import KOMBINASI  # noqa: E402

aktif = set(oqs.get_enabled_sig_mechanisms())
tersedia = 0
for kode, data in KOMBINASI.items():
    ada = data["pqc"] in aktif
    tersedia += ada
    print(f"  {'ADA  ' if ada else 'TIDAK'}  {data['pqc']:<28s} <- {kode}")
print(f"\nMekanisme tersedia: {tersedia} dari {len(KOMBINASI)} kombinasi")
if tersedia != len(KOMBINASI):
    ada_gagal = True

# ------------------------------------------------------------ 4. panggilan nyata
judul("4. Panggilan nyata: kunci -> tanda tangan -> verifikasi")
from core import hybrid  # noqa: E402

if "--semua" in sys.argv[1:]:
    daftar = list(KOMBINASI)
else:
    # satu wakil per keluarga; SLH-DSA SHA2 dipilih karena di Windows gagal diverifikasi
    daftar = [k for k in ("ECDSA-P256+ML-DSA-44", "ECDSA-P256+Falcon-512",
                          "ECDSA-P256+SLH-DSA-SHA2-128f") if k in KOMBINASI]

hash_asli = hashlib.sha256(b"contoh data citra medis").digest()
hash_ubah = bytes([hash_asli[0] ^ 1]) + hash_asli[1:]   # satu bit berbeda

for kode in daftar:
    print(f"\n{kode}")
    if KOMBINASI[kode]["pqc"] not in aktif:
        print("  GAGAL: algoritma tidak tersedia di liboqs ini")
        ada_gagal = True
        continue
    w_kunci, w_ttd, w_ver = {}, {}, {}
    try:
        kunci = hybrid.bangkitkan_kunci(kode, w_kunci)
        sig_ecdsa, sig_pqc = hybrid.tandatangani(hash_asli, kunci, w_ttd)
        publik = hybrid.kunci_publik_dari(kunci)
        asli = hybrid.verifikasi(hash_asli, sig_ecdsa, sig_pqc, publik, w_ver)
        ubah = hybrid.verifikasi(hash_ubah, sig_ecdsa, sig_pqc, publik)
    except Exception as e:
        print("  GAGAL:", type(e).__name__, e)
        ada_gagal = True
        continue

    lulus = asli["valid"] and not ubah["valid"]
    print(f"  tanda tangan ECDSA (sigma 1) : {len(sig_ecdsa)} byte")
    print(f"  tanda tangan PQC   (sigma 2) : {len(sig_pqc)} byte")
    print(f"  hash asli    -> ECDSA={asli['ecdsa']}  PQC={asli['pqc']}  =>  "
          f"{'VALID' if asli['valid'] else 'INVALID'}")
    print(f"  hash diubah  -> ECDSA={ubah['ecdsa']}  PQC={ubah['pqc']}  =>  "
          f"{'VALID' if ubah['valid'] else 'INVALID'}")
    print(f"  waktu PQC (ms): keygen {w_kunci['keygen_pqc_ms']:.3f} | "
          f"tanda tangan {w_ttd['ttd_pqc_ms']:.3f} | verifikasi {w_ver['verifikasi_pqc_ms']:.3f}")
    print("  hasil        :", "LULUS" if lulus else "GAGAL")
    if not lulus:
        ada_gagal = True

# ------------------------------------------------------------ ringkasan
judul("Ringkasan")
if ada_gagal:
    print("ADA YANG GAGAL. Periksa baris bertanda GAGAL atau TIDAK di atas.")
    sys.exit(1)
print("SEMUA LULUS: Python di Linux terhubung ke liboqs dan seluruh pemanggilan berjalan benar.")