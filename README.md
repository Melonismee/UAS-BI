# Nusantara Hospitality Group | Analitik reservasi hotel

Proyek UAS Business Intelligence jalur Big Data ini membantu manajemen City Hotel dan Resort Hotel menilai penjualan kamar, pembatalan, dan kanal pemesanan. Periode kedatangan mencakup Juli 2015 hingga Agustus 2017. Streamlit membaca Data Mart PostgreSQL dan hasil evaluasi model.

## Pratinjau dasbor

![Indikator kinerja dan tren penjualan kamar kedua hotel](docs/dashboard/overview.png)

Tangkapan layar asli dari pengujian fungsional NHG. Pilih bagian di bawah untuk melihat halaman lainnya.

<details>
<summary><strong>Business Analytics · Market Analysis</strong></summary>

![Perbandingan kinerja pasar dan kanal pemesanan](docs/dashboard/market-analysis.png)

Perbandingan kinerja pasar dan kanal pemesanan.

</details>

<details>
<summary><strong>Machine Learning · Model Evaluation & Prediksi Reservasi</strong></summary>

![Perbandingan keempat model klasifikasi (Regresi Logistik, Random Forest, CatBoost 23f & 26f)](docs/dashboard/model-evaluation.png)

Perbandingan keempat model klasifikasi pada 35.763 data uji yang sama, dilengkapi tab **Model Interpretation** dan **Prediksi Reservasi** (input tunggal 6 preset & unggah CSV massal berbasis CatBoost 23 fitur).

</details>

<details>
<summary><strong>Insights & Pipeline · Business Insights</strong></summary>

![Temuan bisnis, dampak, dan rekomendasi bagi manajemen](docs/dashboard/business-insights.png)

Temuan bisnis, dampak, dan rekomendasi bagi manajemen.

</details>

<details>
<summary><strong>Insights & Pipeline · Pipeline Monitoring</strong></summary>

![Status Airflow, publikasi Data Mart, karantina, dan riwayat pemuatan](docs/dashboard/pipeline-monitoring.png)

Status Airflow, publikasi Data Mart, karantina, dan riwayat pemuatan.

</details>

## Arsitektur dan kode sumber

```mermaid
flowchart TD
    A[Reservasi CSV] --> D[Ingestion Python]
    B[Cuaca dan hari libur] --> D
    C[Statistik INE ZIP] --> D
    D --> E[MinIO nhg-raw]
    E --> F[PostgreSQL staging]
    F --> G[Transformasi dan validasi]
    G --> H[Curated]
    G --> Q[Audit dan karantina]
    H --> I[Data Warehouse Galaxy]
    I --> J[Data Mart]
    J --> K[CatBoost]
    J --> L[Streamlit]
    K --> M[Hasil evaluasi]
    M --> L
```

| Tahap | Implementasi |
|---|---|
| Ingestion dan Data Lake | [Arsip dan SHA-256](src/raw_storage.py), [sumber eksternal](src/external_sources.py), [konfigurasi MinIO](docker/minio/) |
| ETL dan kualitas | [Reservasi](src/booking_pipeline.py), [integrasi eksternal](src/external_pipeline.py), [validasi reservasi](src/validate_booking.py), [validasi integrasi](src/validate_external.py) |
| Orkestrasi | [DAG Airflow](dags/nhg_pipeline.py), [eksekusi dan log](src/orchestration.py) |
| PostgreSQL | [Staging, curated dan fakta reservasi](sql/001_booking.sql), [fakta cuaca dan pariwisata](sql/002_external.sql), [mart dasbor](sql/004_dashboard.sql) |
| Analitik | [Eksperimen 4 model & ekspor CatBoost](src/ml_kaggle_nitesh_replica.py), [fitur menurut waktu pemesanan](src/ml_point_in_time_features.py), [publikasi skor](src/catboost_priority.py) |
| Antarmuka & Uji | [Streamlit](dashboard/app.py), [prediksi reservasi](dashboard/predictor.py), [akses data](dashboard/data.py), [validasi 14 kasus](dashboard/validate.py), [uji Black Box 22 skenario](dashboard/blackbox_suite.py) |

Skema Galaxy menghubungkan fakta reservasi, cuaca harian, dan statistik pariwisata melalui dimensi yang sesuai dengan tingkat perincian masing-masing. Dimensi hotel, tanggal, segmen, kanal, negara, dan tipe kamar mendukung analisis reservasi. Pemeriksaan integrasi memastikan penggabungan tidak menggandakan reservasi.

