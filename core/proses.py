"""Alur lengkap tanda tangan dan verifikasi citra, beserta pengukuran waktunya.

Dipakai bersama oleh simulator (app.py) dan script pengujian (uji_kinerja.py, uji_fungsional.py).
app.py HANYA memanggil modul ini (Tabel 3.15): fungsi bantuan untuk antarmuka web, seperti
hash untuk ditampilkan, isi paket, citra uji, dan pratinjau, ada di bagian paling bawah file ini.
Semua waktu dalam milidetik (ms), diukur dengan time.perf_counter().

Hash = SHA-256 atas seluruh byte berkas JPEG di luar segmen paket (lihat core/citra.py).
Paket berisi enam data: versi, nama kombinasi, nama berkas asal, nilai hash, sigma1, sigma2.
Berkas dengan lebih dari satu segmen paket langsung TIDAK VALID (Tabel 3.13 kondisi 1).
Status VALID / TIDAK VALID hanya ditentukan oleh kedua tanda tangan terhadap hash yang
DIHITUNG ULANG dari berkas yang diterima (aturan AND, Tabel 3.13). Nama berkas dan nilai
hash di dalam paket hanya dipakai untuk keterangan penyebab kegagalan.
"""

import io
import time

from cryptography.hazmat.primitives import serialization
from PIL import Image

from core import citra, hybrid, manipulasi
from core.kombinasi import KOMBINASI


def _ms(t_awal, t_akhir):
    return (t_akhir - t_awal) * 1000


def ukur_keygen_rinci(kombinasi):
    """Bangkitkan kunci; kembalikan (kunci, rincian waktu ECDSA, PQC, dan total)."""
    rinci = {}
    t0 = time.perf_counter()
    kunci = hybrid.bangkitkan_kunci(kombinasi, waktu=rinci)
    rinci["keygen_total_ms"] = _ms(t0, time.perf_counter())
    return kunci, rinci


def ukur_keygen(kombinasi):
    """Versi lama (dipakai app.py): kembalikan (kunci, waktu total ms)."""
    kunci, rinci = ukur_keygen_rinci(kombinasi)
    return kunci, rinci["keygen_total_ms"]


def tandatangani_citra(img, kunci, nama_berkas=None):
    """hash berkas -> tanda tangan ECDSA dan PQC -> paket biner -> ditanam di segmen APP15 JPEG.

    img harus dibuka dengan citra.buka_citra() dari berkas JPEG.
    nama_berkas: nama berkas asal yang dicatat di paket (bawaan: nama saat dibuka dari path).
    Mengembalikan (jpeg_bertanda_bytes, info).
    """
    nama = nama_berkas if nama_berkas is not None else getattr(img, "nama_berkas", "")
    t0 = time.perf_counter()

    nilai_hash = citra.hitung_hash(img)
    t1 = time.perf_counter()

    rinci = {}
    sig_ecdsa, sig_pqc = hybrid.tandatangani(nilai_hash, kunci, waktu=rinci)
    t2 = time.perf_counter()

    paket = citra.buat_paket(kunci["kombinasi"], nama, nilai_hash, sig_ecdsa, sig_pqc)
    jpeg_bertanda = citra.simpan_citra(img, paket)
    t3 = time.perf_counter()

    # berkas TANPA paket, sebagai pembanding pertambahan ukuran (tidak ikut diukur waktunya)
    ukuran_asli = citra.ukuran_tanpa_paket(img)

    info = {
        "kombinasi": kunci["kombinasi"],
        "nama_berkas": nama,
        "hash": nilai_hash.hex(),
        "waktu_hash_ms": _ms(t0, t1),
        "waktu_ttd_ecdsa_ms": rinci["ttd_ecdsa_ms"],      # ECDSA murni
        "waktu_ttd_pqc_ms": rinci["ttd_pqc_ms"],          # pasca-kuantum murni
        "waktu_tanda_tangan_ms": _ms(t1, t2),             # seluruh langkah tanda tangan hybrid
        "waktu_simpan_ms": _ms(t2, t3),                   # buat paket biner + tanam ke JPEG
        "waktu_total_ms": _ms(t0, t3),                    # hash sampai JPEG bertanda jadi
        "ukuran_sig_ecdsa": len(sig_ecdsa),
        "ukuran_sig_pqc": len(sig_pqc),
        "ukuran_paket": len(paket),
        "ukuran_file_asli": ukuran_asli,
        "ukuran_file_bertanda": len(jpeg_bertanda),
        "pertambahan_file": len(jpeg_bertanda) - ukuran_asli,
    }
    return jpeg_bertanda, info


