# Integrasi sumber eksternal NHG

Paket eksternal menyimpan satu versi cuaca, kalender dan INE yang dipublikasikan secara atomik.
Snapshot hotel tetap memiliki identitas tersendiri. Setiap baris mart konteks menampilkan snapshot hotel dan eksternal.

## Menjalankan

```powershell
<<<<<<< HEAD
.\scripts\setup-minio.ps1
.\scripts\setup-external.ps1
.\scripts\compose.ps1 build minio pipeline
.\scripts\compose.ps1 run --rm pipeline
.\scripts\compose.ps1 run --rm --entrypoint python pipeline -m src.external_pipeline --mode api
```

MinIO menyimpan berkas asli di bucket privat `nhg-raw` pada volume `nhg_minio`.
Konsol lokal tersedia di `http://127.0.0.1:9001`. Akun admin adalah `nhg-minio-admin` dan kata sandinya disimpan di `.env`.
Airflow dan layanan `pipeline` memakai akun `nhg-ingestion`. Dashboard tetap membaca mart PostgreSQL.
Untuk eksekusi melalui Airflow, bangun ulang image dengan `compose.ps1 --profile airflow build minio airflow-scheduler`,
lalu jalankan layanan Airflow melalui Compose. Buat DAG run baru setelah perubahan ingestion.

Mode bawaan DAG adalah `api` dengan fallback nonaktif. Setiap DAG run baru meminta Open-Meteo dan Nager.Date.
`check_sources` mengarsipkan `hotel.csv` dan ketiga ZIP INE sebelum `booking_load` dan `external_load` membacanya.
Jika task eksternal dicoba ulang, respons API yang sudah berhasil diarsipkan pada run tersebut dibaca kembali dari MinIO.
Setiap objek diperiksa dengan SHA-256 dan ukuran. ID snapshot tetap ditentukan oleh isi dan sumber datanya.
Lokasi objek hasil run baru tercatat sebagai `s3://nhg-raw/...`. Arsip lokal lama tetap tersedia untuk penelusuran riwayat.
Paket API dan snapshot punya ID yang berbeda. Hasil model dan proyeksi yang terikat ke paket snapshot bisa perlu dipublikasikan ulang setelah beralih ke paket API.

