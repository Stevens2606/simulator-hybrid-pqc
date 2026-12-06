# Daftar kombinasi hybrid yang dibandingkan.
# ECDSA selalu sama (P-256) sebagai variabel kontrol.
# Yang berbeda adalah algoritma pasca-kuantum (PQC) dan tingkat keamanannya.
#
# Setiap algoritma PQC dipakai pada semua level dan varian yang tersedia:
#   ML-DSA  : level 2, 3, 5 (tidak ada level 1)
#   Falcon  : level 1, 5    (tidak ada level 3)
#   SLH-DSA : level 1, 3, 5, fungsi hash SHA2 dan SHAKE, jenis f (fast) dan s (small)
#
# Untuk menambah kombinasi baru, cukup tambahkan satu entri baru
# di KOMBINASI dengan format yang sama.


def _slh(hash_, level_bit, jenis, level_nist):
    """Membuat satu entri SLH-DSA. Contoh: _slh("SHA2", 128, "f", 1)."""
    kode = f"ECDSA-P256+SLH-DSA-{hash_}-{level_bit}{jenis}"
    return kode, {
        "label": f"ECDSA P-256 + SLH-DSA-{hash_}-{level_bit}{jenis}",
        # Nama mekanisme di liboqs 0.16.0. "PURE" menandakan SLH-DSA mode pure (pesan langsung ditandatangani),
        # bukan varian HashSLH-DSA. Huruf f/s harus kapital di sini (jenis.upper()). Bila versi liboqs berubah,
        # cek nama yang tersedia dengan oqs.get_enabled_sig_mechanisms().
        "pqc": f"SLH_DSA_PURE_{hash_}_{level_bit}{jenis.upper()}",
        "algoritma": f"SLH-DSA-{hash_}-{jenis}",
        "level_nist": level_nist,
    }


# CATATAN SIDANG: struktur satu entri kombinasi.
#   - kunci dict (mis. "ECDSA-P256+ML-DSA-44") = kode kombinasi. Kode ini ikut tertulis di paket
#     dan ikut masuk ke pesan M yang ditandatangani (lihat core/citra.py: hitung_pesan).
#   - "pqc"       = nama algoritma PERSIS seperti yang dikenali liboqs, dipakai di oqs.Signature(nama).
#   - "algoritma" = nama keluarga, hanya untuk pengelompokan di antarmuka dan grafik.
#   - "level_nist" = kategori keamanan NIST (1, 2, 3, atau 5).
# Nomor K1-K17 TIDAK disimpan di sini. app.py membuatnya dari URUTAN entri (KODE_K, sesuai Tabel 3.11).
# Jadi entri baru sebaiknya ditambahkan di AKHIR; kalau disisipkan di tengah, nomor K sesudahnya bergeser.
# Inilah yang dimaksud crypto-agility: parameter set baru cukup ditambahkan di berkas ini,
# tanpa mengubah hybrid.py, citra.py, proses.py, maupun app.py.
KOMBINASI = {
    # ---------------- ML-DSA (FIPS 204)
    "ECDSA-P256+ML-DSA-44": {
        "label": "ECDSA P-256 + ML-DSA-44",
        "pqc": "ML-DSA-44",
        "algoritma": "ML-DSA",
        "level_nist": 2,
    },
    "ECDSA-P256+ML-DSA-65": {
        "label": "ECDSA P-256 + ML-DSA-65",
        "pqc": "ML-DSA-65",
        "algoritma": "ML-DSA",
        "level_nist": 3,
    },
    "ECDSA-P256+ML-DSA-87": {
        "label": "ECDSA P-256 + ML-DSA-87",
        "pqc": "ML-DSA-87",
        "algoritma": "ML-DSA",
        "level_nist": 5,
    },
    # ---------------- Falcon (calon FN-DSA / FIPS 206, masih dalam proses penetapan NIST)
    "ECDSA-P256+Falcon-512": {
        "label": "ECDSA P-256 + Falcon-512",
        "pqc": "Falcon-512",
        "algoritma": "Falcon",
        "level_nist": 1,
    },
    "ECDSA-P256+Falcon-1024": {
        "label": "ECDSA P-256 + Falcon-1024",
        "pqc": "Falcon-1024",
        "algoritma": "Falcon",
        "level_nist": 5,
    },
}

# ---------------- SLH-DSA (FIPS 205): 2 hash x 2 jenis x 3 level = 12 varian
# CATATAN SIDANG: urutan loop (hash -> jenis -> level) menentukan nomor K.
# SHA2  : f-128=K6, f-192=K7, f-256=K8, s-128=K9, s-192=K10, s-256=K11
# SHAKE : f-128=K12, f-192=K13, f-256=K14, s-128=K15, s-192=K16, s-256=K17
# Contoh: K8 dan K14 adalah SLH-DSA-256f (tanda tangan terbesar, 49.856 byte).
for _hash in ("SHA2", "SHAKE"):
    for _jenis in ("f", "s"):
        for _bit, _level in ((128, 1), (192, 3), (256, 5)):
            _kode, _data = _slh(_hash, _bit, _jenis, _level)
            KOMBINASI[_kode] = _data


def daftar_kombinasi():
    """Mengembalikan daftar (id, label) untuk ditampilkan di form web."""
    return [(kode, data["label"]) for kode, data in KOMBINASI.items()]