def _keterangan(hash_tersimpan, hash_dihitung):
    """Penjelasan tambahan untuk citra TIDAK VALID; tidak memengaruhi status."""
    if hash_tersimpan == hash_dihitung:
        return ("Isi berkas sama dengan saat ditandatangani; yang tidak cocok adalah tanda tangan "
                "atau kunci penandatangannya.")
    return ("Hash berkas berbeda dengan hash yang tercatat di paket: isi berkas berubah sejak "
            "ditandatangani, atau paket berasal dari berkas lain.")


def verifikasi_citra(img, kunci_publik_per_kombinasi):
    """Mengembalikan dict berisi 'status' (VALID / TIDAK VALID), 'alasan', keterangan, dan waktu.

    kunci_publik_per_kombinasi: {kode_kombinasi: kunci_publik}
    Waktu rinci (baca+hash, ECDSA, PQC) bernilai None bila tanda tangan tidak sempat dicek.
    """
    t0 = time.perf_counter()
    hasil = {"status": "TIDAK VALID", "alasan": "", "keterangan": "", "kombinasi": None,
             "nama_berkas_asal": None, "hash_tersimpan": None, "hash_dihitung": None,
             "ecdsa_cocok": None, "pqc_cocok": None,
             "waktu_baca_hash_ms": None, "waktu_cek_ttd_ms": None,
             "waktu_verifikasi_ecdsa_ms": None, "waktu_verifikasi_pqc_ms": None}

    daftar_paket = citra.baca_semua_paket(img)
    paket = daftar_paket[0] if len(daftar_paket) == 1 else None

    if not daftar_paket:
        hasil["alasan"] = "Tanda tangan tidak ditemukan pada citra."
    elif len(daftar_paket) > 1:
        hasil["alasan"] = "Ditemukan lebih dari satu paket tanda tangan."
    else:
        try:
            isi = citra.urai_paket(paket)
        except Exception:
            isi = None
            hasil["alasan"] = "Paket tanda tangan rusak atau tidak lengkap."

        if isi is not None:
            hasil["kombinasi"] = isi.kombinasi
            hasil["nama_berkas_asal"] = isi.nama_berkas
            hasil["hash_tersimpan"] = isi.nilai_hash.hex()
            kunci_publik = kunci_publik_per_kombinasi.get(isi.kombinasi)

            if kunci_publik is None:
                hasil["alasan"] = "Kunci publik untuk kombinasi ini tidak tersedia."
            else:
                nilai_hash = citra.hitung_hash(img)          # dihitung ulang, BUKAN hash dari paket
                t1 = time.perf_counter()

                rinci = {}
                cek = hybrid.verifikasi(nilai_hash, isi.sig_ecdsa, isi.sig_pqc, kunci_publik, waktu=rinci)
                t2 = time.perf_counter()

                hasil["waktu_baca_hash_ms"] = _ms(t0, t1)          # baca paket + urai + hitung hash ulang
                hasil["waktu_cek_ttd_ms"] = _ms(t1, t2)            # seluruh langkah cek dua tanda tangan
                hasil["waktu_verifikasi_ecdsa_ms"] = rinci["verifikasi_ecdsa_ms"]
                hasil["waktu_verifikasi_pqc_ms"] = rinci["verifikasi_pqc_ms"]
                hasil["hash_dihitung"] = nilai_hash.hex()
                hasil["ecdsa_cocok"] = cek["ecdsa"]
                hasil["pqc_cocok"] = cek["pqc"]

                if cek["valid"]:
                    hasil["status"] = "VALID"
                    hasil["alasan"] = "Citra asli dan tidak berubah sejak ditandatangani."
                else:
                    if not cek["ecdsa"] and not cek["pqc"]:
                        hasil["alasan"] = "Kedua tanda tangan tidak cocok: citra telah berubah atau tanda tangan tidak sah."
                    else:
                        gagal = "ECDSA" if not cek["ecdsa"] else "pasca-kuantum"
                        hasil["alasan"] = f"Tanda tangan {gagal} tidak cocok."
                    hasil["keterangan"] = _keterangan(isi.nilai_hash, nilai_hash)

    hasil["waktu_verifikasi_ms"] = _ms(t0, time.perf_counter())   # total verifikasi
    return hasil

