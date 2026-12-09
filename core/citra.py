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

import hashlib  # untuk menghitung SHA-256
import io  # memperlakukan bytes di memori seperti berkas
import struct  # mengubah angka menjadi byte dan sebaliknya
from collections import namedtuple  # tuple yang tiap bagiannya punya nama
from pathlib import Path  # mengolah path berkas

from PIL import Image  # Pillow, untuk membuka gambar

KUNCI_METADATA = "HybridSignature"  # teks penanda segmen kita
# Versi 4: nama kombinasi dan nama berkas ikut masuk ke pesan M.
# urai_paket() menolak versi lain.
VERSI_PAKET = 4                                       # 1 = JSON, 2-3 = metadata belum ikut ditandatangani

PENANDA_SEGMEN = 0xEF                                 # APP15 (marker FFEF)
ID_SEGMEN = KUNCI_METADATA.encode("ascii") + b"\x00"  # 16 byte di awal isi segmen
MAKS_ISI_SEGMEN = 65535 - 2                           # 65.533 byte (2 byte dipakai kolom panjang)
MAKS_PAKET = MAKS_ISI_SEGMEN - len(ID_SEGMEN)         # 65.517 byte ruang untuk paket biner
PANJANG_HASH = 32  # panjang hasil SHA-256

Paket = namedtuple("Paket", ["kombinasi", "nama_berkas", "nilai_hash", "sig_ecdsa", "sig_pqc"])  # bentuk data paket yang sudah diurai


# ---------------------------------------------------------------- membuka citra
def buka_citra(sumber):  # sumber: path, bytes, atau objek citra
    """Membuka citra dari path berkas, bytes, atau objek Image, lalu memuat nilai pikselnya.

    Byte berkas aslinya disimpan di atribut `berkas_jpeg`. Hash dan paket selalu diambil dari
    byte berkas ini; objek Image hanya dipakai untuk pratinjau dan untuk membuat manipulasi.
    Bila dibuka dari path, nama berkasnya disimpan di atribut `nama_berkas`.
    """
    if isinstance(sumber, Image.Image):  # sudah berupa citra?
        return sumber  # langsung dikembalikan
    nama = ""  # nama berkas awalnya kosong
    if isinstance(sumber, (bytes, bytearray)):  # masukannya bytes?
        data = bytes(sumber)  # dipakai apa adanya
    else:  # kalau tidak, dianggap path
        data = Path(sumber).read_bytes()  # baca seluruh byte berkas
        nama = Path(sumber).name  # ambil nama berkasnya saja
    # Ekstensi .jpg bisa dipalsukan (mis. PNG yang diganti namanya). Pillow tetap bisa membuka
    # berkas seperti itu, tetapi hash dan paket hanya bekerja pada JPEG, jadi isi berkas diperiksa
    # di sini: JPEG selalu diawali penanda SOI (FF D8).
    if data[:2] != b"\xff\xd8":  # bukan diawali FF D8?
        raise ValueError("Bukan berkas JPEG")  # tolak sebelum dibuka Pillow
    img = Image.open(io.BytesIO(data))  # buka gambar dari byte
    img.load()  # muat piksel sekarang juga
    img.berkas_jpeg = data  # simpan byte asli, dipakai untuk hash
    img.nama_berkas = nama  # simpan nama berkas
    return img  # kembalikan citra


def _byte_berkas(sumber):  # ambil byte JPEG dari berbagai bentuk masukan
    """Mengambil byte berkas JPEG dari bytes atau dari citra hasil buka_citra()."""
    if isinstance(sumber, (bytes, bytearray)):  # sudah bytes?
        return bytes(sumber)  # kembalikan apa adanya
    data = getattr(sumber, "berkas_jpeg", None)  # ambil byte asli yang disimpan buka_citra
    if data is None:  # kalau tidak ada
        raise ValueError("Citra tidak memiliki byte berkas JPEG; simpan dulu sebagai berkas.")  # hentikan dengan pesan galat
    return data  # kembalikan byte


