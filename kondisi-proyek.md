# Kondisi Proyek UAS BI Nusantara Hospitality Group

Pemeriksaan 10 Desember 2026. Folder kerja `C:\UAS BI`.

Proyek menganalisis kinerja City Hotel dan Resort Hotel serta memprediksi pembatalan reservasi. Pipeline, basis data analitik, dashboard, dan pengujian klasifikasi sudah tersedia. Pekerjaan yang masih terbuka mencakup perombakan Overview, penyelarasan hasil model di laporan, bukti skalabilitas, dan berkas pengumpulan.

## 1. Layanan dan akses

| Layanan | Kondisi saat diperiksa |
| --- | --- |
| Streamlit BI | Berjalan di [localhost:8502](http://localhost:8502/). Pemeriksaan kesehatan memberi respons `ok`. |
| Airflow | Berjalan di [localhost:8080](http://localhost:8080/). API, scheduler, dan pemroses DAG merespons. Compose proyek tidak menjalankan layanan triggerer. |
| PostgreSQL | Berjalan. Kueri ke `mart.dashboard_booking` mengembalikan 119.390 reservasi. |
| MinIO | Container berjalan. Konsol tersedia di [localhost:9001](http://localhost:9001/). |

Jalankan dari PowerShell setelah Docker Desktop aktif. Petunjuk instalasi pertama dan konfigurasi sumber ada di [README proyek](README.md).

```powershell
docker compose --profile airflow --profile dashboard up -d --wait
docker compose --profile airflow --profile dashboard ps
```

## 2. Sumber data dan pipeline

| Sumber | Format dan cakupan |
| --- | --- |
| Hotel Booking Demand | CSV, 119.390 reservasi City Hotel dan Resort Hotel. Periode kedatangan 1 Juli 2015 sampai 31 Agustus 2017. |
| Open-Meteo | Respons JSON API cuaca historis. Hasil muat terakhir mencatat 1.586 baris cuaca. |
| Nager.Date | Respons JSON API hari libur Portugal. Hasil muat terakhir mencatat 51 baris. |
| INE Portugal | Arsip ZIP statistik pariwisata. Hasil muat terakhir mencatat 52 baris pada seri pembanding bulanan. |

Airflow menjalankan batch harian pukul 02.00 WITA lewat DAG `nhg_pipeline`. Pengambilan API dapat dipilih dengan `external_mode=api`, sedangkan `external_mode=snapshot` membaca arsip lokal. INE menggunakan arsip lokal pada kedua mode. [DAG](dags/nhg_pipeline.py) · [Integrasi sumber eksternal](docs/integrasi-eksternal.md)

| Tahap | Implementasi | Bukti |
| --- | --- | --- |
| Ingestion dan Raw | Skrip Python mengarsipkan CSV, ZIP, dan JSON asli di bucket MinIO `nhg-raw`. Manifest menyimpan sumber, waktu, ukuran, dan checksum agar proses bisa dilacak dan diulang. | [Kode penyimpanan raw](src/raw_storage.py) · [Ringkasan muat eksternal](outputs/latest_external_run.json) |
| Staging | PostgreSQL menyimpan atribut sumber dan nomor baris. Uji menunjukkan 119.390 baris reservasi cocok dengan atribut CSV yang diarsipkan. | [Uji staging](outputs/validation_staging.json) |
| Transform dan Curated | Python dan PostgreSQL mengubah tipe, memeriksa nilai wajib dan tanggal, menandai anomali, serta menyiapkan atribut seperti tanggal pemesanan estimasi dan total malam. Baris identik ditandai dan dipertahankan karena sumber tidak mempunyai ID reservasi asli yang membuktikan duplikasi transaksi. Baris yang gagal aturan dapat dikarantina. | [Pipeline reservasi](src/booking_pipeline.py) · [Uji curated](outputs/validation_curated.json) |
| Load, Data Warehouse, dan Data Mart | PostgreSQL memuat fakta dan dimensi, lalu menyediakan mart untuk KPI, analisis, dan fitur ML. Uji rekonsiliasi mencatat jumlah serta nilai yang cocok antara curated dan warehouse untuk empat kelompok data. | [Definisi mart dashboard](sql/004_dashboard.sql) · [Uji load](outputs/validation_load.json) |

Keberagaman data terlihat dari CSV, respons JSON API, dan arsip ZIP. Volume yang sudah teruji adalah skala dataset proyek. Frekuensi pembaruan adalah batch harian pada sumber historis. Sistem lokal belum terhubung ke aliran pemesanan hotel berjalan.

## 3. Kualitas data, kegagalan, dan pemulihan

- **Quality gate.** Pipeline memeriksa sumber, jumlah data, tipe, aturan bisnis, dan konsistensi antar tahap. Hasil pemeriksaan dicatat pada skema `audit`. Uji kegagalan transform menunjukkan staging tetap tersedia untuk penelusuran. [Uji staging](outputs/validation_staging.json) · [Uji curated](outputs/validation_curated.json)
- **Penanganan kegagalan.** DAG memakai dua percobaan ulang setelah percobaan awal, jeda bertahap, batas waktu, dan callback log. Bukti historis mencakup eksekusi normal, gangguan sementara yang pulih, kegagalan menetap, dan eksekusi ulang yang berhasil. [Uji Airflow](outputs/validation_airflow_progress.json)
- **Disaster recovery.** Skrip mencadangkan dump PostgreSQL dan objek MinIO. Uji pemulihan terisolasi pada 28 November 2026 mengembalikan 119.390 reservasi dan 32 objek mentah. Paket uji ada di `backups/`. Jadwal backup pukul 01.00 WITA, retensi 30 hari, dan salinan eksternal masih berupa rancangan operasional pada laptop ini. [Runbook](docs/disaster-recovery.md) · [Bukti pemulihan](outputs/validation_disaster_recovery.json)

## 4. Machine Learning

Fokus dashboard adalah klasifikasi pembatalan. Prediksi dipakai untuk memahami risiko dan untuk simulasi prioritas konfirmasi staf. Halaman Evaluasi Model membandingkan metode dan menampilkan metrik beserta hasil sebenarnya. Skrip forecasting tersimpan sebagai eksperimen terdahulu di [src/room_forecast_monthly.py](src/room_forecast_monthly.py).

| Pengujian | Model dan hasil utama | Cara membaca |
| --- | --- | --- |
| Uji berdasarkan waktu, 26.213 pesanan bertanggal pemesanan 2 Januari sampai 31 Agustus 2017 | Random Forest dengan ambang 0,3364 mencatat akurasi **64,30%**, precision **45,44%**, recall **75,76%**, F1 **56,81%**, dan ROC-AUC **0,7271**. CatBoost mencapai ROC-AUC **0,7313**. LightGBM terpilih pada validasi dalam benchmark ini. [Laporan uji waktu](outputs/ml_algorithm_benchmark/20261210T084819689208Z/report.json) | Ini pengujian yang lebih dekat dengan skenario menilai pesanan dari periode berikutnya. Periode uji yang sama dipakai lintas iterasi sehingga temuan akhirnya bersifat retrospektif. Hasil Random Forest dipakai untuk simulasi risiko berdasarkan data historis. |
| Uji historis acak berkelompok, 23.896 pesanan uji | CatBoost + profil dan agen terpilih pada validasi. Pada set uji, akurasi **70,70%**, precision **57,42%**, recall **80,89%**, F1 **67,16%**, dan ROC-AUC **0,8208**. Random Forest dasar memperoleh F1 **65,14%**. [Laporan seleksi model](outputs/ml_booking_model_selection/20261129T073945459523Z/report.json) | Baris sumber identik dikelompokkan saat membagi data. Hasil ini menjadi sumber visual CatBoost di Ringkasan Kinerja. Karena periode historis bercampur saat pembagian, angka ini menggambarkan uji internal pada data historis. |
| Replikasi eksperimen notebook, 35.763 pesanan uji | CatBoost menghasilkan akurasi **99,66%** saat fitur tanggal status akhir dipakai dan **84,29%** saat fitur tanggal itu dikeluarkan. Target replikasi memakai `is_canceled` dan mencakup no-show. [Laporan replikasi](outputs/ml_kaggle_nitesh_replica/20261129T070916230211Z/report.json) | Tanggal status akhir baru diketahui setelah pemesanan. Untuk keputusan operasional, gunakan evaluasi dengan fitur yang tersedia saat prediksi dan pembagian berbasis waktu. |

Untuk memenuhi arahan UAS, laporan perlu menunjukkan urutan **baseline → perubahan fitur atau algoritma → perbandingan → model terpilih** dalam protokol yang sama. Jelaskan fitur, target, preprocessing, rekayasa fitur, pembagian data, hyperparameter, dan makna metrik. Arah operasional saat ini mendasarkan simulasi risiko pada Random Forest, sedangkan Overview menampilkan evaluasi historis CatBoost. Selaraskan penjelasan keduanya di laporan agar pembaca memahami fungsi setiap hasil.

## 5. Dashboard

| Bagian | Isi saat ini |
| --- | --- |
| Ringkasan Kinerja | KPI penjualan kamar, malam menginap, tarif, dan pembatalan, dilengkapi filter, grafik interaktif, peta asal tamu, perbandingan hotel, visual CatBoost, serta konteks eksternal. [Versi lengkap](http://localhost:8502/) |
| Overview ringkas | Versi alternatif untuk perombakan. Tangkapan layar dan inventaris visual bisa diambil dari versi lengkap. [Versi ringkas](http://localhost:8502/?tampilan=baru) |
| Analisis Bisnis | Tamu dan kanal, pembatalan aktual, pasar Portugal, simulasi risiko, serta pola kamar dan waktu pemesanan. |
| Evaluasi Model | Metrik dan perbandingan model, serta prediksi versus hasil sebenarnya. Bukti yang dibaca berasal dari Data Mart dan laporan eksperimen lokal. |
| Insight dan Status Data | Insight bisnis mengikuti pilihan data. Status Data berada di sidebar untuk memeriksa kondisi pipeline dan pembaruan. |

Perkiraan penjualan kamar dihitung dari tarif per malam dikali jumlah malam pada reservasi yang selesai menginap. Perhitungan laba atau rugi memerlukan data biaya dan pembukuan. Rincian visual dan arahan desain ada di [handoff dashboard](handoff.md).

## 6. Laporan dan pengumpulan

Pemeriksaan draf Word menunjukkan subbab 2.3 sampai 2.6 sudah berisi sumber data, arsitektur, ingestion, dan rancangan pipeline. Subbab 2.11 dan 3.8 berisi prosedur dan bukti disaster recovery. Diagram arsitektur, ingestion, pipeline, dan ETL tersedia sebagai gambar serta sumber PlantUML. [Draf laporan](dokument/01-Laporan/laporan%20uas%20bi.docx) · [Folder diagram](dokument/04-Diagram/) · [Arahan UAS](dokument/02-Panduan/arahan.md)

1. Lengkapi bagian laporan yang masih memakai panduan template, terutama **4.8 Hasil Uji Scalability dan Performance** dan **4.9 Dashboard BI dan Insight**. Untuk 4.8, bukti awal mencatat satu kueri dingin selama 2,073 detik pada ukuran data aktual. Uji beberapa ukuran data diperlukan untuk membahas pengaruh pertumbuhan volume. [Bukti uji dashboard](outputs/validation_dashboard.json)
2. Masukkan tangkapan layar dashboard final, alur penggunaan filter, hasil model, dan insight yang dapat ditindaklanjuti. Selaraskan angka serta nama model dengan protokol uji yang disebut.
3. Perbarui daftar isi, gambar, dan tabel melalui fitur referensi Word, kemudian ekspor PDF. PDF final dan presentasi final belum ditemukan di folder laporan yang diperiksa.
4. Siapkan presentasi maksimal 10 slide dan paket pengumpulan sesuai arahan. Sertakan PDF final, presentasi, dan tautan repositori yang dapat diakses dosen.

## 7. Git dan prioritas lanjut

Branch kerja lokal `main` masih memuat perubahan proyek yang belum di-commit. Cadangan GitHub commit `2d79daf` mencakup perubahan folder `dashboard/`. Perubahan pipeline, SQL, konfigurasi, dan dokumentasi tetap perlu ditinjau sebelum membuat snapshot Git untuk proyek secara menyeluruh. Simpan kredensial, dump, data mentah, dan artefak lokal di luar riwayat Git. [Branch cadangan dashboard](https://github.com/Melonismee/UAS-BI/tree/codex/dashboard-backup-2026-12-10)

Urutan pekerjaan terdekat adalah mendokumentasikan visual lama, merapikan Overview, menguji ulang interaksi, menyelesaikan isi laporan, lalu menyiapkan berkas pengumpulan.
