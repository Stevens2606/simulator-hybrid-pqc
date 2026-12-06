# Pengolahan berkas citra: menghitung hash, serta menanam dan membaca paket tanda
# tangan di metadata berkas JPEG.
#
# Citra tetap berformat JPEG dan keluaran simulator hanya SATU berkas. Paket tanda
# tangan berupa STRUKTUR BINER yang ditanam ke byte berkas JPEG asli sebagai satu
# segmen aplikasi APP15. Data gambar tidak didekode dan tidak dikompres ulang.
#
# Hash (sesuai subbab 3.5): SHA-256 atas SELURUH BYTE BERKAS JPEG di luar segmen paket.
#   - saat penandatanganan: hash dihitung dari byte berkas asli (sebelum paket ditanam)
#   - saat verifikasi     : segmen paket dicabut dulu, lalu hash dihitung dari sisanya
# Penanaman dan pencabutan hanya menyelipkan/memotong rentang byte segmen paket, tanpa
# menyusun ulang bagian lain, sehingga cabut_paket(sisipkan_paket(berkas)) == berkas
# persis sama. Karena itu hash saat verifikasi sama dengan hash saat penandatanganan,
# dan perubahan satu byte pun di luar segmen paket (piksel maupun metadata) terdeteksi.
#
# Susunan berkas JPEG bertanda tangan:
#   FFD8 (awal) | segmen APPn bawaan (JFIF/EXIF, bila ada) | segmen APP15 "HybridSignature"
#   | tabel, info ukuran, data gambar (tidak berubah) | FFD9 (akhir)
#
# Isi segmen APP15 (semua bilangan big-endian):
#   "HybridSignature\0"   16 byte, penanda
#   versi                  1 byte  (= 4, VERSI_PAKET)
#   panjang nama           1 byte  | nama kombinasi (UTF-8)
#   panjang nama berkas    2 byte  | nama berkas citra asal (UTF-8)
#   nilai hash SHA-256    32 byte  (panjang tetap)
#   panjang sigma1         2 byte  | tanda tangan ECDSA (DER)
#   panjang sigma2         4 byte  | tanda tangan pasca-kuantum
#
# Berkas yang benar berisi TEPAT SATU segmen HybridSignature. Berkas dengan lebih dari satu
# segmen dinyatakan TIDAK VALID saat verifikasi (Tabel 3.13 kondisi 1), karena segmen paket
# tidak ikut di-hash sehingga segmen tambahan tidak boleh dibiarkan.
#
# Pesan yang ditandatangani (versi paket 4):
#   M = SHA-256( "HybridSignature\0" | versi | panjang+nama kombinasi | panjang+nama berkas | H )
#   dengan H = hash berkas di atas. Dengan begitu nama kombinasi dan nama berkas di dalam paket
#   ikut terlindungi tanda tangan: diubah satu karakter pun, M berubah dan tanda tangan tidak cocok.
# Saat verifikasi, M disusun ulang dari nama di paket dan H' yang DIHITUNG ULANG dari berkas
# (bukan dari hash di paket). Nilai hash di paket juga harus sama dengan H'; bila berbeda,
# citra TIDAK VALID. Jadi semua isi paket ikut diperiksa.
#
# Satu segmen JPEG memuat paling banyak 65.533 byte isi. Paket terbesar (SLH-DSA-256f,
# tanda tangan 49.856 byte) sekitar 50.000 byte, sehingga ke-17 kombinasi muat dalam
# satu segmen dan memakai mekanisme yang sama.

import hashlib
import io
import struct
from collections import namedtuple
from pathlib import Path

from PIL import Image

KUNCI_METADATA = "HybridSignature"
# CATATAN SIDANG: naik dari 3 ke 4 karena nama kombinasi dan nama berkas ikut masuk pesan M.
# urai_paket() menolak versi lain, jadi berkas versi lama dinyatakan paket tidak dikenal.
VERSI_PAKET = 4                                       # 1 = JSON, 2-3 = metadata belum ikut ditandatangani

PENANDA_SEGMEN = 0xEF                                 # APP15 (marker FFEF)
ID_SEGMEN = KUNCI_METADATA.encode("ascii") + b"\x00"  # 16 byte di awal isi segmen
MAKS_ISI_SEGMEN = 65535 - 2                           # 65.533 byte (2 byte dipakai kolom panjang)
MAKS_PAKET = MAKS_ISI_SEGMEN - len(ID_SEGMEN)         # 65.517 byte ruang untuk paket biner
PANJANG_HASH = 32

Paket = namedtuple("Paket", ["kombinasi", "nama_berkas", "nilai_hash", "sig_ecdsa", "sig_pqc"])