# ---------------------------------------------------------------- layanan untuk antarmuka web
# Fungsi di bawah ini hanya meneruskan pekerjaan ke citra.py, hybrid.py, dan manipulasi.py,
# supaya app.py cukup memanggil proses.py (ketergantungan satu arah, Tabel 3.15 dan Gambar 3.7).

MANIPULASI_CITRA = list(manipulasi.MANIPULASI_CITRA)                # nama 5 manipulasi citra
MANIPULASI_TANDA_TANGAN = list(manipulasi.MANIPULASI_TANDA_TANGAN)  # nama 7 manipulasi tanda tangan


def buka_citra(data):
    """Membuka byte berkas JPEG menjadi objek citra (melempar galat bila bukan citra)."""
    return citra.buka_citra(data)


def hash_hex(sumber):
    """Nilai hash SHA-256 berkas (di luar segmen paket) dalam heksadesimal, untuk ditampilkan."""
    return citra.hitung_hash(sumber).hex()


def ada_paket(sumber):
    """True bila berkas memuat paket tanda tangan."""
    return citra.baca_paket(sumber) is not None


def info_paket(sumber):
    """Isi paket untuk ditampilkan: dict, atau None bila paket tidak ada atau rusak."""
    paket = citra.baca_paket(sumber)
    if paket is None:
        return None
    try:
        isi = citra.urai_paket(paket)
    except ValueError:
        return None
    return {"kombinasi": isi.kombinasi, "nama_berkas": isi.nama_berkas, "hash": isi.nilai_hash.hex(),
            "sig_ecdsa": len(isi.sig_ecdsa), "sig_pqc": len(isi.sig_pqc)}


def kunci_publik(kunci_per_kombinasi):
    """{kombinasi: pasangan kunci} -> {kombinasi: kunci publik saja}. Kunci privat tidak ikut."""
    return {k: hybrid.kunci_publik_dari(v) for k, v in kunci_per_kombinasi.items()}


def _panjang_kunci(obj):
    """Panjang kunci dalam byte: bytes apa adanya, kunci ECDSA privat 32 byte, publik 65 byte."""
    if obj is None:
        return None
    if isinstance(obj, (bytes, bytearray)):
        return len(obj)
    if hasattr(obj, "private_numbers"):                      # kunci privat ECDSA
        return (obj.curve.key_size + 7) // 8
    if hasattr(obj, "public_bytes"):                         # kunci publik ECDSA, titik tak termampatkan
        return len(obj.public_bytes(serialization.Encoding.X962,
                                    serialization.PublicFormat.UncompressedPoint))
    return None


def ukuran_kunci(kunci):
    """Ukuran keempat kunci dalam byte, untuk halaman Sign Image dan Performance Comparison."""
    return {"ecdsa_publik": _panjang_kunci(kunci.get("ecdsa_publik")),
            "ecdsa_privat": _panjang_kunci(kunci.get("ecdsa_privat")),
            "pqc_publik": _panjang_kunci(kunci.get("pqc_publik")),
            "pqc_privat": _panjang_kunci(kunci.get("pqc_privat"))}


