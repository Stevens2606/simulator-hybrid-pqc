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

def ubah_satu_piksel(img, paket):
    arr = _ke_array(img)
    y, x = arr.shape[0] // 2, arr.shape[1] // 2
    delta = SATU_PIKSEL_DELTA if np.max(arr[y, x]) <= 255 - SATU_PIKSEL_DELTA else -SATU_PIKSEL_DELTA
    arr[y, x] = arr[y, x] + delta
    return _simpan_jpeg(_ke_citra(arr, img.mode), img, paket)


def tambah_bercak(img, paket):
    arr = _ke_array(img)
    t, l = arr.shape[0], arr.shape[1]
    y0, x0 = int(t * ROI_POSISI[1]), int(l * ROI_POSISI[0])
    y1, x1 = y0 + max(1, int(t * ROI_UKURAN[1])), x0 + max(1, int(l * ROI_UKURAN[0]))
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


# ---------- Uraian manipulasi (untuk keterangan di halaman Status and Verification) ----------
# Hanya menjelaskan APA yang dilakukan setiap manipulasi, memakai parameter yang sama dengan fungsi
# di atas. Tidak dipakai oleh pengujian dan tidak memengaruhi hasil verifikasi.

_SIMPAN_ULANG = ("Then the image was saved again as JPEG with the original quantization tables "
                 "and the same signature package was put back.")


def _nilai_kecerahan_kontras(piksel):
    """(terendah, tertinggi) setelah ditambah KECERAHAN_DELTA, sama seperti ubah_kecerahan_kontras()."""
    arr = np.clip(np.asarray(piksel, dtype=np.int32) + KECERAHAN_DELTA, 0, 255)
    return int(arr.min()), int(arr.max())


def uraikan(jenis, lebar, tinggi, piksel=None):
    """Penjelasan satu manipulasi dalam kalimat biasa (Bahasa Inggris, sesuai antarmuka).

    piksel : nilai intensitas citra pengirim (array tinggi x lebar), opsional. Bila diberikan,
             kalimat memuat nilai piksel sebelum dan sesudah diubah.
    Mengembalikan dict: teks (kalimat), titik (x, y) yang diubah atau None,
    area (x0, y0, x1, y1) yang diubah atau None (x1, y1 tidak termasuk).
    """
    if jenis in (None, "", "tanpa"):
        return {"teks": "Nothing was changed in transit.", "titik": None, "area": None}

    if jenis == "Perubahan satu piksel":
        x, y = lebar // 2, tinggi // 2
        if piksel is not None:
            lama = int(piksel[y, x])
            delta = SATU_PIKSEL_DELTA if lama <= 255 - SATU_PIKSEL_DELTA else -SATU_PIKSEL_DELTA
            nilai = f"from {lama} to {lama + delta} ({delta:+d} intensity levels out of 256)"
        else:
            nilai = f"by {SATU_PIKSEL_DELTA} intensity levels out of 256"
        return {"teks": (f"One pixel was changed: the pixel at the centre of the image (x = {x}, y = {y}) "
                         f"was changed {nilai}. {_SIMPAN_ULANG} Saving as JPEG spreads this small change "
                         f"to nearby pixels and causes tiny rounding changes elsewhere, so the value of "
                         f"that exact pixel may end up almost the same."),
                "titik": (x, y), "area": None}

    if jenis == "Penambahan objek (bercak) pada area paru":
        x0, y0 = int(lebar * ROI_POSISI[0]), int(tinggi * ROI_POSISI[1])
        w, h = max(1, int(lebar * ROI_UKURAN[0])), max(1, int(tinggi * ROI_UKURAN[1]))
        x1, y1 = x0 + w, y0 + h
        return {"teks": (f"A bright patch was added in the lung area: a rectangle of {w} \u00d7 {h} pixels "
                         f"({ROI_UKURAN[0]:.0%} of the image width and height) with its top-left corner at "
                         f"x = {x0}, y = {y0} ({ROI_POSISI[0]:.0%} from the left edge, "
                         f"{ROI_POSISI[1]:.0%} from the top edge), covering x {x0}\u2013{x1 - 1} and "
                         f"y {y0}\u2013{y1 - 1}. Every pixel in it was made {ROI_DELTA} levels brighter "
                         f"(values above 255 are kept at 255). {_SIMPAN_ULANG}"),
                "titik": None, "area": (x0, y0, x1, y1)}

    if jenis == "Perubahan kecerahan dan kontras":
        teks = (f"Brightness and contrast were changed in two steps: (1) all pixels were made "
                f"{KECERAHAN_DELTA} levels brighter (values above 255 are kept at 255); "
                f"(2) the contrast was stretched so that the darkest value becomes 0 and the brightest "
                f"value becomes 255.")
        if piksel is not None:
            lo, hi = _nilai_kecerahan_kontras(piksel)
            teks += (f" For this image, after step 1 the values ranged from {lo} to {hi}, and step 2 "
                     f"stretched this range back to 0\u2013255, so the net change of each pixel is "
                     f"smaller than {KECERAHAN_DELTA} levels.")
        return {"teks": f"{teks} {_SIMPAN_ULANG}", "titik": None, "area": None}

    if jenis == "Pemotongan (cropping)":
        p = POTONG_PIKSEL
        return {"teks": (f"The image was cropped: {p} pixels were removed from each of the four edges "
                         f"(top, bottom, left, and right), so the image size becomes "
                         f"{lebar - 2 * p} \u00d7 {tinggi - 2 * p} pixels. {_SIMPAN_ULANG}"),
                "titik": None, "area": None}

    if jenis == "Kompresi ulang JPEG":
        return {"teks": (f"The image was saved again as a new JPEG file with quality {JPEG_KUALITAS} "
                         f"(q{JPEG_KUALITAS}) instead of the original quantization tables, without changing "
                         f"any pixel on purpose. Then the same signature package was put back."),
                "titik": None, "area": None}

    teks = {
        "Penghapusan paket": "The signature package was removed from the file. The image was not changed.",
        "Perubahan isi paket": ("One byte in the middle of \u03c3\u2081 (ECDSA) and one byte in the middle "
                                "of \u03c3\u2082 (post-quantum) were changed. The image was not changed."),
        "Penukaran paket dari citra lain": ("The signature package was replaced with the package of another "
                                            "image signed with the same combination. The image was not changed."),
        "Pemalsuan sebagian (ECDSA dirusak)": ("One byte in the middle of \u03c3\u2081 (ECDSA) was changed; "
                                               "\u03c3\u2082 was left as it is. The image was not changed."),
        "Pemalsuan sebagian (pasca-kuantum dirusak)": ("One byte in the middle of \u03c3\u2082 (post-quantum) "
                                                       "was changed; \u03c3\u2081 was left as it is. "
                                                       "The image was not changed."),
        "Penandatanganan ulang dengan kunci penyerang": ("An attacker computed the correct hash of the file and "
                                                         "signed it again with the attacker's own keys. "
                                                         "The image was not changed."),
        "Penambahan paket kedua": ("A second copy of the signature package was added to the file. "
                                   "The image was not changed."),
    }
    if jenis in teks:
        return {"teks": teks[jenis], "titik": None, "area": None}
    raise ValueError(f"Jenis manipulasi tidak dikenal: {jenis}")