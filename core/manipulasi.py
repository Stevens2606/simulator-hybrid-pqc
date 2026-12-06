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
SATU_PIKSEL_DELTA = 30          # perubahan intensitas 1 piksel (dari 256 tingkat).
# Semula 10, dinaikkan menjadi 30 (5 Desember 2026): dengan 10, kompresi JPEG menghapus perubahan
# piksel sasaran pada sebagian besar citra sampel, sehingga yang terdeteksi hanyalah penyimpanan
# ulang berkas. Hasil pengecekan ada di cek_satu_piksel.py.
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
    # Pillow menyimpan tabel kuantisasi JPEG asli di atribut `quantization`; dipakai ulang agar pengaturan
    # kompresinya sama dengan berkas asli. Meskipun begitu JPEG bersifat lossy, jadi menyimpan ulang
    # bisa mengubah byte di luar piksel sasaran juga. Itu sebabnya manipulasi citra terdeteksi lewat
    # hash yang berubah (lihat catatan SATU_PIKSEL_DELTA di atas dan cek_satu_piksel.py).
    tabel = getattr(img_asli, "quantization", None)
    if tabel:
        img_baru.save(buf, format="JPEG", qtables=tabel)
    else:
        img_baru.save(buf, format="JPEG", quality=KUALITAS_CADANGAN)
    return citra.sisipkan_paket(buf.getvalue(), paket)


# ---------- Manipulasi citra ----------

# Letak sasaran dihitung di fungsi tersendiri supaya halaman Status and Verification bisa
# menandai bagian citra yang sama persis dengan yang diubah oleh fungsi manipulasi.
#
# Setiap fungsi manipulasi citra menerima parameter tambahan (opsional) supaya pengguna simulator
# bisa mengatur besar gangguan. Bila parameter tidak diisi, dipakai nilai tetap di atas, yaitu
# nilai yang sama dengan pengujian fungsional. uji_fungsional.py SELALU memanggil tanpa parameter.

def titik_satu_piksel(lebar, tinggi, x=None, y=None):
    """Koordinat (x, y) piksel yang diubah: titik tengah citra, kecuali x/y diisi."""
    return (lebar // 2 if x is None else x), (tinggi // 2 if y is None else y)


def kotak_bercak(lebar, tinggi, posisi=ROI_POSISI, ukuran=ROI_UKURAN):
    """Kotak (x0, y0, x1, y1) area bercak; x1 dan y1 tidak termasuk (seperti slicing NumPy).

    posisi dan ukuran relatif terhadap lebar dan tinggi citra (0.30 = 30%). Kotak dipangkas
    supaya tidak keluar dari citra.
    """
    x0, y0 = int(lebar * posisi[0]), int(tinggi * posisi[1])
    x1 = min(lebar, x0 + max(1, int(lebar * ukuran[0])))
    y1 = min(tinggi, y0 + max(1, int(tinggi * ukuran[1])))
    return x0, y0, x1, y1


def ubah_satu_piksel(img, paket, x=None, y=None, delta=SATU_PIKSEL_DELTA):
    """Intensitas satu piksel dinaikkan sebesar delta (diturunkan bila piksel sudah terlalu terang)."""
    arr = _ke_array(img)
    x, y = titik_satu_piksel(arr.shape[1], arr.shape[0], x, y)
    # Bila piksel sudah terlalu terang (nilai + delta melebihi 255), perubahan dibalik menjadi pengurangan.
    delta = delta if np.max(arr[y, x]) <= 255 - delta else -delta
    arr[y, x] = arr[y, x] + delta
    return _simpan_jpeg(_ke_citra(arr, img.mode), img, paket)


def tambah_bercak(img, paket, posisi=ROI_POSISI, ukuran=ROI_UKURAN, delta=ROI_DELTA):
    arr = _ke_array(img)
    x0, y0, x1, y1 = kotak_bercak(arr.shape[1], arr.shape[0], posisi, ukuran)
    arr[y0:y1, x0:x1] = arr[y0:y1, x0:x1] + delta
    return _simpan_jpeg(_ke_citra(arr, img.mode), img, paket)


def ubah_kecerahan_kontras(img, paket, delta=KECERAHAN_DELTA, regangkan=True):
    """Semua piksel ditambah delta; bila regangkan=True, kontras lalu diregangkan ke 0-255."""
    arr = _ke_array(img) + delta
    arr = np.clip(arr, 0, 255)
    lo, hi = arr.min(), arr.max()
    if regangkan and hi > lo:
        arr = (arr - lo) * 255 // (hi - lo)   # contrast stretching
    return _simpan_jpeg(_ke_citra(arr, img.mode), img, paket)


def potong_tepi(img, paket, atas=POTONG_PIKSEL, bawah=POTONG_PIKSEL, kiri=POTONG_PIKSEL, kanan=POTONG_PIKSEL):
    """Membuang sejumlah piksel dari setiap sisi citra."""
    lebar, tinggi = img.size
    return _simpan_jpeg(img.crop((kiri, atas, lebar - kanan, tinggi - bawah)), img, paket)


def kompresi_ulang_jpeg(img, paket, kualitas=JPEG_KUALITAS):
    """Citra dikompres ulang sebagai JPEG dengan kualitas tertentu, lalu paket yang sama disisipkan kembali."""
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=kualitas)
    return citra.sisipkan_paket(buf.getvalue(), paket)