# ---------------------------------------------------------------- segmen JPEG
def _pecah_segmen_awal(data):  # menelusuri segmen di bagian depan JPEG
    """Membaca segmen APPn/COM di bagian depan berkas JPEG.

    Mengembalikan (daftar_segmen, posisi_sisa). Setiap segmen berupa tuple
    (awal, akhir, penanda, isi): awal-akhir adalah rentang byte segmen di dalam berkas.
    posisi_sisa adalah awal segmen pertama yang bukan APPn/COM (mis. tabel kuantisasi).
    """
    if len(data) < 4 or data[:2] != b"\xff\xd8":  # JPEG harus diawali FFD8
        raise ValueError("Bukan berkas JPEG")  # tolak kalau bukan JPEG
    segmen, i = [], 2  # daftar segmen kosong, mulai setelah FFD8
    while i + 4 <= len(data):  # selama masih cukup untuk satu segmen
        if data[i] != 0xFF:  # setiap segmen harus diawali FF
            raise ValueError("Struktur JPEG tidak dikenali")  # tolak kalau tidak
        awal = i  # catat awal segmen
        while i + 1 < len(data) and data[i + 1] == 0xFF:   # byte pengisi FF yang boleh berulang
            i += 1  # maju satu byte
        penanda = data[i + 1]  # byte setelah FF = jenis segmen
        # Penanda JPEG: E0 sampai EF = segmen APP0-APP15, FE = komentar (COM). Pembacaan berhenti di segmen
        # pertama yang BUKAN keduanya (mis. tabel kuantisasi). Jadi data gambar tidak pernah diurai atau diubah,
        # dan paket selalu ditanam di antara header (JFIF/EXIF) dan tabel kuantisasi.
        if not (0xE0 <= penanda <= 0xEF or penanda == 0xFE):  # bukan APPn dan bukan komentar?
            return segmen, awal  # berhenti, kembalikan hasil dan posisinya
        # Dua byte setelah penanda = panjang segmen (big-endian, ">H"). Panjang ini sudah mencakup
        # dua byte kolom panjang itu sendiri, makanya akhir segmen = i + 2 + panjang.
        panjang = struct.unpack(">H", data[i + 2:i + 4])[0]  # baca panjang segmen
        akhir = i + 2 + panjang  # hitung posisi akhir segmen
        if panjang < 2 or akhir > len(data):  # panjang tidak masuk akal?
            raise ValueError("Panjang segmen JPEG tidak valid")  # tolak berkasnya
        segmen.append((awal, akhir, penanda, data[i + 4:akhir]))  # catat segmen dan isinya
        i = akhir  # lanjut ke segmen berikutnya
    return segmen, i  # kalau data habis


# Segmen dianggap milik kita bila penandanya APP15 DAN isinya diawali "HybridSignature\0".
# APP15 dipilih supaya tidak bentrok dengan APP0 (JFIF) dan APP1 (EXIF).
def _segmen_kita(penanda, isi):  # apakah segmen ini paket kita?
    return penanda == PENANDA_SEGMEN and isi.startswith(ID_SEGMEN)  # harus APP15 DAN diawali teks penanda


def cabut_paket(data_jpeg):  # membuang segmen paket dari berkas
    """Mengembalikan byte berkas JPEG tanpa segmen paket (rentang byte segmen dipotong saja).

    Bagian lain berkas tidak disentuh, sehingga hasilnya sama persis dengan berkas sebelum
    paket ditanam. Berkas tanpa paket dikembalikan apa adanya.
    """
    data = _byte_berkas(data_jpeg)  # ambil byte berkas
    segmen, _ = _pecah_segmen_awal(data)  # telusuri segmen depan
    # Hanya rentang byte segmen paket yang dipotong; sisanya disambung apa adanya,
    # sehingga cabut_paket(sisipkan_paket(x)) == x.
    potong = [(a, b) for a, b, p, isi in segmen if _segmen_kita(p, isi)]  # catat rentang segmen paket
    if not potong:  # tidak ada paket?
        return data  # berkas dikembalikan utuh
    hasil, pos = [], 0  # potongan hasil dan posisi baca
    for a, b in potong:  # untuk setiap segmen paket
        hasil.append(data[pos:a])  # ambil byte sebelum segmen itu
        pos = b  # lompati segmen paket
    hasil.append(data[pos:])  # ambil sisa berkas
    return b"".join(hasil)  # sambung semua potongan


