"""Paket inti simulator.

Setiap program yang mengimpor paket ini (app.py, uji_fungsional.py, uji_kinerja.py)
otomatis mencetak ringkasan lingkungan Linux dan lokasi liboqs, lihat lingkungan.py.
"""

from . import lingkungan

lingkungan.cetak_sekali()