=======
.\scripts\setup-external.ps1
.\scripts\compose.ps1 build pipeline
.\scripts\compose.ps1 run --rm --entrypoint python pipeline -m src.external_pipeline --mode snapshot
.\scripts\compose.ps1 run --rm --entrypoint python pipeline -m src.external_pipeline --mode api
.\scripts\compose.ps1 run --rm --entrypoint python pipeline -m src.validate_external
```

>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
Mode snapshot membaca lima berkas pengguna dari `data/input/external`, mengarsipkannya di raw zone,
dan mengekstrak 1.586 observasi cuaca, 51 entri libur, dan 52 nilai INE.
Mode API mengambil dua lokasi Open-Meteo serta kalender Portugal 2015, 2016, dan 2017.
ZIP INE tetap berasal dari pengguna pada kedua mode.
Setiap mode yang berhasil menjadi paket eksternal aktif. Mode terakhir yang berhasil menentukan isi mart.
Pengujian penerimaan mengembalikan mode snapshot pengguna sebagai acuan akhir yang dapat diulang.
<<<<<<< HEAD
Jalankan `compose.ps1 run --rm --entrypoint python pipeline -m src.validate_external` untuk pengujian itu.
=======
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935

```powershell
.\scripts\compose.ps1 run --rm --entrypoint python pipeline -m src.external_pipeline --mode api --allow-snapshot-fallback
.\scripts\compose.ps1 run --rm --entrypoint python pipeline -m src.external_pipeline --mode snapshot --reprocess
```

API memakai timeout 20 detik per permintaan dan maksimal tiga percobaan, dengan jeda terbatas.
Tanpa opsi fallback, kegagalan API mempertahankan paket aktif dan run dicatat gagal.
Dengan opsi tersebut, fallback dilabeli `snapshot_fallback` beserta penyebabnya pada manifest, log, dan audit.
Respons API disimpan sebagai JSON asli beserta endpoint, parameter, koordinat, satuan, HTTP status, dan waktu.
Variasi metadata respons API dapat menghasilkan checksum baru meskipun nilai observasinya sama.
Snapshot identik menghasilkan `no_op`; `--reprocess` membangun ulang versi tersebut secara transaksional.

## Desain data

- `dwh.fact_weather_daily` memiliki grain paket versi, lokasi perwakilan, dan tanggal. Suhu memakai Celsius,
  hujan mm, dan angin km/jam. Lokasi hotel merupakan asumsi studi kasus.
- `dwh.calendar_holiday` mempertahankan semua event, jenis Public/Optional/lainnya, serta cakupan global/regional.
  Metadata subdivisions dari API dipertahankan. Tujuh entri regional dalam periode kedatangan belum dipetakan ke hotel.
- `dwh.fact_tourism` memiliki grain paket versi, indikator, bulan, wilayah PT dan kategori Total da hotelaria.
  Nilai sumber dalam ribuan dipertahankan bersama nilai setelah pengali 1.000.
<<<<<<< HEAD
- MinIO menyimpan CSV, ZIP, dan JSON asli. Pipeline memeriksa ukuran dan checksum sebelum membacanya.
- PostgreSQL menerima hasil pembacaan sebelum validasi bisnis. `staging.booking` menyimpan satu baris per reservasi dengan
  atribut teks, `snapshot_id`, dan nomor baris. `staging.external_record` menyimpan observasi cuaca, kalender, dan INE.
  Pada pemuatan baru, `raw_snapshot_id` merujuk ke berkas atau respons API asal dan `raw_record_number` menunjukkan posisi
  observasi di sumber. Untuk INE, nama tabel dalam ZIP tersimpan di atribut `source_table`.
- Transformasi membaca baris dari staging. Data yang lolos masuk ke `curated.booking` atau `curated.external_record`,
  sementara baris bermasalah masuk ke tabel audit. Run Airflow mencatat jumlah baris staging di laporan verifikasi.
=======
- `staging.external_record` menyimpan hasil pembacaan sumber. `curated.external_record` menyimpan bentuk tervalidasi.
  Sumber asli tetap tersedia di raw zone.
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
- `audit.external_bundle`, `audit.source_snapshot`, `audit.pipeline_run` dan manifest mencatat hubungan sumber hingga mart.
  Source snapshot memiliki checksum dan ukuran yang cocok dengan berkas raw yang dirujuk.

Kesalahan struktur, kunci duplikat, nilai/rentang invalid, satuan berubah atau cakupan yang tidak lengkap
menahan publikasi seluruh paket. Baris yang gagal dicatat pada `audit.quarantine_external`.
Data valid dan snapshot sebelumnya tetap tersedia. Fakta, rekonsiliasi dan aktivasi versi berjalan dalam satu transaksi.
Advisory lock yang sama dengan pipeline hotel mencegah benturan pemuatan.

Parser INE membaca encoding UTF-8 atau CP1252, menangani spasi dalam angka dan trailing kolom kosong,
serta memilih bagian Hóspedes/Dormidas secara eksplisit. Tabel 2015 memakai bagian HOTELARIA/TOTAL,
sedangkan 2016 dan 2017 memakai Total da hotelaria. Bagian tingkat hunian dan subtotal lainnya tidak masuk seri terpilih.
Nomor baris asal CSV, nama tabel, bagian, dan nama arsip disimpan pada fakta.

## Mart

`mart.booking_context` mempertahankan satu baris per reservasi dan seluruh flag kualitas hotel.
Cuaca kedatangan serta cuaca pada tanggal pembatalan digunakan untuk analisis retrospektif.
Penanda kalender membedakan hari libur nasional Public dari Optional.
Jumlah tanggal libur selama masa inap menghitung interval kedatangan sampai sebelum pulang,
serta mengagregasikan event kalender lebih dahulu agar tidak menggandakan reservasi.
Kolom coverage membedakan data tidak tersedia dari nilai nol atau bukan hari libur.
Tanggal pesan yang berada sebelum 2015 dan cuaca sebelum Juli 2015 memerlukan cakupan sumber tambahan.

`mart.hotel_market_monthly` memiliki satu baris per hotel dan bulan, dengan agregasi hotel sebelum join INE.
Seri pasar tetap berlabel nasional Portugal. Indeks memakai bulan pertama pada seri sebagai dasar 100.
Jumlah reservasi dan malam per reservasi memiliki definisi berbeda dari jumlah tamu dan malam INE.
Gunakan `mart.tourism_monthly` untuk KPI nasional agar angka pasar tidak dijumlahkan kembali lintas hotel.

Feature mart ML akan disusun pada tahap pemodelan dengan daftar fitur yang diaudit.
Cuaca aktual serta statistik INE yang terbit kemudian digunakan sebagai analitik historis.
Kalender adalah kandidat fitur tambahan, dengan batas ketersediaan informasi tetap perlu dijelaskan.

## Hasil pemeriksaan sumber dan batasannya

Pada 16 November 2026, lima pengambilan API aktual berhasil dengan HTTP 200.
Open-Meteo diminta dengan model ERA5 dan timezone Europe/Lisbon sebagai keputusan implementasi yang eksplisit.
Model dan timezone ekstraksi CSV pengguna tidak disertakan dalam file tersebut.
Sebanyak 1.585 dari 1.586 baris cuaca berbeda pada setidaknya satu nilai antara kedua versi.
Versi API dan snapshot tetap terpisah. Perbedaan ini tidak digunakan untuk menyimpulkan salah satu sumber salah.

Tanggal, nama, jenis dan cakupan 51 libur cocok antara API dan snapshot ketika keduanya dibaca sebagai UTF-8.
Tidak ditemukan karakter pengganti Unicode U+FFFD pada snapshot kalender.
Parser menyediakan flag `replacement_character_in_name` jika masalah tersebut muncul pada versi berikutnya.

Seluruh 119.390 reservasi memperoleh cuaca kedatangan dan cakupan kalender.
Sebanyak 2.350 pembatalan memiliki tanggal perubahan status di luar cakupan cuaca Juli 2015 sampai Agustus 2017.
Kolom cuacanya tetap NULL dengan penanda ketersediaan false.
Analisis pengaruh cuaca terhadap pembatalan perlu menggunakan kelompok reservasi yang masih aktif
pada awal jendela pengamatan dan mempertimbangkan cakupan tanggal tersebut.

## Bukti dan referensi

Hasil setiap run ada di `outputs/external_run_<uuid>.json`; ringkasan terakhir di `outputs/latest_external_run.json`.
Pengujian penerimaan ada di `outputs/validation_external.json` dan perbandingan sumber di `outputs/external_source_comparison.json`.
Kueri manual untuk akun pembaca mart tersedia di `sql/verify_external.sql`.

- Open-Meteo Historical API: https://open-meteo.com/en/docs/historical-weather-api
- Nager.Date API dan cakupan wilayah: https://github.com/nager/Nager.Date

Tahap selanjutnya adalah orkestrasi Airflow yang memanggil pipeline hotel dan eksternal melalui dependensi keberhasilan.
