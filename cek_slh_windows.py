"""Menguji tanda tangan dan verifikasi ke-17 algoritma PQC (dipakai membandingkan Windows dan WSL)."""

import hashlib, platform, time  # hash, info sistem, waktu
import oqs  # liboqs

print("Sistem :", platform.platform(), "| Python", platform.python_version(),  # tampilkan versi
      "| liboqs", oqs.oqs_version(), "| liboqs-python", oqs.oqs_python_version())
UJI = ["ML-DSA-44", "ML-DSA-65", "ML-DSA-87", "Falcon-512", "Falcon-1024"] + [  # lima ML-DSA dan Falcon
    f"SLH_DSA_PURE_{h}_{b}{j}" for h in ("SHA2", "SHAKE") for j in ("F", "S") for b in (128, 192, 256)]  # ditambah 12 SLH-DSA
pesan = hashlib.sha256(b"uji").digest()  # pesan uji 32 byte
salah = bytes([pesan[0] ^ 1]) + pesan[1:]  # pesan yang sengaja diubah satu bit
print(f"{'algoritma':26} {'ukuran ttd':>10} {'benar->True':>12} {'diubah->False':>14}  hasil")  # judul tabel
for nama in UJI:  # untuk tiap algoritma
    with oqs.Signature(nama) as s:  # siapkan algoritma
        pk = s.generate_keypair()  # buat kunci
        sig = s.sign(pesan)  # tanda tangani
        ok1 = s.verify(pesan, sig, pk)  # verifikasi pesan asli (harus True)
        ok2 = s.verify(salah, sig, pk)  # verifikasi pesan diubah (harus False)
    print(f"{nama:26} {len(sig):>10} {str(ok1):>12} {str(ok2):>14}  {'OK' if ok1 and not ok2 else 'SALAH'}", flush=True)  # tampilkan hasil