## 1. Siapkan data dan lingkungan

Gunakan Docker Desktop dengan kontainer Linux, Docker Compose v2, PowerShell 7.2 atau lebih baru, dan koneksi internet untuk membangun image. Jalankan perintah dari direktori utama repositori. Docker memasang dependensi [pipeline](requirements.txt) dan [dasbor](dashboard/requirements.txt) secara terpisah melalui [Compose](compose.yaml).

[Data lengkap](data/input/) mencakup enam berkas (16,5 MiB). Setelah kloning, gunakan mode `snapshot` untuk menjalankan ulang analisis dari arsip yang disertakan. Mode `api` memperbarui cuaca dan hari libur sehingga hasilnya dapat berbeda. Pertahankan urutan baris dan format asli agar identitas versi data tetap sama.

| Sumber | Berkas yang diperlukan |
|---|---|
| [Hotel Booking Demand Datasets](https://doi.org/10.1016/j.dib.2018.11.126), Antonio, de Almeida dan Nunes | [hotel.csv](data/input/hotel.csv) memuat 119.390 reservasi dari dua hotel dan 32 kolom. |
| [INE Portugal](https://www.ine.pt/), Estatísticas do Turismo | [Arsip eksternal](data/input/external/) mencakup `ET2015_b.zip`, `ET_2016.zip`, `ET_2017.zip` pada kedua mode |
| [Open-Meteo](https://open-meteo.com/en/docs/historical-weather-api) dan [Nager.Date](https://date.nager.at/) | Mode API mengambil data langsung. Mode snapshot atau cadangan lokal memerlukan `open_meteo_weather.csv` dan `nager_date_holidays_pt.csv` sesuai [struktur sumber](src/external_sources.py). |

## 2. Jalankan layanan

```powershell
$dir = (Resolve-Path './data/input').Path
./scripts/setup.ps1 -HotelSource "$dir/hotel.csv"
./scripts/setup-external.ps1 -SourceFolder "$dir/external"
./scripts/setup-airflow.ps1
docker compose --profile airflow up -d --build --wait
docker compose --profile airflow ps
```

Kedua CSV eksternal sudah tersedia untuk mode snapshot. Skrip menolak penimpaan input yang isinya berbeda. Periksa versi berkas sebelum menggantinya.

Skrip menghasilkan kredensial lokal ketika konfigurasi pertama kali dibuat. [.env.example](.env.example) hanya menunjukkan nama variabel dan port. Jangan menyalinnya sebagai konfigurasi kosong atau mengunggah `.env`, berkas autentikasi, volume, maupun hasil pencadangan.

## 3. Jalankan DAG dan verifikasi pemuatan

1. Buka [Airflow](http://localhost:8080) dengan akun `nhg` dan nilai `NHG_AIRFLOW_WEB_PASSWORD` dari konfigurasi lokal.
2. Aktifkan `nhg_pipeline` dan pilih **Trigger**. Ubah nilai bawaan `external_mode=api` menjadi `snapshot` untuk menggunakan seluruh berkas lokal. Biarkan `ingestion_only`, opsi simulasi, dan fallback bernilai `false` untuk eksekusi lengkap.
3. Periksa urutan `check_sources → booking_load → booking_verify → external_load → integrated_verify → ml_experiments`. Pastikan keenam tugas berhasil. Penjadwalan harian berlaku pukul 02.00 WITA dengan `catchup=False`.
4. Periksa objek dan manifest dalam bucket privat `nhg-raw` melalui [MinIO](http://localhost:9001). Cocokkan versi aktif dengan `summary.json` pada direktori eksekusi di `outputs/orchestration/`. Status `no_op` berarti isi sumber sudah sama dengan versi aktif.

Airflow mencoba ulang tugas yang gagal hingga dua kali dengan jeda awal 15 detik dan batas dua menit. Periksa log tugas serta `logs/orchestration.log`. Jika API gagal, periksa koneksi atau pilih snapshot yang sudah disiapkan. Jika PostgreSQL terputus, pulihkan layanan terlebih dahulu. Untuk kegagalan integritas atau transformasi, periksa checksum, skema, dan catatan karantina. Jalankan ulang setelah penyebabnya diperbaiki.

Gunakan PostgreSQL di `localhost:55432` (atau ubah `NHG_DB_PORT=15432` di `.env` jika port `55432` masuk rentang cadangan dinamis Windows Hyper-V), basis data `nhg`, dan akun `nhg_reader` untuk [validasi reservasi](sql/verify_booking.sql) dan [validasi eksternal](sql/verify_external.sql).

```sql
SELECT count(*) AS total, count(DISTINCT source_row_number) AS unik
FROM mart.booking_context;
```

Kedua nilai pada data acuan harus sama dengan 119.390. Selisih jumlah menunjukkan perlunya pemeriksaan kunci dan hasil penggabungan.

## 4. Latih dan evaluasi keempat model klasifikasi

Tahap `ml_experiments` menjalankan [klasifikasi terjadwal](src/classification_run.py). Jalankan perbandingan bertahap keempat model di bawah ini secara terpisah setelah DAG berhasil. Ulangi setiap kali versi reservasi berubah.

```powershell
docker compose exec -T -w /app airflow-scheduler /opt/airflow/nhg-venv/bin/python -m src.ml_kaggle_nitesh_replica --seed 42
```

Keempat model membaca `mart.booking_context` pada baris latih dan uji yang identik. Setelah 180 reservasi tanpa tamu dikeluarkan, pembagian acak menghasilkan 83.447 baris latih (70%) dan 35.763 baris uji (30%). Target positif mencakup pembatalan (`Canceled`) dan ketidakhadiran tamu (`No-Show`).

| Model | Akurasi | F1 kelas positif | ROC-AUC | Peran & interpretasi |
|---|---:|---:|---:|---|
| Regresi Logistik (23 fitur) | 79,76% | 67,06% | 0,8454 | Baseline linear (`StandardScaler`, tanpa tanggal status akhir) |
| Random Forest (23 fitur) | 82,64% | 72,43% | 0,9028 | Pembanding ensemble (`100` pohon, `max_depth=12`) |
| **CatBoost (23 fitur · Terpilih)** | **84,29%** | **76,91%** | **0,9101** | **Model operasional bebas kebocoran; diekspor ke `.cbm` untuk dasbor** |
| CatBoost (26 fitur · Uji Leakage) | 99,66% | 99,55% | 0,9999 | Tambahan tahun/bulan/hari status akhir membuktikan kebocoran target |

Akurasi 99,66% hanya berlaku untuk audit kebocoran target pada data historis dan tidak dipakai untuk prediksi reservasi baru. Pembagian acak juga belum menguji generalisasi ke periode mendatang. Simulasi prioritas konfirmasi pada dasbor menggunakan skor terpisah.

Buka `outputs/ml_kaggle_nitesh_replica/<waktu>/report.json` (beserta model biner `without_final_status_date.cbm`). Cocokkan `source`, `snapshots`, dan `split` sebelum membandingkan metrik, matriks konfusi, dan bobot fitur. Dasbor membaca laporan dan artefak model terbaru yang bersumber dari Data Mart.

## 5. Jalankan dan uji dasbor

```powershell
./scripts/setup-dashboard.ps1
docker compose --profile dashboard exec -T dashboard python -m dashboard.validate
./scripts/run-blackbox.ps1 -Mode apptest
```

Buka [Streamlit](http://localhost:8502). Cocokkan angka tanpa filter di **Overview** dengan hasil SQL. Periksa filter **Business Analytics**, evaluasi 4 model serta tab **Prediksi Reservasi** (6 preset siap pakai dan unggah CSV massal) di **Machine Learning**, serta rekomendasi dan status proses di **Insights & Pipeline**. Pengujian menghasilkan `outputs/validation_dashboard.json` (`14/14` kasus, status `verified`) serta `outputs/blackbox/blackbox_apptest_report.json` (`22/22` skenario Black Box lulus). Untuk menjalankan pengujian Black Box dengan tangkapan layar browser Chrome (Playwright), gunakan `./scripts/run-blackbox.ps1 -Mode playwright`.

Untuk menghentikan layanan tanpa menghapus volume, jalankan `docker compose --profile airflow --profile dashboard stop`. Untuk memulai kembali kontainer yang sama, gunakan `docker compose --profile airflow --profile dashboard start` lalu ulangi langkah 3–5 jika data berubah.

Lihat [integrasi eksternal](docs/integrasi-eksternal.md) dan [pencadangan serta pemulihan](docs/disaster-recovery.md) untuk pemeriksaan lanjutan.
