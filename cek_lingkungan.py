"""Mencatat spesifikasi perangkat dan versi pustaka untuk subbab 3.4.3.

Cara pakai (di WSL, venv-wsl aktif, dari folder simulator-hybrid-pqc):
    python cek_lingkungan.py
"""

import platform  # info sistem
import ssl  # info OpenSSL
import subprocess  # menjalankan perintah
from importlib.metadata import PackageNotFoundError, version  # versi pustaka

import oqs  # liboqs
import psutil  # info perangkat


def baca(path, kunci):  # membaca satu info dari berkas sistem
    try:  # coba
        with open(path) as f:  # buka
            for baris in f:  # tiap baris
                if baris.startswith(kunci):  # baris yang dicari?
                    return baris.split(":", 1)[1].strip()  # ambil nilainya
    except OSError:  # berkas tidak bisa dibuka
        pass  # abaikan
    return "-"  # tanda strip


def jalankan(perintah):  # menjalankan perintah terminal
    try:  # coba
        return subprocess.run(perintah, capture_output=True, text=True, check=True).stdout.strip()  # ambil keluarannya
    except Exception:  # gagal
        return "-"  # tanda strip


print("=== Perangkat keras (yang terlihat dari WSL) ===")  # judul
print("Prosesor        :", baca("/proc/cpuinfo", "model name"))  # nama prosesor
print("Inti fisik      :", psutil.cpu_count(logical=False))  # jumlah inti
print("Thread (logis)  :", psutil.cpu_count(logical=True))  # jumlah thread
print(f"RAM untuk WSL   : {psutil.virtual_memory().total / 1024**3:.2f} GB")  # besar RAM

print("\n=== Sistem operasi ===")  # judul
print("Ubuntu (WSL2)   :", jalankan(["lsb_release", "-ds"]))  # versi Ubuntu
print("Kernel          :", platform.release())  # versi kernel

print("\n=== Bahasa dan kompiler ===")  # judul
print("Python          :", platform.python_version())  # versi Python
print("GCC             :", jalankan(["gcc", "-dumpfullversion"]))  # versi GCC
print("OpenSSL         :", ssl.OPENSSL_VERSION)  # versi OpenSSL

print("\n=== Pustaka ===")  # judul
print("liboqs (C)      :", oqs.oqs_version())  # versi liboqs
for paket in ["liboqs-python", "cryptography", "Flask", "Pillow", "numpy", "psutil", "matplotlib"]:  # pustaka lain
    try:  # coba
        print(f"{paket:16s}:", version(paket))  # tampilkan versi
    except PackageNotFoundError:  # tidak ada
        print(f"{paket:16s}: tidak terpasang")  # beri tahu