# Format satu segmen JPEG: FF EF | panjang 2 byte (= panjang isi + 2) | isi.
def _buat_segmen(isi):  # membungkus isi menjadi segmen APP15
    return b"\xff" + bytes([PENANDA_SEGMEN]) + struct.pack(">H", len(isi) + 2) + isi  # FF EF + panjang + isi


def sisipkan_paket(data_jpeg, paket=None):  # menanam paket ke JPEG
    """Mengembalikan byte JPEG baru: paket lama dicabut, lalu paket baru (bila ada) ditanam.

    Segmen paket diselipkan tepat setelah segmen APPn bawaan, tanpa mendekode dan tanpa
    mengompres ulang gambar. paket=None berarti hanya mencabut paket.
    """
    dasar = cabut_paket(data_jpeg)  # buang paket lama dulu
    if paket is None:  # tidak ada paket baru?
        return dasar  # kembalikan berkas bersih
    paket = bytes(paket)  # pastikan bertipe bytes
    if len(paket) > MAKS_PAKET:  # paket terlalu besar?
        raise ValueError(f"Paket {len(paket)} byte melebihi kapasitas satu segmen ({MAKS_PAKET} byte)")  # tolak
    _, posisi = _pecah_segmen_awal(dasar)  # cari tempat penyisipan
    # Paket diselipkan setelah JFIF/EXIF. Gambar tidak didekode dan tidak dikompres ulang.
    return dasar[:posisi] + _buat_segmen(ID_SEGMEN + paket) + dasar[posisi:]  # bagian depan + segmen paket + sisanya


# ---------------------------------------------------------------- hash
def hitung_hash(sumber):  # menghitung H
    """SHA-256 atas seluruh byte berkas JPEG di luar segmen paket (hasilnya 32 byte).

    sumber: bytes berkas JPEG, atau citra hasil buka_citra(). Segmen paket (bila ada)
    dicabut dulu, sehingga hasilnya sama saat penandatanganan dan saat verifikasi.
    """
    # H = SHA-256 atas seluruh byte berkas kecuali segmen paket.
    # Perubahan satu byte saja di luar paket membuat H berbeda.
    return hashlib.sha256(cabut_paket(_byte_berkas(sumber))).digest()  # SHA-256 atas berkas tanpa paket


# ---------------------------------------------------------------- paket biner
def _kepala_paket(kombinasi, nama_berkas):  # menyusun bagian depan paket
    """Bagian depan paket: versi, nama kombinasi, nama berkas (dipakai paket DAN pesan M)."""
    nama = kombinasi.encode("utf-8")  # nama kombinasi ke byte
    berkas = Path(nama_berkas or "").name.encode("utf-8")  # nama berkas tanpa folder, ke byte
    if len(nama) > 0xFF:  # panjangnya harus muat di 1 byte
        raise ValueError("Nama kombinasi terlalu panjang")  # tolak
    if len(berkas) > 0xFFFF:  # harus muat di 2 byte
        raise ValueError("Nama berkas terlalu panjang")  # tolak
    # Susunan kepala: [versi 1 byte][panjang nama kombinasi 1 byte][nama][panjang nama berkas 2 byte][nama berkas].
    # Bagian ini dipakai SAMA PERSIS di paket dan di pesan M. Path(...).name membuang folder; hanya nama berkas yang dicatat.
    return (struct.pack(">BB", VERSI_PAKET, len(nama)) + nama  # versi, panjang nama, nama
            + struct.pack(">H", len(berkas)) + berkas)  # panjang nama berkas, nama berkas


