"""Manipulasi untuk skenario pengujian (manipulasi citra dan manipulasi tanda tangan).

Semua parameter dibuat tetap (tidak acak) supaya pengujian bisa diulang dengan hasil yang sama.
Nilai parameter di bawah ini harus sama dengan yang ditulis di Bab III (Tabel 3.16 dan 3.17).

Masukan setiap fungsi: citra bertanda tangan yang dibuka dengan citra.buka_citra() dari berkas JPEG,
beserta paket binernya. Keluaran setiap fungsi: BYTE BERKAS JPEG yang siap diverifikasi.

- Manipulasi PIKSEL (satu piksel, bercak, kecerahan/kontras, cropping), subbab 3.9.2:
  piksel diubah, citra disimpan kembali sebagai berkas JPEG memakai tabel kuantisasi citra asli,
  lalu disisipi kembali paket tanda tangan yang sama. Yang diuji: perubahan isi citra.
- Kompresi ulang JPEG: citra disimpan ulang sebagai JPEG kualitas JPEG_KUALITAS tanpa mengubah
  piksel secara sengaja, lalu paket yang sama disisipkan kembali.
- Manipulasi TANDA TANGAN, subbab 3.9.3: data gambar tidak disentuh; yang diubah hanya segmen
  paket di berkas JPEG (dihapus, diubah, ditukar, diganti, atau ditambah segmen kedua).

Karena hash dihitung dari seluruh byte berkas di luar segmen paket, setiap manipulasi di atas
mengubah hash (manipulasi citra) atau membuat tanda tangan tidak cocok (manipulasi tanda tangan).
"""

import io

import numpy as np
from PIL import Image

from . import citra, hybrid

# ---------- Parameter (tetap) ----------
SATU_PIKSEL_DELTA = 10          # perubahan intensitas 1 piksel (dari 256 tingkat)
ROI_POSISI = (0.30, 0.40)       # posisi kiri-atas ROI relatif terhadap lebar, tinggi (area paru)
ROI_UKURAN = (0.10, 0.10)       # ukuran ROI relatif terhadap lebar, tinggi
ROI_DELTA = 60                  # penambahan intensitas untuk "bercak"
KECERAHAN_DELTA = 20            # penambahan intensitas seluruh citra
POTONG_PIKSEL = 10              # baris/kolom tepi yang dibuang di setiap sisi
JPEG_KUALITAS = 90              # kualitas kompresi ulang JPEG (manipulasi 5)
KUALITAS_CADANGAN = 95          # dipakai bila tabel kuantisasi citra asli tidak tersedia


def _ke_array(img):
    return np.array(img, dtype=np.int32)


def _ke_citra(arr, mode):
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode=mode)


def _simpan_jpeg(img_baru, img_asli, paket):
    """Menyimpan citra hasil manipulasi piksel sebagai berkas JPEG, lalu menyisipkan paket yang sama.

    Tabel kuantisasi citra asli dipakai agar pengaturan kompresinya sama dengan berkas asli,
    sehingga yang berbeda terutama adalah bagian citra yang dimanipulasi.
    """
    buf = io.BytesIO()
    tabel = getattr(img_asli, "quantization", None)
    if tabel:
        img_baru.save(buf, format="JPEG", qtables=tabel)
    else:
        img_baru.save(buf, format="JPEG", quality=KUALITAS_CADANGAN)
    return citra.sisipkan_paket(buf.getvalue(), paket)


# ---------- Manipulasi citra ----------

# Letak sasaran dihitung di fungsi tersendiri supaya halaman Status and Verification bisa
# menandai bagian citra yang sama persis dengan yang diubah oleh fungsi manipulasi.

def titik_satu_piksel(lebar, tinggi):
    """Koordinat (x, y) piksel yang diubah: titik tengah citra."""
    return lebar // 2, tinggi // 2


def kotak_bercak(lebar, tinggi):
    """Kotak (x0, y0, x1, y1) area bercak; x1 dan y1 tidak termasuk (seperti slicing NumPy)."""
    x0, y0 = int(lebar * ROI_POSISI[0]), int(tinggi * ROI_POSISI[1])
    x1 = x0 + max(1, int(lebar * ROI_UKURAN[0]))
    y1 = y0 + max(1, int(tinggi * ROI_UKURAN[1]))
    return x0, y0, x1, y1


def ubah_satu_piksel(img, paket):
    arr = _ke_array(img)
    x, y = titik_satu_piksel(arr.shape[1], arr.shape[0])
    delta = SATU_PIKSEL_DELTA if np.max(arr[y, x]) <= 255 - SATU_PIKSEL_DELTA else -SATU_PIKSEL_DELTA
    arr[y, x] = arr[y, x] + delta
    return _simpan_jpeg(_ke_citra(arr, img.mode), img, paket)