def buat_citra_uji(jenis, data_bertanda, data_lain=None):
    """Membuat berkas uji dari citra bertanda tangan (halaman Status and Verification).

    jenis      : None/"tanpa" (tanpa gangguan), atau salah satu nama di MANIPULASI_CITRA /
                 MANIPULASI_TANDA_TANGAN
    data_lain  : byte berkas lain yang ditandatangani dengan kombinasi sama (untuk penukaran paket)
    Mengembalikan byte berkas JPEG hasil manipulasi. ValueError bila jenis tidak dikenal.
    """
    if jenis in (None, "", "tanpa"):
        return data_bertanda
    img = citra.buka_citra(data_bertanda)
    paket = citra.baca_paket(img)
    if jenis in manipulasi.MANIPULASI_CITRA:
        return manipulasi.MANIPULASI_CITRA[jenis](img, paket)
    if jenis in manipulasi.MANIPULASI_TANDA_TANGAN:
        paket_lain = citra.baca_paket(citra.buka_citra(data_lain)) if data_lain else None
        return manipulasi.MANIPULASI_TANDA_TANGAN[jenis](img, paket, paket_citra_lain=paket_lain)
    raise ValueError(f"Jenis manipulasi tidak dikenal: {jenis}")


def pratinjau(data, sisi=520):
    """Gambar kecil (JPEG) untuk ditampilkan di peramban saja; berkas hasil tidak diubah."""
    img = Image.open(io.BytesIO(data))
    img.thumbnail((sisi, sisi))
    if img.mode not in ("L", "RGB"):
        img = img.convert("L")
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


# ---------------------------------------------------------------- uji banyak citra sekaligus (batch)
# Dipakai bagian "Batch Test" di halaman Performance Comparison. Hasilnya untuk demonstrasi:
# setiap citra diproses SATU kali per kombinasi. Data penelitian Bab IV tetap dari uji_kinerja.py
# (30 citra x 10 pengulangan pada lingkungan terkontrol).

MAKS_BATCH_CITRA = 30          # sama dengan jumlah citra sampel penelitian
_EKSTENSI_JPEG = (".jpg", ".jpeg")


def baca_berkas_batch(berkas):
    """Mengumpulkan citra JPEG dari unggahan: berkas .zip dan/atau beberapa berkas .jpg/.jpeg.

    berkas  : daftar (nama_berkas, isi_bytes) dari form unggah
    Mengembalikan (daftar_citra, dilewati):
      daftar_citra : [(nama, isi_bytes)] paling banyak MAKS_BATCH_CITRA, urut sesuai unggahan
      dilewati     : [(nama, alasan)] berkas yang tidak dipakai beserta alasannya
    Isi zip dibaca langsung di memori, tidak diekstrak ke disk.
    """
    import zipfile
    from pathlib import PurePosixPath

    calon, dilewati = [], []
    for nama, isi in berkas:
        if nama.lower().endswith(".zip"):
            try:
                with zipfile.ZipFile(io.BytesIO(isi)) as arsip:
                    for info in arsip.infolist():
                        # zip buatan Windows kadang memakai '\\' sebagai pemisah folder;
                        # disamakan dengan '/' agar yang dipakai hanya nama berkasnya
                        bagian = PurePosixPath(info.filename.replace("\\", "/"))
                        if info.is_dir() or "__MACOSX" in bagian.parts or bagian.name.startswith("."):
                            continue                                  # folder dan berkas sistem macOS
                        if bagian.suffix.lower() not in _EKSTENSI_JPEG:
                            dilewati.append((bagian.name, "not a JPEG file"))
                            continue
                        calon.append((bagian.name, arsip.read(info)))
            except zipfile.BadZipFile:
                dilewati.append((nama, "the ZIP file cannot be read"))
        elif nama.lower().endswith(_EKSTENSI_JPEG):
            calon.append((nama, isi))
        else:
            dilewati.append((nama, "not a JPEG or ZIP file"))

    daftar = []
    for nama, isi in calon:
        if len(daftar) >= MAKS_BATCH_CITRA:
            dilewati.append((nama, f"more than {MAKS_BATCH_CITRA} images"))
            continue
        try:
            citra.buka_citra(isi)                                     # pastikan benar-benar JPEG
        except Exception:
            dilewati.append((nama, "the file cannot be read as a JPEG image"))
            continue
        daftar.append((nama, isi))
    return daftar, dilewati