def hitung_pesan(kombinasi, nama_berkas, nilai_hash):  # menyusun pesan M
    """Pesan M (32 byte) yang ditandatangani ECDSA dan pasca-kuantum.

    M = SHA-256(penanda | versi | nama kombinasi | nama berkas | H). Susunan byte-nya sama
    dengan bagian depan paket, jadi metadata yang tercatat di paket persis yang ditandatangani.
    """
    if len(nilai_hash) != PANJANG_HASH:  # H harus 32 byte
        raise ValueError("Nilai hash harus 32 byte")  # tolak kalau bukan
    # Yang ditandatangani M, bukan H, supaya nama kombinasi dan nama berkas ikut terlindungi.
    # ID_SEGMEN di depan berfungsi sebagai pemisah domain (domain separation).
    return hashlib.sha256(ID_SEGMEN + _kepala_paket(kombinasi, nama_berkas) + bytes(nilai_hash)).digest()  # M = SHA-256(penanda + kepala paket + H)


def buat_paket(kombinasi, nama_berkas, nilai_hash, sig_ecdsa, sig_pqc):  # menyusun paket biner
    """Menyusun enam data menjadi satu paket biner (bytes)."""
    if len(nilai_hash) != PANJANG_HASH:  # H harus 32 byte
        raise ValueError("Nilai hash harus 32 byte")  # tolak
    if len(sig_ecdsa) > 0xFFFF:  # sigma1 harus muat di 2 byte
        raise ValueError("Tanda tangan ECDSA terlalu panjang")  # tolak
    return (_kepala_paket(kombinasi, nama_berkas)  # kepala paket
            + bytes(nilai_hash)  # nilai hash H
            # ">H" = bilangan tanpa tanda 2 byte (sigma1 ECDSA jauh di bawah 65.535 byte);
            # ">I" = 4 byte, karena sigma2 bisa puluhan ribu byte (SLH-DSA-256f: 49.856 byte).
            + struct.pack(">H", len(sig_ecdsa)) + sig_ecdsa  # panjang sigma1 lalu isinya
            + struct.pack(">I", len(sig_pqc)) + sig_pqc)  # panjang sigma2 lalu isinya


def urai_paket(paket):  # kebalikan dari buat_paket
    """Memecah paket biner menjadi Paket(kombinasi, nama_berkas, nilai_hash, sig_ecdsa, sig_pqc).

    Melempar ValueError kalau paket rusak, terpotong, atau versinya tidak dikenal
    (dianggap paket tidak lengkap, Tabel 3.13 kondisi 1).
    """
    try:  # coba urai, bisa gagal
        versi, n_nama = struct.unpack_from(">BB", paket, 0)  # baca versi dan panjang nama
        if versi != VERSI_PAKET:  # versinya bukan 4?
            raise ValueError(f"Versi paket tidak dikenal: {versi}")  # tolak
        i = 2  # i = posisi baca sekarang
        kombinasi = paket[i:i + n_nama].decode("utf-8")  # ambil nama kombinasi
        i += n_nama  # geser posisi
        (n_berkas,) = struct.unpack_from(">H", paket, i)  # baca panjang nama berkas
        i += 2  # geser 2 byte
        nama_berkas = paket[i:i + n_berkas].decode("utf-8")  # ambil nama berkas
        i += n_berkas  # geser posisi
        nilai_hash = paket[i:i + PANJANG_HASH]  # ambil hash 32 byte
        i += PANJANG_HASH  # geser posisi
        (n_e,) = struct.unpack_from(">H", paket, i)  # baca panjang sigma1
        i += 2  # geser 2 byte
        sig_ecdsa = paket[i:i + n_e]  # ambil sigma1
        i += n_e  # geser posisi
        (n_p,) = struct.unpack_from(">I", paket, i)  # baca panjang sigma2
        i += 4  # geser 4 byte
        sig_pqc = paket[i:i + n_p]  # ambil sigma2
        i += n_p  # geser posisi
    except (struct.error, UnicodeDecodeError) as e:  # byte kurang atau teks tidak terbaca
        raise ValueError(f"Paket rusak: {e}") from e  # jadikan galat "paket rusak"
    # Pemeriksaan akhir: semua bagian harus ada, panjang tiap bagian sama dengan kolom panjangnya, dan
    # posisi i harus tepat di ujung paket (tidak ada byte sisa). Gagal -> ValueError -> verifikasi
    # menyatakan TIDAK VALID dengan alasan paket rusak atau tidak lengkap.
    if (not kombinasi or len(nilai_hash) != PANJANG_HASH or n_e == 0 or n_p == 0  # ada bagian kosong atau hash tidak 32 byte?
            or len(sig_ecdsa) != n_e or len(sig_pqc) != n_p or i != len(paket)):  # panjang tidak cocok atau ada byte sisa?
        raise ValueError("Paket tidak lengkap")  # tolak paket
    return Paket(kombinasi, nama_berkas, bytes(nilai_hash), bytes(sig_ecdsa), bytes(sig_pqc))  # kembalikan isi paket


