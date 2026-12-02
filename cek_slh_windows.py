
import hashlib, platform, time
import oqs

print("Sistem :", platform.platform(), "| Python", platform.python_version(),
      "| liboqs", oqs.oqs_version(), "| liboqs-python", oqs.oqs_python_version())
UJI = ["ML-DSA-44", "ML-DSA-65", "ML-DSA-87", "Falcon-512", "Falcon-1024"] + [
    f"SLH_DSA_PURE_{h}_{b}{j}" for h in ("SHA2", "SHAKE") for j in ("F", "S") for b in (128, 192, 256)]
pesan = hashlib.sha256(b"uji").digest()
salah = bytes([pesan[0] ^ 1]) + pesan[1:]
print(f"{'algoritma':26} {'ukuran ttd':>10} {'benar->True':>12} {'diubah->False':>14}  hasil")
for nama in UJI:
    with oqs.Signature(nama) as s:
        pk = s.generate_keypair()
        sig = s.sign(pesan)
        ok1 = s.verify(pesan, sig, pk)
        ok2 = s.verify(salah, sig, pk)
    print(f"{nama:26} {len(sig):>10} {str(ok1):>12} {str(ok2):>14}  {'OK' if ok1 and not ok2 else 'SALAH'}", flush=True)