# ---------------------------------------------------------------- membuka citra
def buka_citra(sumber):
    """Membuka citra dari path berkas, bytes, atau objek Image, lalu memuat nilai pikselnya.

    Byte berkas aslinya disimpan di atribut `berkas_jpeg`. Hash dan paket selalu diambil dari
    byte berkas ini; objek Image hanya dipakai untuk pratinjau dan untuk membuat manipulasi.
    Bila dibuka dari path, nama berkasnya disimpan di atribut `nama_berkas`.
    """
    if isinstance(sumber, Image.Image):
        return sumber
    nama = ""
    if isinstance(sumber, (bytes, bytearray)):
        data = bytes(sumber)
    else:
        data = Path(sumber).read_bytes()
        nama = Path(sumber).name
    img = Image.open(io.BytesIO(data))
    img.load()
    img.berkas_jpeg = data
    img.nama_berkas = nama
    return img


def _byte_berkas(sumber):
    """Mengambil byte berkas JPEG dari bytes atau dari citra hasil buka_citra()."""
    if isinstance(sumber, (bytes, bytearray)):
        return bytes(sumber)
    data = getattr(sumber, "berkas_jpeg", None)
    if data is None:
        raise ValueError("Citra tidak memiliki byte berkas JPEG; simpan dulu sebagai berkas.")
    return data


# ---------------------------------------------------------------- segmen JPEG
def _pecah_segmen_awal(data):
    """Membaca segmen APPn/COM di bagian depan berkas JPEG.

    Mengembalikan (daftar_segmen, posisi_sisa). Setiap segmen berupa tuple
    (awal, akhir, penanda, isi): awal-akhir adalah rentang byte segmen di dalam berkas.
    posisi_sisa adalah awal segmen pertama yang bukan APPn/COM (mis. tabel kuantisasi).
    """
    if len(data) < 4 or data[:2] != b"\xff\xd8":
        raise ValueError("Bukan berkas JPEG")
    segmen, i = [], 2
    while i + 4 <= len(data):
        if data[i] != 0xFF:
            raise ValueError("Struktur JPEG tidak dikenali")
        awal = i
        while i + 1 < len(data) and data[i + 1] == 0xFF:   # byte pengisi FF yang boleh berulang
            i += 1
        penanda = data[i + 1]
        # Penanda JPEG: E0 sampai EF = segmen APP0-APP15, FE = komentar (COM). Pembacaan berhenti di segmen
        # pertama yang BUKAN keduanya (mis. tabel kuantisasi). Jadi data gambar tidak pernah diurai atau diubah,
        # dan paket selalu ditanam di antara header (JFIF/EXIF) dan tabel kuantisasi.
        if not (0xE0 <= penanda <= 0xEF or penanda == 0xFE):
            return segmen, awal
        # Dua byte setelah penanda = panjang segmen (big-endian, ">H"). Panjang ini sudah mencakup
        # dua byte kolom panjang itu sendiri, makanya akhir segmen = i + 2 + panjang.
        panjang = struct.unpack(">H", data[i + 2:i + 4])[0]
        akhir = i + 2 + panjang
        if panjang < 2 or akhir > len(data):
            raise ValueError("Panjang segmen JPEG tidak valid")
        segmen.append((awal, akhir, penanda, data[i + 4:akhir]))
        i = akhir
    return segmen, i


# Segmen dianggap milik kita bila penandanya APP15 DAN isinya diawali "HybridSignature\0".
# APP15 dipilih supaya tidak bentrok dengan APP0 (JFIF) dan APP1 (EXIF).
def _segmen_kita(penanda, isi):
    return penanda == PENANDA_SEGMEN and isi.startswith(ID_SEGMEN)


def cabut_paket(data_jpeg):
    """Mengembalikan byte berkas JPEG tanpa segmen paket (rentang byte segmen dipotong saja).

    Bagian lain berkas tidak disentuh, sehingga hasilnya sama persis dengan berkas sebelum
    paket ditanam. Berkas tanpa paket dikembalikan apa adanya.
    """
    data = _byte_berkas(data_jpeg)
    segmen, _ = _pecah_segmen_awal(data)
    # CATATAN SIDANG: kunci reversibilitas. Yang dicari hanya rentang byte (awal, akhir) tiap segmen paket.
    # Berkas dipotong DI RENTANG ITU SAJA dan sisanya disambung apa adanya, tanpa disusun ulang.
    # Itu sebabnya cabut_paket(sisipkan_paket(x)) == x dan hash sebelum/sesudah ditanam sama.
    potong = [(a, b) for a, b, p, isi in segmen if _segmen_kita(p, isi)]
    if not potong:
        return data
    hasil, pos = [], 0
    for a, b in potong:
        hasil.append(data[pos:a])
        pos = b
    hasil.append(data[pos:])
    return b"".join(hasil)


