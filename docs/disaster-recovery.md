# Disaster Recovery NHG

| Komponen | Isi cadangan | Jadwal dan retensi |
| --- | --- | --- |
| PostgreSQL | Dump format custom database `nhg`. Mencakup schema, audit, staging, curated, warehouse, mart, dan hasil model yang tersimpan di database. | Rancangan harian pukul 01.00 WITA sebelum DAG pukul 02.00. Simpan 30 paket harian. |
| MinIO | Seluruh objek bucket `nhg-raw`, termasuk CSV, ZIP, respons JSON, dan manifest. Kunci objek dan checksum SHA-256 dicatat dalam manifest paket. | Disalin pada eksekusi yang sama dengan PostgreSQL dan mengikuti retensi paket selama 30 hari. |
| Konfigurasi, input, dan artefak model | Simpan kode serta SQL di Git. Simpan input, artefak model yang diperlukan, dan konfigurasi sensitif secara terpisah dengan akses terbatas. Buat ulang role dan metadata Airflow dari skrip setup pada host pemulihan. | Salin ketika berubah. Retensi staging dan paket backup dikelola terpisah. |

Cadangan yang diuji tersimpan di `backups/`, di luar volume PostgreSQL dan MinIO. Untuk melindungi dari kehilangan perangkat, gunakan direktori pada disk cadangan atau penyimpanan eksternal dengan ACL terbatas melalui `--root`. Jadwalkan perintah backup pada pukul 01.00 WITA di host yang menjalankan Docker. Setelah cadangan terbaru lolos verifikasi, kelola penghapusan paket lebih lama dari 30 hari pada lokasi cadangan. Target rancangan adalah kehilangan data maksimal 24 jam dan pemulihan layanan dalam 4 jam. Otomatisasi penjadwalan, retensi, dan penyimpanan eksternal belum diaktifkan pada laptop ini.

## Membuat cadangan dan menguji restore

Jalankan dari direktori proyek. MinIO dan PostgreSQL harus tersedia.

```powershell
docker compose up -d --wait postgres minio-init
python scripts/disaster_recovery.py backup
python scripts/disaster_recovery.py verify 'backups/<nama-paket>'
```

Perintah backup melakukan dump dahulu lalu menyalin bucket raw. Paket berakhiran `.partial` hanya untuk pekerjaan yang belum selesai. Perintah verify mengembalikan dump dan objek ke dua container tanpa jaringan eksternal, membandingkan checksum semua objek, memeriksa referensi snapshot aktif, dan menguji pembacaan mart dengan role `nhg_reader`. Setelah uji selesai, container dan volume uji dibersihkan. Hasil pemeriksaan tercatat dalam `outputs/validation_disaster_recovery.json`.

## Pemulihan layanan

1. Pilih paket lengkap terbaru dari penyimpanan cadangan. Jalankan verify dan cek hasilnya sebelum mengalihkan layanan.
2. Siapkan lingkungan pemulihan yang terpisah dengan versi PostgreSQL dan MinIO yang sama. Buat role database dari skrip setup, lalu gunakan `pg_restore --single-transaction --exit-on-error -U nhg_admin -d nhg nhg.dump` pada database tujuan yang kosong. Buat bucket `nhg-raw` melalui skrip inisialisasi MinIO, lalu salin isi direktori `raw/` ke bucket tersebut dengan `mc mirror` dan pertahankan kunci objek.
3. Cocokkan jumlah reservasi, snapshot aktif, dan akses baca mart dengan hasil verify. Pulihkan juga input yang diperlukan DAG ke `data/input/` dan artefak model yang diperlukan ke `models/`.
4. Nyalakan Airflow pada lingkungan pemulihan, lalu buat eksekusi baru DAG `nhg_pipeline`. Untuk demo dengan berkas lokal, pilih `external_mode=snapshot`. Mode API dapat menghasilkan versi eksternal berbeda. Periksa hasil `booking_verify`, `integrated_verify`, dan `ml_experiments` sebelum membuka kembali dashboard.

## Bukti uji

Pada 28 November 2026, uji terisolasi berhasil mengembalikan **119.390 reservasi** dan **32 objek mentah**. Seluruh checksum objek dan dua referensi snapshot aktif cocok. Waktu verifikasi tercatat **14,33 detik** pada laptop ini. Pemulihan layanan end-to-end, termasuk menjalankan DAG pada host pengganti, masih merupakan prosedur runbook.