def uji_batch(daftar_citra, daftar_kombinasi, progres=None, dibatalkan=None, simpan=None):
    """Menandatangani lalu memverifikasi setiap citra dengan setiap kombinasi yang dipilih.

    daftar_citra     : [(nama, isi_bytes)] dari baca_berkas_batch()
    daftar_kombinasi : kode kombinasi, mis. ["ECDSA-P256+ML-DSA-44", ...]
    progres          : fungsi opsional progres(selesai, total, keterangan) untuk tampilan web
    dibatalkan       : fungsi opsional tanpa argumen; bila mengembalikan True, proses berhenti
    simpan           : dict opsional; bila diberikan, diisi
                       simpan["kunci_publik"] = {kombinasi: kunci_publik} dan
                       simpan["berkas"] = [(kombinasi, nama, jpeg_bertanda_bytes)],
                       agar citra bertanda tangan bisa diunduh lalu diverifikasi ulang (verifikasi_batch).
    Kunci dibangkitkan SATU kali per kombinasi (seperti satu sesi penandatangan).
    Mengembalikan (baris, keygen_ms): baris = satu dict per citra x kombinasi.
    """
    if simpan is not None:
        simpan.setdefault("kunci_publik", {})
        simpan.setdefault("berkas", [])
    total = len(daftar_citra) * len(daftar_kombinasi)
    selesai, baris, keygen_ms = 0, [], {}
    for kombinasi in daftar_kombinasi:
        if dibatalkan and dibatalkan():
            break
        kunci, rinci = ukur_keygen_rinci(kombinasi)
        keygen_ms[kombinasi] = rinci["keygen_total_ms"]
        kunci_pub = {kombinasi: hybrid.kunci_publik_dari(kunci)}
        if simpan is not None:
            simpan["kunci_publik"][kombinasi] = kunci_pub[kombinasi]   # hanya kunci PUBLIK yang disimpan
        for nama, isi in daftar_citra:
            if dibatalkan and dibatalkan():
                break
            if progres:
                progres(selesai, total, f"{KOMBINASI[kombinasi]['label']} · {nama}")
            img = citra.buka_citra(isi)
            jpeg_ttd, info = tandatangani_citra(img, kunci, nama_berkas=nama)
            cek = verifikasi_citra(citra.buka_citra(jpeg_ttd), kunci_pub)
            if simpan is not None:
                simpan["berkas"].append((kombinasi, nama, jpeg_ttd))
            baris.append({
                "citra": nama,
                "kombinasi": kombinasi,
                "status": cek["status"],
                "waktu_tanda_tangan_ms": info["waktu_tanda_tangan_ms"],     # penandatanganan (Tabel 2.7)
                "waktu_penandatanganan_total_ms": info["waktu_total_ms"],
                "waktu_cek_ttd_ms": cek["waktu_cek_ttd_ms"],                 # verifikasi (Tabel 2.7)
                "waktu_verifikasi_total_ms": cek["waktu_verifikasi_ms"],
                "sig_ecdsa_byte": info["ukuran_sig_ecdsa"],
                "sig_pqc_byte": info["ukuran_sig_pqc"],
                "file_asli_byte": info["ukuran_file_asli"],
                "pertambahan_file_byte": info["pertambahan_file"],
                "pertambahan_file_persen": (100.0 * info["pertambahan_file"] / info["ukuran_file_asli"]
                                            if info["ukuran_file_asli"] else 0.0),
            })
            selesai += 1
    if progres:
        progres(selesai, total, "")
    return baris, keygen_ms


def verifikasi_batch(daftar_citra, kunci_publik_per_kombinasi):
    """Memverifikasi sekumpulan citra bertanda tangan sekaligus (sisi penerima).

    daftar_citra               : [(nama, isi_bytes)] dari baca_berkas_batch()
    kunci_publik_per_kombinasi : {kode_kombinasi: kunci_publik}; kombinasi tiap citra dibaca dari paketnya
    Setiap citra diperiksa dengan verifikasi_citra(), yaitu aturan AND yang sama dengan halaman
    Status and Verification: hash dihitung ulang dari berkas, lalu kedua tanda tangan dicek.
    Mengembalikan [(nama, hasil_verifikasi_citra)] dengan urutan sama seperti daftar_citra.
    """
    hasil = []
    for nama, isi in daftar_citra:
        try:
            img = citra.buka_citra(isi)
        except Exception:                      # sudah dicek di baca_berkas_batch, dijaga sekali lagi
            continue
        hasil.append((nama, verifikasi_citra(img, kunci_publik_per_kombinasi)))
    return hasil