# Format satu segmen JPEG: FF EF | panjang 2 byte (= panjang isi + 2) | isi.
def _buat_segmen(isi):
    return b"\xff" + bytes([PENANDA_SEGMEN]) + struct.pack(">H", len(isi) + 2) + isi


def sisipkan_paket(data_jpeg, paket=None):
    """Mengembalikan byte JPEG baru: paket lama dicabut, lalu paket baru (bila ada) ditanam.

    Segmen paket diselipkan tepat setelah segmen APPn bawaan, tanpa mendekode dan tanpa
    mengompres ulang gambar. paket=None berarti hanya mencabut paket.
    """
    dasar = cabut_paket(data_jpeg)
    if paket is None:
        return dasar
    paket = bytes(paket)
    if len(paket) > MAKS_PAKET:
        raise ValueError(f"Paket {len(paket)} byte melebihi kapasitas satu segmen ({MAKS_PAKET} byte)")
    _, posisi = _pecah_segmen_awal(dasar)
    # CATATAN SIDANG: paket diselipkan di `posisi` (setelah JFIF/EXIF, sebelum tabel kuantisasi). Gambar tidak
    # didekode dan tidak dikompres ulang, sehingga data gambar identik byte demi byte dengan aslinya.
    return dasar[:posisi] + _buat_segmen(ID_SEGMEN + paket) + dasar[posisi:]


# ---------------------------------------------------------------- hash
def hitung_hash(sumber):
    """SHA-256 atas seluruh byte berkas JPEG di luar segmen paket (hasilnya 32 byte).

    sumber: bytes berkas JPEG, atau citra hasil buka_citra(). Segmen paket (bila ada)
    dicabut dulu, sehingga hasilnya sama saat penandatanganan dan saat verifikasi.
    """
    # CATATAN SIDANG: inti jaminan integritas. H = SHA-256 atas SELURUH byte berkas, kecuali segmen paket.
    # Saat menandatangani, berkas belum punya paket; saat memverifikasi, paket dicabut dulu.
    # Maka H sama bila berkas tidak berubah. Perubahan SATU byte di mana pun di luar segmen paket
    # (piksel maupun metadata lain) menghasilkan H yang sama sekali berbeda.
    return hashlib.sha256(cabut_paket(_byte_berkas(sumber))).digest()


# ---------------------------------------------------------------- paket biner
def _kepala_paket(kombinasi, nama_berkas):
    """Bagian depan paket: versi, nama kombinasi, nama berkas (dipakai paket DAN pesan M)."""
    nama = kombinasi.encode("utf-8")
    berkas = Path(nama_berkas or "").name.encode("utf-8")
    if len(nama) > 0xFF:
        raise ValueError("Nama kombinasi terlalu panjang")
    if len(berkas) > 0xFFFF:
        raise ValueError("Nama berkas terlalu panjang")
    # Susunan kepala: [versi 1 byte][panjang nama kombinasi 1 byte][nama][panjang nama berkas 2 byte][nama berkas].
    # Bagian ini dipakai SAMA PERSIS di paket dan di pesan M. Path(...).name membuang folder; hanya nama berkas yang dicatat.
    return (struct.pack(">BB", VERSI_PAKET, len(nama)) + nama
            + struct.pack(">H", len(berkas)) + berkas)


def hitung_pesan(kombinasi, nama_berkas, nilai_hash):
    """Pesan M (32 byte) yang ditandatangani ECDSA dan pasca-kuantum.

    M = SHA-256(penanda | versi | nama kombinasi | nama berkas | H). Susunan byte-nya sama
    dengan bagian depan paket, jadi metadata yang tercatat di paket persis yang ditandatangani.
    """
    if len(nilai_hash) != PANJANG_HASH:
        raise ValueError("Nilai hash harus 32 byte")
    # CATATAN SIDANG: mengapa yang ditandatangani M, bukan H langsung? Supaya nama kombinasi dan nama berkas di paket
    # ikut terlindungi: bila salah satunya diubah, M berubah dan tanda tangan tidak cocok.
    # ID_SEGMEN di depan berfungsi sebagai pemisah domain (domain separation), sehingga hash ini tidak
    # bisa tertukar dengan hash SHA-256 untuk keperluan lain.
    return hashlib.sha256(ID_SEGMEN + _kepala_paket(kombinasi, nama_berkas) + bytes(nilai_hash)).digest()


def buat_paket(kombinasi, nama_berkas, nilai_hash, sig_ecdsa, sig_pqc):
    """Menyusun enam data menjadi satu paket biner (bytes)."""
    if len(nilai_hash) != PANJANG_HASH:
        raise ValueError("Nilai hash harus 32 byte")
    if len(sig_ecdsa) > 0xFFFF:
        raise ValueError("Tanda tangan ECDSA terlalu panjang")
    return (_kepala_paket(kombinasi, nama_berkas)
            + bytes(nilai_hash)
            # ">H" = bilangan tanpa tanda 2 byte (sigma1 ECDSA jauh di bawah 65.535 byte);
            # ">I" = 4 byte, karena sigma2 bisa puluhan ribu byte (SLH-DSA-256f: 49.856 byte).
            + struct.pack(">H", len(sig_ecdsa)) + sig_ecdsa
            + struct.pack(">I", len(sig_pqc)) + sig_pqc)


