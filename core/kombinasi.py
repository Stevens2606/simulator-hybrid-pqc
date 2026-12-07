# Daftar 17 kombinasi hybrid yang dibandingkan.
# ECDSA selalu sama (P-256) sebagai variabel kontrol.
# Yang berbeda hanya algoritma pasca-kuantum (PQC) dan tingkat keamanannya.
#
#   ML-DSA  : level 2, 3, 5                                  -> K1-K3
#   Falcon  : level 1, 5                                     -> K4-K5
#   SLH-DSA : level 1, 3, 5; hash SHA2 dan SHAKE;
#             jenis f (cepat) dan s (tanda tangan kecil)     -> K6-K17
#
# Isi setiap entri:
#   kunci dictionary : kode kombinasi; ikut tersimpan di paket dan ikut ditandatangani
#   "label"          : nama yang tampil di halaman web
#   "pqc"            : nama algoritma persis seperti yang dikenali liboqs
#   "algoritma"      : nama keluarga, untuk pengelompokan di halaman web dan grafik
#   "level_nist"     : kategori keamanan NIST
#
# Nomor K ditentukan oleh URUTAN entri (Tabel 3.11), jadi kombinasi baru
# sebaiknya ditambahkan di akhir agar nomor yang sudah ada tidak bergeser.


def _slh(hash_, level_bit, jenis, level_nist):  # fungsi pembuat satu entri SLH-DSA, supaya tidak menulis 12 entri manual
    """Membuat satu entri SLH-DSA. Contoh: _slh("SHA2", 128, "f", 1)."""
    kode = f"ECDSA-P256+SLH-DSA-{hash_}-{level_bit}{jenis}"  # susun kode kombinasi dari hash, ukuran, dan jenis
    return kode, {  # kembalikan dua nilai: kode dan data entrinya
        "label": f"ECDSA P-256 + SLH-DSA-{hash_}-{level_bit}{jenis}",  # nama yang tampil di antarmuka
        # Nama di liboqs 0.16.0. "PURE" = mode pure (bukan HashSLH-DSA); huruf F/S ditulis kapital.
        "pqc": f"SLH_DSA_PURE_{hash_}_{level_bit}{jenis.upper()}",  # nama algoritma menurut liboqs
        "algoritma": f"SLH-DSA-{hash_}-{jenis}",  # nama keluarga untuk pengelompokan
        "level_nist": level_nist,  # kategori keamanan NIST
    }  # akhir data entri


KOMBINASI = {  # dictionary: kode kombinasi -> data
    # ---------------- ML-DSA (FIPS 204): K1-K3
    "ECDSA-P256+ML-DSA-44": {  # K1
        "label": "ECDSA P-256 + ML-DSA-44",  # nama tampilan
        "pqc": "ML-DSA-44",  # nama di liboqs
        "algoritma": "ML-DSA",  # keluarga algoritma
        "level_nist": 2,  # level NIST 2
    },  # akhir K1
    "ECDSA-P256+ML-DSA-65": {  # K2
        "label": "ECDSA P-256 + ML-DSA-65",  # nama tampilan
        "pqc": "ML-DSA-65",  # nama di liboqs
        "algoritma": "ML-DSA",  # keluarga algoritma
        "level_nist": 3,  # level NIST 3
    },  # akhir K2
    "ECDSA-P256+ML-DSA-87": {  # K3
        "label": "ECDSA P-256 + ML-DSA-87",  # nama tampilan
        "pqc": "ML-DSA-87",  # nama di liboqs
        "algoritma": "ML-DSA",  # keluarga algoritma
        "level_nist": 5,  # level NIST 5
    },  # akhir K3
    # ---------------- Falcon (calon FN-DSA / FIPS 206, masih dalam proses penetapan NIST): K4-K5
    "ECDSA-P256+Falcon-512": {  # K4
        "label": "ECDSA P-256 + Falcon-512",  # nama tampilan
        "pqc": "Falcon-512",  # nama di liboqs
        "algoritma": "Falcon",  # keluarga algoritma
        "level_nist": 1,  # level NIST 1
    },  # akhir K4
    "ECDSA-P256+Falcon-1024": {  # K5
        "label": "ECDSA P-256 + Falcon-1024",  # nama tampilan
        "pqc": "Falcon-1024",  # nama di liboqs
        "algoritma": "Falcon",  # keluarga algoritma
        "level_nist": 5,  # level NIST 5
    },  # akhir K5
}  # akhir 5 entri yang ditulis manual

# ---------------- SLH-DSA (FIPS 205): 2 hash x 2 jenis x 3 level = 12 varian
# Dibuat dengan perulangan. Urutannya hash -> jenis -> ukuran:
#   SHA2  : 128f, 192f, 256f, 128s, 192s, 256s  -> K6-K11
#   SHAKE : urutan yang sama                    -> K12-K17
for _hash in ("SHA2", "SHAKE"):  # ulangi untuk dua fungsi hash
    for _jenis in ("f", "s"):  # untuk jenis f (cepat) dan s (tanda tangan kecil)
        for _bit, _level in ((128, 1), (192, 3), (256, 5)):  # untuk tiga ukuran beserta level NIST-nya
            _kode, _data = _slh(_hash, _bit, _jenis, _level)  # buat satu entri lewat _slh
            KOMBINASI[_kode] = _data  # masukkan ke dictionary, urutannya menentukan nomor K


def daftar_kombinasi():  # daftar pilihan untuk form web
    """Mengembalikan daftar (id, label) untuk ditampilkan di form web."""
    return [(kode, data["label"]) for kode, data in KOMBINASI.items()]  # ambil pasangan (kode, label) dari semua entri
