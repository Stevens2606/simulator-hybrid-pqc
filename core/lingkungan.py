"""Mencatat lingkungan tempat sistem dijalankan.

Seluruh sistem dijalankan di Linux, yaitu Ubuntu pada WSL 2, baik untuk server
simulator (app.py) maupun skrip pengujian (uji_fungsional.py, uji_kinerja.py).
Modul ini mencetak tiga baris ringkasan satu kali setiap program dimulai,
sehingga tangkapan layar terminal mana pun sudah memperlihatkan:

    1. sistem operasi: Linux, Ubuntu, WSL 2
    2. versi Python dan pustaka
    3. file liboqs (.so) yang benar-benar dimuat oleh liboqs-python

Pencetakan ini hanya menulis ke stderr dan tidak mengubah hasil proses apa pun.
"""

import os
import platform
import sys
from importlib.metadata import PackageNotFoundError, version

# Penanda agar baris ini tidak tercetak dua kali ketika Flask debug memulai
# ulang proses (proses anak mewarisi environment proses induk).
_PENANDA = "HYBRID_LINGKUNGAN_TERCETAK"


def _versi_paket(nama):
    try:
        return version(nama)
    except PackageNotFoundError:
        return "tidak terpasang"


def _nama_distribusi():
    """Nama distribusi Linux, misalnya Ubuntu 26.04.1 LTS."""
    try:
        with open("/etc/os-release", encoding="utf-8") as f:
            for baris in f:
                if baris.startswith("PRETTY_NAME="):
                    return baris.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    return "-"


def _jenis_lingkungan():
    """Linux biasa, WSL, atau WSL 2."""
    if platform.system() != "Linux":
        return platform.system()
    kernel = platform.release().lower()
    if "wsl2" in kernel:
        return "Linux (WSL 2)"
    if "microsoft" in kernel or os.environ.get("WSL_DISTRO_NAME"):
        return "Linux (WSL)"
    return "Linux"


def lokasi_liboqs():
    """File liboqs (.so) yang dimuat proses ini, dibaca dari /proc/self/maps.

    Linux mencatat setiap pustaka yang dimuat sebuah proses di berkas itu,
    jadi ini bukti langsung bahwa Python memanggil file C milik liboqs.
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


def ringkasan():
    """Daftar baris ringkasan lingkungan. Tidak pernah melempar galat."""
    baris = []
    jenis = _jenis_lingkungan()
    baris.append(
        f"[Lingkungan] {jenis} | {_nama_distribusi()} | kernel {platform.release()}"
    )

    versi_c = "-"
    try:
        import oqs  # memuat liboqs (file .so) ke proses ini

        versi_c = oqs.oqs_version()
    except Exception as galat:  # noqa: BLE001 - ringkasan tidak boleh menghentikan program
        baris.append(f"[Lingkungan] oqs gagal dimuat: {galat}")
    baris.append(
        f"[Lingkungan] Python {platform.python_version()}"
        f" | cryptography {_versi_paket('cryptography')}"
        f" | liboqs-python {_versi_paket('liboqs-python')}"
        f" | liboqs {versi_c}"
    )

    jalur = lokasi_liboqs()
    if jalur:
        baris.append("[Lingkungan] liboqs dimuat dari: " + ", ".join(jalur))
    if not jenis.startswith("Linux"):
        baris.append(
            "[Lingkungan] PERINGATAN: bukan Linux. Seluruh hasil pada laporan "
            "diukur di Linux (Ubuntu pada WSL 2)."
        )
    return baris


def cetak_sekali():
    """Mencetak ringkasan ke stderr satu kali untuk setiap program yang dijalankan."""
    if os.environ.get(_PENANDA):
        return
    os.environ[_PENANDA] = "1"
    try:
        for baris in ringkasan():
            print(baris, file=sys.stderr)
    except Exception:  # noqa: BLE001 - pencatatan tidak boleh mengganggu program
        pass