def urai_paket(paket):
    """Memecah paket biner menjadi Paket(kombinasi, nama_berkas, nilai_hash, sig_ecdsa, sig_pqc).

    Melempar ValueError kalau paket rusak, terpotong, atau versinya tidak dikenal
    (dianggap paket tidak lengkap, Tabel 3.13 kondisi 1).
    """
    try:
        versi, n_nama = struct.unpack_from(">BB", paket, 0)
        if versi != VERSI_PAKET:
            raise ValueError(f"Versi paket tidak dikenal: {versi}")
        i = 2
        kombinasi = paket[i:i + n_nama].decode("utf-8")
        i += n_nama
        (n_berkas,) = struct.unpack_from(">H", paket, i)
        i += 2
        nama_berkas = paket[i:i + n_berkas].decode("utf-8")
        i += n_berkas
        nilai_hash = paket[i:i + PANJANG_HASH]
        i += PANJANG_HASH
        (n_e,) = struct.unpack_from(">H", paket, i)
        i += 2
        sig_ecdsa = paket[i:i + n_e]
        i += n_e
        (n_p,) = struct.unpack_from(">I", paket, i)
        i += 4
        sig_pqc = paket[i:i + n_p]
        i += n_p
    except (struct.error, UnicodeDecodeError) as e:
        raise ValueError(f"Paket rusak: {e}") from e
    # Pemeriksaan akhir: semua bagian harus ada, panjang tiap bagian sama dengan kolom panjangnya, dan
    # posisi i harus tepat di ujung paket (tidak ada byte sisa). Gagal -> ValueError -> verifikasi
    # menyatakan TIDAK VALID dengan alasan paket rusak atau tidak lengkap.
    if (not kombinasi or len(nilai_hash) != PANJANG_HASH or n_e == 0 or n_p == 0
            or len(sig_ecdsa) != n_e or len(sig_pqc) != n_p or i != len(paket)):
        raise ValueError("Paket tidak lengkap")
    return Paket(kombinasi, nama_berkas, bytes(nilai_hash), bytes(sig_ecdsa), bytes(sig_pqc))


# ---------------------------------------------------------------- membaca paket
# Mengembalikan SEMUA paket supaya proses.verifikasi_citra bisa mendeteksi paket ganda
# (Tabel 3.13 kondisi 1). Berkas yang bukan JPEG atau rusak dianggap tidak punya paket (daftar kosong).
def baca_semua_paket(sumber):
    """Mengambil isi SEMUA segmen APP15 "HybridSignature" (daftar bytes, urut dari depan).

    Daftar kosong bila tidak ada. Berkas yang benar berisi tepat satu paket.
    sumber: bytes berkas JPEG, atau citra hasil buka_citra().
    """
    try:
        data = _byte_berkas(sumber)
        segmen, _ = _pecah_segmen_awal(data)
    except ValueError:
        return []
    return [bytes(isi[len(ID_SEGMEN):]) for _, _, p, isi in segmen if _segmen_kita(p, isi)]


def baca_paket(sumber):
    """Mengambil paket biner pertama dari segmen APP15 "HybridSignature". None bila tidak ada."""
    daftar = baca_semua_paket(sumber)
    return daftar[0] if daftar else None


def tambahkan_segmen_paket(data_jpeg, paket):
    """KHUSUS PENGUJIAN: menambahkan satu segmen paket lagi tanpa mencabut segmen yang sudah ada.

    Dipakai untuk skenario "Penambahan paket kedua". Simulator sendiri selalu memakai
    sisipkan_paket(), yang menjamin hanya ada satu segmen paket.
    """
    data = _byte_berkas(data_jpeg)
    _, posisi = _pecah_segmen_awal(data)
    return data[:posisi] + _buat_segmen(ID_SEGMEN + bytes(paket)) + data[posisi:]


# ---------------------------------------------------------------- dipakai modul lain
def simpan_citra(sumber, paket=None):
    """Menghasilkan byte berkas JPEG berisi paket (bila ada), dari bytes atau citra hasil buka_citra()."""
    return sisipkan_paket(_byte_berkas(sumber), paket)


def ukuran_tanpa_paket(sumber):
    """Ukuran berkas JPEG (byte) tanpa segmen paket, sebagai pembanding pertambahan ukuran."""
    return len(cabut_paket(_byte_berkas(sumber)))