MANIPULASI_CITRA = {
    "Perubahan satu piksel": ubah_satu_piksel,
    "Penambahan objek (bercak) pada area paru": tambah_bercak,
    "Perubahan kecerahan dan kontras": ubah_kecerahan_kontras,
    "Pemotongan (cropping)": potong_tepi,
    "Kompresi ulang JPEG": kompresi_ulang_jpeg,
}


# ---------- Manipulasi tanda tangan ----------

# XOR dengan 0xFF membalik semua bit pada satu byte, jadi byte itu PASTI berubah.
# `posisi % len(b)` menjaga indeks tetap di dalam panjang data.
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
    """Metadata di paket diubah (nama berkas asal diganti), tanda tangan dibiarkan utuh.

    Nama berkas ikut ditandatangani lewat pesan M, sehingga perubahan ini harus terdeteksi.
    (Perusakan tanda tangan sudah diuji pada dua kasus pemalsuan sebagian.)
    """
    isi = citra.urai_paket(paket)
    nama_lain = "diubah_" + (isi.nama_berkas or "citra.jpg")
    return citra.simpan_citra(img, citra.buat_paket(isi.kombinasi, nama_lain, isi.nilai_hash,
                                                    isi.sig_ecdsa, isi.sig_pqc))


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
    pesan = citra.hitung_pesan(isi.kombinasi, isi.nama_berkas, nilai_hash)
    sig_e, sig_p = hybrid.tandatangani(pesan, kunci_penyerang)
    return citra.simpan_citra(img, citra.buat_paket(isi.kombinasi, isi.nama_berkas, nilai_hash, sig_e, sig_p))


# CATATAN SIDANG: jumlah kasus uji per citra = 1 normal + 5 manipulasi citra + 7 manipulasi tanda tangan = 13.
# Total pengujian fungsional = 17 kombinasi x 30 citra x 13 kasus = 6.630.
MANIPULASI_TANDA_TANGAN = {
    "Penghapusan paket": hapus_paket,
    "Perubahan isi paket": ubah_isi_paket,
    "Penukaran paket dari citra lain": tukar_paket,
    "Pemalsuan sebagian (ECDSA dirusak)": rusak_ecdsa_saja,
    "Pemalsuan sebagian (pasca-kuantum dirusak)": rusak_pqc_saja,
    "Penandatanganan ulang dengan kunci penyerang": tandatangani_ulang_kunci_penyerang,
    "Penambahan paket kedua": tambah_paket_kedua,
}


# ---------- Demo simulator: simulasi serangan kuantum ----------
# BUKAN bagian pengujian fungsional (tidak dimasukkan ke MANIPULASI_TANDA_TANGAN), sehingga
# uji_fungsional.py dan angka 6.630 pengujian di Bab IV tidak berubah. Hanya ditampilkan di
# halaman Status and Verification untuk memperagakan peran aturan AND.

SERANGAN_KUANTUM = "Simulasi serangan kuantum (kunci privat ECDSA bocor)"


def serangan_kunci_ecdsa_bocor(img, paket, ecdsa_privat):
    """Penyerang dianggap sudah mendapatkan kunci privat ECDSA milik pengirim.

    Ini meniru hasil algoritma Shor pada komputer kuantum skala besar; di sini kunci asli dari
    sesi simulator diberikan langsung kepada "penyerang". Langkah penyerang:
      1. citra dipalsukan: bercak ditambahkan pada area paru (parameter sama dengan tambah_bercak),
      2. hash citra palsu dihitung dengan benar,
      3. sigma1 ditandatangani dengan kunci privat ECDSA ASLI (curian) -> sigma1 akan cocok,
      4. sigma2 ditandatangani dengan kunci pasca-kuantum milik penyerang sendiri, karena kunci
         privat pasca-kuantum pengirim tidak bisa diturunkan dari kunci publiknya.
    Aturan AND menolak citra ini karena sigma2 tidak cocok dengan kunci publik pengirim.
    """
    isi = citra.urai_paket(paket)
    data_palsu = tambah_bercak(img, None)                 # citra palsu, belum berpaket
    nilai_hash = citra.hitung_hash(citra.buka_citra(data_palsu))
    kunci_penyerang = hybrid.bangkitkan_kunci(isi.kombinasi)
    # Penyerang memakai kunci ECDSA ASLI, jadi sigma1 akan cocok. Sigma2 dibuat dengan kunci PQC milik
    # penyerang sendiri, sehingga TIDAK cocok dengan kunci publik PQC pengirim -> aturan AND menolak.
    kunci_penyerang["ecdsa_privat"] = ecdsa_privat        # kunci ECDSA curian
    kunci_penyerang["ecdsa_publik"] = ecdsa_privat.public_key()
    pesan = citra.hitung_pesan(isi.kombinasi, isi.nama_berkas, nilai_hash)
    sig_e, sig_p = hybrid.tandatangani(pesan, kunci_penyerang)
    paket_palsu = citra.buat_paket(isi.kombinasi, isi.nama_berkas, nilai_hash, sig_e, sig_p)
    return citra.sisipkan_paket(data_palsu, paket_palsu)