# ---------------------------------------------------------------- membaca paket
# Mengembalikan SEMUA paket supaya proses.verifikasi_citra bisa mendeteksi paket ganda
# (Tabel 3.13 kondisi 1). Berkas yang bukan JPEG atau rusak dianggap tidak punya paket (daftar kosong).
def baca_semua_paket(sumber):  # mengambil semua paket dalam berkas
    """Mengambil isi SEMUA segmen APP15 "HybridSignature" (daftar bytes, urut dari depan).

    Daftar kosong bila tidak ada. Berkas yang benar berisi tepat satu paket.
    sumber: bytes berkas JPEG, atau citra hasil buka_citra().
    """
    try:  # coba baca
        data = _byte_berkas(sumber)  # ambil byte
        segmen, _ = _pecah_segmen_awal(data)  # telusuri segmen
    except ValueError:  # bukan JPEG atau rusak
        return []  # anggap tidak ada paket
    return [bytes(isi[len(ID_SEGMEN):]) for _, _, p, isi in segmen if _segmen_kita(p, isi)]  # ambil isi tiap segmen paket tanpa penandanya


def baca_paket(sumber):  # mengambil paket pertama saja
    """Mengambil paket biner pertama dari segmen APP15 "HybridSignature". None bila tidak ada."""
    daftar = baca_semua_paket(sumber)  # ambil semua
    return daftar[0] if daftar else None  # yang pertama, atau None


def tambahkan_segmen_paket(data_jpeg, paket):  # menambah paket kedua (untuk pengujian)
    """KHUSUS PENGUJIAN: menambahkan satu segmen paket lagi tanpa mencabut segmen yang sudah ada.

    Dipakai untuk skenario "Penambahan paket kedua". Simulator sendiri selalu memakai
    sisipkan_paket(), yang menjamin hanya ada satu segmen paket.
    """
    data = _byte_berkas(data_jpeg)  # ambil byte
    _, posisi = _pecah_segmen_awal(data)  # cari tempat penyisipan
    return data[:posisi] + _buat_segmen(ID_SEGMEN + bytes(paket)) + data[posisi:]  # sisipkan tanpa membuang paket lama


# ---------------------------------------------------------------- dipakai modul lain
def simpan_citra(sumber, paket=None):  # menghasilkan berkas berisi paket
    """Menghasilkan byte berkas JPEG berisi paket (bila ada), dari bytes atau citra hasil buka_citra()."""
    return sisipkan_paket(_byte_berkas(sumber), paket)  # tanam paket


def ukuran_tanpa_paket(sumber):  # ukuran berkas asli
    """Ukuran berkas JPEG (byte) tanpa segmen paket, sebagai pembanding pertambahan ukuran."""
    return len(cabut_paket(_byte_berkas(sumber)))  # panjang berkas setelah paket dibuang