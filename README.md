# Nusantara Hospitality Group

Proyek UAS Big Data untuk menganalisis kinerja hotel, pembatalan, dan prioritas konfirmasi reservasi. Dashboard Streamlit mengambil data dari mart PostgreSQL. Airflow mengatur pemuatan dan validasi data, lalu menjalankan evaluasi model pembatalan.

```text
CSV reservasi + Open-Meteo + Nager.Date + ZIP INE
    → MinIO raw → PostgreSQL staging → curated → warehouse/mart
    → evaluasi model → dashboard dan insight
```

## Data

Reservasi bersumber dari *Hotel Booking Demand Datasets* karya Nuno Antonio, Ana de Almeida, dan Luís Nunes. Data proyek memuat 119.390 reservasi untuk kedatangan 1 Juli 2015 hingga 31 Agustus 2017. Publikasi dan lampiran data tersedia pada [artikel sumber](https://doi.org/10.1016/j.dib.2018.11.126). Berkas proyek `hotel.csv` menggabungkan kedua hotel. Cara menyiapkan cuaca, kalender, dan INE tersedia di [integrasi eksternal](docs/integrasi-eksternal.md).

[Sampel CSV](data/sample/hotel_sample.csv) berisi tiga reservasi per kombinasi hotel dan status pembatalan, dengan struktur kolom yang sama seperti input. Untuk mereproduksi hasil model dan dashboard, gunakan dataset lengkap dan semua berkas eksternal yang dirinci dalam panduan setup.

## Jalankan lokal

Siapkan Docker Desktop dan PowerShell. Isi parameter berikut dengan lokasi sumber yang sebenarnya. Skrip setup membuat kredensial lokal di `.env`.

```powershell
.\scripts\setup.ps1 -HotelSource '<lokasi-file-hotel.csv>'
.\scripts\setup-external.ps1 -SourceFolder '<lokasi-arsip-data-eksternal>'
.\scripts\setup-airflow.ps1
docker compose --profile airflow up -d --build --wait
.\scripts\setup-dashboard.ps1
```

- Buka [Airflow](http://localhost:8080) dengan akun `nhg` dan kata sandi dari `NHG_AIRFLOW_WEB_PASSWORD` di `.env`.
- Jalankan `nhg_pipeline` secara manual dengan `external_mode=snapshot` untuk arsip lokal atau `api` untuk cuaca dan hari libur dari API. INE tetap menggunakan arsip lokal. Jadwal DAG aktif pukul 02.00 WITA.
- Buka [dashboard](http://localhost:8502) setelah DAG berhasil. Periksa status task dan log di Airflow, dan hasil mart melalui dashboard.

## Verifikasi

```powershell
docker compose exec -T dashboard python -m dashboard.validate
```

Definisi warehouse, mart, dan query pemeriksaan ada di `sql/`. Bukti eksekusi lokal dihasilkan pada `outputs/`. Prosedur backup, restore, dan pengujian terisolasi ada di [Disaster Recovery](docs/disaster-recovery.md).

Simpan `.env`, kata sandi Airflow, dump database, dan cadangan di luar riwayat Git. Gunakan `.env.example` sebagai referensi nama konfigurasi.