def tambah_bercak(img, paket):
    arr = _ke_array(img)
    x0, y0, x1, y1 = kotak_bercak(arr.shape[1], arr.shape[0])
    arr[y0:y1, x0:x1] = arr[y0:y1, x0:x1] + ROI_DELTA
    return _simpan_jpeg(_ke_citra(arr, img.mode), img, paket)


def ubah_kecerahan_kontras(img, paket):
    arr = _ke_array(img) + KECERAHAN_DELTA
    arr = np.clip(arr, 0, 255)
    lo, hi = arr.min(), arr.max()
    if hi > lo:
        arr = (arr - lo) * 255 // (hi - lo)   # contrast stretching
    return _simpan_jpeg(_ke_citra(arr, img.mode), img, paket)


def potong_tepi(img, paket):
    p = POTONG_PIKSEL
    lebar, tinggi = img.size
    return _simpan_jpeg(img.crop((p, p, lebar - p, tinggi - p)), img, paket)


def kompresi_ulang_jpeg(img, paket):
    """Citra dikompres ulang sebagai JPEG kualitas JPEG_KUALITAS, lalu paket yang sama disisipkan kembali."""
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=JPEG_KUALITAS)
    return citra.sisipkan_paket(buf.getvalue(), paket)


MANIPULASI_CITRA = {
    "Perubahan satu piksel": ubah_satu_piksel,
    "Penambahan objek (bercak) pada area paru": tambah_bercak,
    "Perubahan kecerahan dan kontras": ubah_kecerahan_kontras,
    "Pemotongan (cropping)": potong_tepi,
    "Kompresi ulang JPEG": kompresi_ulang_jpeg,
}


# ---------- Manipulasi tanda tangan ----------

def _ubah_byte(b, posisi=0):
    b = bytearray(b)
    b[posisi % len(b)] ^= 0xFF
    return bytes(b)


def _paket_baru(paket, ubah_ecdsa=False, ubah_pqc=False):
    """Paket yang sama, dengan satu byte di tengah sigma1 dan/atau sigma2 diubah."""
    isi = citra.urai_paket(paket)
    sig_e, sig_p = isi.sig_ecdsa, isi.sig_pqc
    if ubah_ecdsa:
        sig_e = _ubah_byte(sig_e, len(sig_e) // 2)
    if ubah_pqc:
        sig_p = _ubah_byte(sig_p, len(sig_p) // 2)
    return citra.buat_paket(isi.kombinasi, isi.nama_berkas, isi.nilai_hash, sig_e, sig_p)


def hapus_paket(img, paket, **_):
    return citra.simpan_citra(img, None)


def ubah_isi_paket(img, paket, **_):
    return citra.simpan_citra(img, _paket_baru(paket, ubah_ecdsa=True, ubah_pqc=True))


def tukar_paket(img, paket, paket_citra_lain=None, **_):
    return citra.simpan_citra(img, paket_citra_lain)


def rusak_ecdsa_saja(img, paket, **_):
    return citra.simpan_citra(img, _paket_baru(paket, ubah_ecdsa=True))


def rusak_pqc_saja(img, paket, **_):
    return citra.simpan_citra(img, _paket_baru(paket, ubah_pqc=True))


def tambah_paket_kedua(img, paket, **_):
    """Segmen paket kedua berisi salinan paket asli disisipkan ke berkas yang sudah bertanda tangan.

    Kedua paket sah, sehingga tanpa aturan "tepat satu paket" berkas ini akan lolos verifikasi.
    """
    return citra.tambahkan_segmen_paket(citra.simpan_citra(img, paket), paket)


def tandatangani_ulang_kunci_penyerang(img, paket, **_):
    """Penyerang menghitung hash berkas dengan benar, tetapi menandatanganinya dengan kuncinya sendiri."""
    isi = citra.urai_paket(paket)
    kunci_penyerang = hybrid.bangkitkan_kunci(isi.kombinasi)
    nilai_hash = citra.hitung_hash(img)
    sig_e, sig_p = hybrid.tandatangani(nilai_hash, kunci_penyerang)
    return citra.simpan_citra(img, citra.buat_paket(isi.kombinasi, isi.nama_berkas, nilai_hash, sig_e, sig_p))


MANIPULASI_TANDA_TANGAN = {
    "Penghapusan paket": hapus_paket,
    "Perubahan isi paket": ubah_isi_paket,
    "Penukaran paket dari citra lain": tukar_paket,
    "Pemalsuan sebagian (ECDSA dirusak)": rusak_ecdsa_saja,
    "Pemalsuan sebagian (pasca-kuantum dirusak)": rusak_pqc_saja,
    "Penandatanganan ulang dengan kunci penyerang": tandatangani_ulang_kunci_penyerang,
    "Penambahan paket kedua": tambah_paket_kedua,
}