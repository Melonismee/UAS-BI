# Sistem BI Nusantara Hospitality Group

Tahap pertama membangun alur hotel.csv ke raw, staging, curated, warehouse, dan mart PostgreSQL.
Data reservasi merupakan snapshot historis dengan periode kedatangan Juli 2015 sampai Agustus 2017.
Catatan keputusan NHG dan handoff implementasi menjadi acuan pengembangan berikutnya.

## Menjalankan di Windows

Docker Desktop harus menjalankan Linux containers. Jalankan PowerShell dari folder proyek.
Wrapper PowerShell menemukan Docker CLI dan credential helper meskipun terminal belum membaca PATH baru.

```powershell
.\scripts\setup.ps1
.\scripts\compose.ps1 up -d --wait postgres
.\scripts\compose.ps1 build pipeline
.\scripts\compose.ps1 run --rm pipeline load
.\scripts\compose.ps1 run --rm pipeline verify
.\scripts\compose.ps1 run --rm --entrypoint python pipeline -m src.validate_booking
```

`setup.ps1` menyalin sumber asli ke `data/input/hotel.csv`, membuat direktori, dan menghasilkan tiga password acak pada `.env` apabila belum ada.
Jalankan `setup.ps1 -HotelSource 'C:\lokasi\hotel.csv'` untuk salinan sumber di lokasi berbeda.
File sumber pengguna tetap menjadi arsip acuan. `.env` dikecualikan dari Git dan Docker build context.
`.env.example` berisi nama pengaturan untuk instalasi baru.

Koneksi lokal PostgreSQL menggunakan `127.0.0.1:55432`, database `nhg`.
Role `nhg_admin` mengelola instance, `nhg_pipeline` memiliki schema proyek tanpa superuser,
dan `nhg_reader` hanya memperoleh akses SELECT ke mart. Password masing-masing ada dalam `.env`.
Healthcheck memakai `pg_isready`. Volume `nhg_postgres` disimpan di Docker Desktop.

```powershell
.\scripts\compose.ps1 ps
.\scripts\compose.ps1 logs --tail 40 postgres
.\scripts\compose.ps1 stop
.\scripts\compose.ps1 up -d --wait postgres
```

Perintah stop dan up mempertahankan data. Pertahankan volume proyek agar database tetap tersedia.
Script inisialisasi role dan schema berjalan pada volume PostgreSQL yang pertama kali dibuat.
Perubahan schema pada instalasi selanjutnya perlu diterapkan sebagai migrasi.

## Alur reservasi

1. Ingestion mengarsipkan file asli di `data/raw/hotel/<sha256>/hotel.csv` beserta `manifest.json`.
2. Setiap run direkam dalam `audit.pipeline_run`. Snapshot memakai SHA-256 file, nomor baris dimulai dari 1 setelah header.
3. `staging.booking` menyimpan seluruh 32 atribut asli dalam JSONB, termasuk representasi nilai kosong sumber.
4. Transformasi membentuk tanggal kedatangan, perkiraan tanggal pesan, tanggal status, total malam, dan waktu pembatalan.
5. Tipe, rentang, status, atribut wajib, serta hubungan status dengan is_canceled diperiksa. Baris yang melanggar masuk `audit.quarantine_booking` dengan alasannya. Jika tidak ada baris valid, publikasi ditahan.
6. Nilai children kosong tetap NULL, negara kosong dipetakan ke Unknown, serta missing agent/company tetap tercatat dalam atribut sumber. ADR negatif, ADR di atas ambang tinjauan 1.000, tamu nol, malam nol, dan baris identik diberi flag. Ambang ADR merupakan pilihan implementasi untuk telaah dan tidak menghapus baris.
7. Data valid masuk `curated.booking`, dimensi, dan `dwh.fact_booking`. Kunci asing memvalidasi relasi.
8. Rekonsiliasi sumber dengan mart dan aktivasi snapshot berjalan dalam satu transaksi. Kegagalan membatalkan perubahan warehouse serta mempertahankan snapshot aktif sebelumnya.

Advisory lock mencegah dua run hotel berjalan bersamaan. Snapshot aktif yang sama menghasilkan status `no_op`.
Gunakan `run --rm pipeline load --reprocess` untuk membangun ulang snapshot yang sama setelah memperbaiki aturan parser.
Versi file baru membentuk snapshot baru. Riwayat snapshot tetap tersedia dan mart hanya membaca satu snapshot aktif.
Baris sumber identik dipertahankan karena ID reservasi asli tidak tersedia.
Dimensi kategori menggunakan nilai unik yang stabil. Belum ada kebutuhan SCD Type 2 dari snapshot statis ini.

## Warehouse dan indikator

Grain `dwh.fact_booking` adalah satu baris sumber per snapshot, dengan identitas unik `(snapshot_id, source_row_number)`.
Dimensi awal mencakup tanggal, hotel, segmen, kanal distribusi, negara asal tamu, dan tipe kamar.
Tanggal digunakan dalam tiga peran: pesan turunan, kedatangan, serta perubahan status.
Pemetaan City Hotel ke Lisboa dan Resort Hotel ke Algarve/Faro merupakan asumsi studi kasus.
Seluruh atribut sumber tetap tersedia melalui `source_attributes` untuk pengembangan fitur selanjutnya.

`mart.booking_detail` menyajikan reservasi aktif, flag, dan atribut analitik.
`mart.booking_monthly` meringkas hotel, bulan kedatangan, segmen, dan kanal.
Canceled dibagi seluruh reservasi menjadi tingkat pembatalan deskriptif. No-Show dihitung terpisah.
Pembatalan mendadak berarti Canceled pada 0 sampai 7 hari sebelum kedatangan.
Malam yang dilepas adalah durasi pemesanan Canceled, dengan satuan malam per reservasi.
Pengukuran pendapatan hilang atau penjualan pengganti membutuhkan data tambahan.

## Verifikasi dan pemulihan transaksi

```powershell
.\scripts\compose.ps1 run --rm pipeline verify
.\scripts\compose.ps1 run --rm pipeline load
.\scripts\compose.ps1 run --rm pipeline load --fail-before-publish
.\scripts\compose.ps1 run --rm pipeline verify
```

Simulasi `--fail-before-publish` sengaja berakhir dengan kode gagal setelah insert fakta, sebelum aktivasi snapshot.
Pemeriksaan sesudahnya harus membuktikan bahwa data aktif dan KPI tetap cocok.
Kueri pemeriksaan manual tersedia di `sql/verify_booking.sql`.
Log berada di `logs/booking_pipeline.log`, laporan tiap run di `outputs/run_<uuid>.json`, dan ringkasan run terakhir di `outputs/latest_run.json`.
Status audit, flag kualitas, dan raw snapshot tetap dapat ditelusuri setelah kegagalan.
`src.validate_booking` memeriksa angka kontrol tetap sumber asli, no-op, rollback, sumber rusak,
serta penanganan NA dan baris identik. Ringkasan tersimpan di `outputs/validation_booking.json`.

Angka kontrol sumber asli: 119.390 reservasi, 43.017 Canceled, 1.207 No-Show, dan 75.166 Check-Out.
City Hotel 2016 memiliki 2.106 pembatalan mendadak yang melepas 5.884 malam, termasuk 3.969 malam Online TA.

Hasil eksekusi 16 November 2026: seluruh 119.390 baris diterima, nol baris dikarantina pada pemuatan yang telah diperbaiki,
dan 31.994 baris sumber identik dipertahankan. Empat nilai children yang ditulis NA disimpan sebagai NULL.
Pemuatan penuh yang berhasil memerlukan sekitar 20,8 detik di lingkungan ini; angka ini belum merupakan benchmark skalabilitas.
Pengujian source/mart, no-op, rollback sebelum publikasi, header rusak, dan penanganan nilai kosong serta baris identik lulus.
Mart tetap berisi 119.390 baris setelah container PostgreSQL dibuat ulang menggunakan volume yang sama.
Login TCP `nhg_reader` berhasil membaca mart, dengan hak akses schema dwh dan INSERT fakta bernilai false.

## Orkestrasi Airflow

Airflow memakai database metadata `nhg_airflow` dengan role tersendiri pada instance PostgreSQL proyek.
Database analitik tetap `nhg`. Layanan Airflow mencakup API server, scheduler dengan LocalExecutor,
serta DAG processor. Paralelisme dibatasi dua task dan satu run NHG aktif.
Dependensi ETL berjalan dalam virtual environment terpisah di image Airflow agar tidak berbenturan dengan paket Airflow.
Pipeline manual dan Airflow memakai UID container 50000. Langkah inisialisasi menyesuaikan kepemilikan
direktori data, log, dan outputs dari container sebelumnya agar penulisan artefak konsisten.

```powershell
.\scripts\setup-airflow.ps1
.\scripts\compose.ps1 --profile airflow build airflow-init
.\scripts\compose.ps1 --profile airflow up -d --wait airflow-api-server airflow-scheduler airflow-dag-processor
```

Buka `http://localhost:8080` dan login dengan username `nhg`.
Password ada pada `NHG_AIRFLOW_WEB_PASSWORD` di `.env`. File autentikasi lokal
`config/airflow/passwords.json` dibuat oleh setup dan dikecualikan dari Git serta Docker build context.
Simple Auth Manager digunakan untuk demo lokal. Port web hanya dipublikasikan pada loopback komputer ini.

DAG `nhg_pipeline` mengatur urutan berikut.

```text
check_sources -> booking_load -> booking_verify -> external_load -> integrated_verify -> ml_experiments
```

Setiap task memakai logika pipeline yang sama dengan perintah manual.
Task berikutnya menunggu keberhasilan task sebelumnya.
Retry maksimal dua kali dengan jeda awal 15 detik, exponential backoff, dan batas jeda dua menit.
Task memiliki timeout sepuluh menit, dan satu DAG run memiliki batas tiga puluh menit.
Jadwal harian adalah pukul 02.00 Asia/Singapore, setara WITA, dengan catchup nonaktif.
Untuk data historis, jadwal ini memeriksa dan memproses snapshot yang tersedia secara berkala.

Parameter Trigger DAG pada UI mencakup `external_mode` berupa snapshot atau api,
`allow_snapshot_fallback`, serta dua parameter simulasi pengujian yang secara default false.
`simulate_retry` menggagalkan percobaan pertama pemeriksaan sumber dan mengizinkan retry berikutnya.
`simulate_failure` menggagalkan pemeriksaan sumber sampai retry habis sehingga task downstream ditahan.
Kedua simulasi terjadi sebelum pemuatan data.
Untuk pemakaian normal, gunakan parameter simulasi false.

```powershell
.\scripts\compose.ps1 --profile airflow exec -T -w /app airflow-scheduler /opt/airflow/nhg-venv/bin/python -m src.validate_airflow
.\scripts\compose.ps1 --profile airflow logs --tail 40 airflow-scheduler
.\scripts\compose.ps1 --profile airflow stop airflow-api-server airflow-scheduler airflow-dag-processor
```

Pengujian menggunakan scheduler dan API aktual untuk empat kasus: normal, retry, kegagalan sumber,
dan run normal terakhir. Data dan KPI diperiksa setelah setiap kasus.
Ringkasan disimpan di `outputs/validation_airflow.json`.
Pada pengujian 16 November 2026, run normal dan retry berhasil, simulasi kegagalan menahan empat task downstream,
dan run terakhir menyelesaikan kelima task pada percobaan pertama dalam sekitar 18,3 detik.
Run terakhir menggunakan snapshot yang telah dimuat sehingga pemuatan berstatus no-op, disertai verifikasi data.
Jumlah reservasi tetap 119.390 pada seluruh kasus. Callback retry dan keberhasilan akhir tercatat.
Setelah tahap ML, DAG diperluas dengan task keenam `ml_experiments` setelah verifikasi integrasi.
Task ML memakai signature sumber dan protokol untuk menghasilkan no-op jika eksperimen yang sama sudah selesai.
Artefak per run berada di `outputs/orchestration/<hash-run-id>/`, berisi identitas run ETL,
snapshot sumber, dan hasil kontrol mart.
Log task tersedia melalui UI dan folder `logs/airflow`; callback retry/failure/success dicatat
di `logs/airflow/nhg_events.jsonl`. Callback ini mencatat kejadian secara lokal.

Untuk instalasi baru, jalankan setup hotel, setup eksternal, dan setup Airflow sebelum startup.
Setup database Airflow juga menangani volume PostgreSQL NHG yang sudah berisi data.
Perintah stop mempertahankan volume database dan seluruh riwayat eksekusi.

Referensi resmi Airflow untuk LocalExecutor, autentikasi lokal dan Docker:
https://airflow.apache.org/docs/apache-airflow/stable/core-concepts/executor/local.html
https://airflow.apache.org/docs/apache-airflow/stable/core-concepts/auth-manager/simple/index.html
https://airflow.apache.org/docs/apache-airflow/stable/howto/docker-compose/index.html

## Eksperimen machine learning

```powershell
.\scripts\compose.ps1 run --rm --entrypoint python pipeline -m src.ml_experiments --quota 100
.\scripts\compose.ps1 run --rm --entrypoint python pipeline -m src.validate_ml
.\scripts\compose.ps1 --profile airflow exec -T -w /app airflow-scheduler /opt/airflow/nhg-venv/bin/python -m src.validate_ml_airflow
```

Data berasal dari `mart.booking_ml_features`. Populasi Canceled dan Check-Out berjumlah 118.183 baris.
No-Show tetap tersedia pada analisis historis. Model tidak mengubah fakta reservasi.
Fitur internal mencakup hotel, segmen, kanal, tipe kamar yang dipesan, meal, lead time, total malam,
komposisi tamu serta atribut kalender hari/bulan pemesanan dan kedatangan.
Eksperimen A memakai Regresi Logistik internal. B menambahkan tiga fitur libur nasional,
yaitu Public saat kedatangan, Optional saat kedatangan, dan jumlah tanggal Public selama rencana masa inap.
C memakai Random Forest dengan fitur sama seperti B.
Imputasi, scaling dan one-hot encoding dipasang dalam Pipeline dan hanya di-fit pada data latih.
Kategori yang belum pernah dilihat dapat diproses melalui `handle_unknown=ignore`.

Audit publikasi sumber menemukan bahwa nilai atribut diekstrak relatif terhadap sehari sebelum kedatangan,
dan sebagian atribut dapat berubah setelah pemesanan. Karena itu, hasil merupakan evaluasi kelayakan pada snapshot historis.
Nilai awal saat pemesanan belum dapat direkonstruksi dengan pasti dari berkas ini.
ADR, deposit, negara tamu, status, tanggal status, jumlah perubahan, assigned room,
hari tunggu, permintaan khusus, parkir, ID agent/company dan riwayat tamu tidak digunakan sebagai prediktor.
Cuaca aktual serta statistik INE juga dikeluarkan dari model pemesanan.
Tanggal status hanya dipakai untuk target, audit label, dan pembentukan kandidat evaluasi yang masih aktif.
Sensitivitas pada reservasi tanpa perubahan tercatat turut dilaporkan.

| Split | Aturan | Baris |
| --- | --- | ---: |
| Train | Pesan sebelum 4 Juli 2016; status akhir diketahui sebelum cutoff tersebut | 54.033 |
| Validasi | Pesan 4 Juli–2 Oktober 2016; status akhir diketahui sebelum 2 Januari 2017 | 9.647 |
| Refit | Pesan dan status akhir sebelum 2 Januari 2017 | 82.197 |
| Uji | Pesan 2 Januari–2 April 2017 | 17.165 |

Pembagian mengikuti tanggal pesan turunan dan tidak menemukan baris sumber identik melintasi split.
Refit mencakup seluruh label historis yang sudah tersedia pada cutoff pengujian, termasuk validasi.
Label yang belum diketahui pada setiap cutoff dikeluarkan dan jumlahnya dicatat pada split audit.
Penanganan tersebut dapat mengubah distribusi kelas. Data berhenti pada kedatangan Agustus 2017,
sehingga permintaan yang lebih jauh dari batas sumber mengalami truncation.
Sensitivitas mengecualikan kedatangan Agustus dan membatasi lead time sampai 90 hari tersedia pada laporan.

Versi aktif 2.0 menguji 28 konfigurasi, meliputi regularisasi Regresi Logistik, kedalaman dan
ukuran daun Random Forest, jumlah fitur yang diperiksa per percabangan, serta bobot kelas.
Ambang dan model dipilih berdasarkan F1 tertinggi dengan syarat akurasi validasi minimal 70%.
Jika tidak ada konfigurasi yang lolos, pemilihan memakai akurasi validasi tertinggi.
Evaluasi ulang dilakukan pada periode uji yang sama dengan eksperimen awal. Random Forest + libur
mencatat akurasi uji tertinggi pada evaluasi ulang (64,84%). Dashboard menampilkan hasil run aktif.
Rincian run aktif tersedia di `outputs/latest_ml_run.json` dan `outputs/ml/<run-id>/report.json`.

### Eksperimen daftar telepon mingguan

Jalankan `python -m src.ml_priority` di lingkungan pipeline untuk membandingkan Regresi Logistik dan Random Forest pada kuota 100 pesanan per minggu untuk kedua hotel. Eksperimen membaca data mart dan menyimpan hasil terpisah dari model aktif dashboard.

Skor dihitung setelah hari pemesanan selesai. Model membandingkan fitur dasar, frekuensi pembatalan kelompok dari pesanan yang sudah selesai sebelum tanggal pesan, serta jumlah pesanan yang masuk pada hari itu untuk kedatangan yang sama. Setiap Senin simulasi mengambil pesanan minggu sebelumnya yang masih aktif dan belum tiba, mengurutkannya berdasarkan skor, lalu mengambil hingga 100. Skor yang sama diurutkan dengan hash nomor baris yang konsisten. Ketepatan daftar dihitung dari jumlah pesanan yang akhirnya batal dibagi jumlah pesanan yang dipilih.

Pemilihan menggunakan dua periode validasi tahun 2016 dengan tanggal selesai menginap yang direncanakan sebelum 2 Januari 2017. Aturan ini juga berlaku untuk pesanan yang batal agar pembatalan yang diketahui lebih awal tidak mendapat perlakuan khusus. Model terpilih dan model dashboard dilatih ulang memakai seluruh hasil yang diketahui sebelum 2 Januari 2017. Keduanya dinilai pada pemesanan 2 Januari–2 April dan 3 April–28 Mei 2017 tanpa pelatihan ulang di antaranya. Batas kedatangan Agustus 2017 membatasi pengamatan pesanan berjarak panjang, khususnya pada periode kedua.

Folder `outputs/phone_priority/<run-acuan>/<waktu-eksperimen>/` berisi pilihan yang dibekukan sebelum pengujian, model tersimpan, laporan, serta daftar prioritas historis setiap minggu. Nomor baris mengacu pada dataset hotel. Status akhir di daftar dipakai untuk evaluasi retrospektif.

### Eksperimen CatBoost

Dengan layanan Airflow lokal berjalan, pasang CatBoost di direktori sementara container dan jalankan eksperimen.

```powershell
docker compose exec -T airflow-scheduler /opt/airflow/nhg-venv/bin/pip install --target /tmp/nhg-catboost-pkgs catboost==1.2.8
docker compose exec -T -w /app airflow-scheduler /opt/airflow/nhg-venv/bin/python -c "import sys, runpy; sys.path.append('/tmp/nhg-catboost-pkgs'); runpy.run_module('src.ml_catboost', run_name='__main__')"
```

CatBoost menerima fitur kategori dari data mart secara langsung. Kategori kosong diisi `Unknown`. Lima kombinasi fitur dibandingkan: reservasi; reservasi dan kalender libur; kalender dengan tambahan curah hujan; kalender dengan tambahan INE; serta ketiga sumber eksternal sekaligus. Setiap kombinasi menguji kedalaman 4, 6, dan 8 dengan 180 atau 450 pohon. Nilai learning rate 0,06 dan regularisasi L2 5 dipakai di seluruh konfigurasi.

Curah hujan berasal dari data presipitasi ERA5 untuk Lisboa dan Algarve. Model memakai total 7 hari, total 30 hari, dan jumlah hari dengan presipitasi minimal 1 mm selama 30 hari. Kedua jendela berakhir tujuh hari sebelum pemesanan. Fitur INE mencakup jumlah tamu, malam menginap, dan perubahan bulanan malam menginap untuk Portugal. Bulan dipakai setelah jeda 60 hari dari akhir bulan sebagai pendekatan waktu publikasi. Arsip tahunan dapat memuat revisi atas angka yang pertama kali diumumkan. Nilai yang belum tersedia dibiarkan kosong selama pelatihan dan pengujian.

Konfigurasi dipilih melalui Precision@100 pada dua periode validasi 2016. Ambang klasifikasi dipilih terpisah berdasarkan F1 validasi. Kelima varian CatBoost kemudian dilatih ulang dan dievaluasi pada periode 2017 yang sama dengan eksperimen daftar telepon. `outputs/ml_catboost/<waktu-eksperimen>/report.json` memuat metrik seluruh pesanan uji, cakupan data eksternal, dan hasil daftar mingguan. Folder yang sama menyimpan model CatBoost dan contoh daftar telepon historis. Eksperimen ini berjalan di luar registry model aktif dashboard.

Tambahkan `--evaluate-2017 outputs/ml_catboost/<waktu-eksperimen>/report.json` pada perintah eksperimen untuk menghitung metrik gabungan dari pesanan 2017 dengan model tersimpan. Hasil `evaluation_2017.json` mencakup pesanan sejak tanggal batas pelatihan 2 Januari hingga akhir data pada Agustus. Kuota telepon tetap maksimal 100 per minggu.

Tambahkan `--publish` pada evaluasi gabungan untuk menyimpan hasil di `mart.cancellation_evaluation_2017` melalui pipeline. Dashboard menampilkan evaluasi gabungan pada tab **Hasil pengujian** ketika snapshot dan model pembanding cocok dengan registry aktif.

Publikasi juga menyimpan urutan semua kandidat setiap model di `mart.cancellation_priority_2017`. Tab **Prioritas per model** membandingkan daftar mingguan untuk kedua hotel atau satu hotel. Hasil historis dipakai untuk memeriksa daftar setelah urutan dibentuk.

`python -m src.ml_forest_external` di lingkungan pipeline membandingkan Random Forest + libur dengan varian hujan, INE, dan gabungan keduanya. Model memakai konfigurasi pohon yang sama dan ambang masing-masing dari validasi. Model dan laporan eksperimen tersimpan di `outputs/ml_forest_external/`.

Untuk menerbitkan ketiga varian tambahan, sertakan `--forest-report outputs/ml_forest_external/<waktu-eksperimen>/report.json` saat menjalankan `--evaluate-2017 ... --publish`. Pipeline membaca `threshold_comparison.json` di folder itu agar dashboard menampilkan hasil klasifikasi berdasarkan ambang F1 pada varian yang sudah diuji.

### Arsip eksperimen awal versi 1.0

Parameter LR yang diuji adalah C 0,1, 1, dan 10. Random Forest memakai 200 pohon, dua worker,
depth 12 atau tak dibatasi, dan minimum leaf 5 atau 20. Semua model memakai seed 42 dan class weight balanced.
Pemilihan parameter serta model memakai precision pada kuota mingguan validasi, dengan average precision sebagai tie-break.
Threshold klasifikasi ditentukan dari F1 validasi. Pilihan disimpan sebelum test diprediksi.
Setelah itu ketiga konfigurasi terpilih di-refit dan dievaluasi sekali pada populasi test yang sama.
Run dengan signature identik menghasilkan no-op dan memeriksa checksum artefak model.

| Eksperimen | F1 uji | ROC-AUC uji | Precision pada kuota 100/minggu | Pembatalan terdeteksi |
| --- | ---: | ---: | ---: | ---: |
| A Regresi Logistik internal | 0,5525 | 0,6877 | 35,54% | 462 |
| B Regresi Logistik + kalender | 0,5495 | 0,6844 | 36,00% | 468 |
| C Random Forest + kalender | 0,5846 | 0,7337 | 43,15% | 561 |
| Aturan lead time terpanjang | — | — | 33,08% | 430 |

Model B terpilih pada validasi, dengan precision kuota sekitar 74,23%.
Model C memiliki metrik uji lebih tinggi. Pilihan validasi tetap B agar hasil test tidak dipakai untuk memilih ulang.
Perubahan performa antarperiode menunjukkan perlunya evaluasi pada periode tambahan sebelum penggunaan operasional.
Tambahan kalender memberi peningkatan kecil pada precision kuota test dan tidak meningkatkan ROC-AUC atau F1 pada LR.

Skenario prioritas memakai 13 kohort minggu pemesanan dengan kuota 100 per minggu untuk kedua hotel bersama-sama.
Review diasumsikan pada Senin berikutnya. Kandidat harus belum tiba dan masih aktif setelah tanggal review,
berdasarkan tanggal status historis. Dari 17.165 reservasi uji, ada 12.068 kandidat, termasuk 2.858 pembatalan kemudian.
Model dan lead time masing-masing memilih tepat 1.300 kandidat.
Model B mencakup 1.816 malam pemesanan yang kemudian dibatalkan, sedangkan lead time mencakup 1.948 malam.
Peningkatan jumlah pembatalan terdeteksi tidak otomatis meningkatkan cakupan malam pemesanan.
Bootstrap berpasangan atas 13 minggu (2.000 resample, seed 42) memberi interval persentil 95%
untuk tambahan pembatalan yang terdeteksi model B terhadap lead time sebesar -8 hingga 88, dengan nilai teramati 38.
Interval deskriptif ini mencakup nol dan tidak membuktikan efek intervensi atau peningkatan yang pasti.
Kuota ini merupakan skenario kapasitas, dan skor pada daftar merupakan simulasi evaluasi historis.
Pengujian kuota 25, 50, 100 dan 200 serta rincian mingguan disimpan bersama hasil.

Model dan preprocessing tersimpan bersama dalam `models/<run-id>/*.joblib` dengan checksum.
Ringkasan tersedia di `outputs/latest_ml_run.json`, dan protokol, keputusan sebelum test, keanggotaan split,
prediksi, serta bobot fitur ada di `outputs/ml/<run-id>/`.
Validasi model tersimpan dan rekonsiliasi skor mart tersedia di `outputs/validation_ml.json`.
Uji scheduler enam task dan pemakaian ulang eksperimen tersedia di `outputs/validation_ml_airflow.json`.
Kontrak baca dashboard dapat diperiksa sebagai `nhg_reader` dengan `sql/verify_ml.sql`.
Database menyimpan model registry, metrik, split membership dan skor dalam schema analytics.
Dashboard dapat membaca `mart.ml_run`, `mart.ml_experiments`, dan `mart.ml_predictions` melalui akun pembaca.
`matches_current_sources` menandai apakah hasil masih sesuai snapshot aktif.
Joblib memuat objek Python dan digunakan hanya untuk artefak yang dihasilkan proyek ini serta diverifikasi checksum-nya.

Sumber definisi dataset dan batas atribut:
https://pmc.ncbi.nlm.nih.gov/articles/PMC6297060/
Referensi pipeline dan pencegahan kebocoran:
https://scikit-learn.org/1.5/common_pitfalls.html

## Dashboard Streamlit sesuai kebutuhan UAS

Dashboard berjalan lokal di **http://localhost:8501**, setelah mart hotel, integrasi eksternal,
dan eksperimen ML tersedia. Jalankan dari PowerShell pada folder proyek:

```powershell
.\scripts\setup-dashboard.ps1
.\scripts\compose.ps1 --profile dashboard exec -T dashboard python -m dashboard.validate
```

Untuk startup berikutnya, cukup `.\scripts\compose.ps1 --profile dashboard up -d --wait dashboard`.
Gunakan `--profile dashboard stop dashboard` untuk menghentikan dashboard tanpa menghapus data.
Docker Desktop harus sudah berjalan. Dashboard terikat pada loopback Windows port 8501.

Dashboard mengikuti bagian Dashboard dan Insight pada format UAS serta keputusan proyek NHG. Menu memakai tema pastel, grafik Plotly interaktif, dan rincian yang bisa dibuka.

| Menu | Isi |
| --- | --- |
| Ringkasan | Perkiraan penjualan kamar, jumlah malam menginap, tarif rata-rata dan malam yang batal mendekati kedatangan. |
| Analisis Bisnis | Pasar tamu menurut negara, segmen, kanal atau jenis pelanggan; tarif dan pola pesan; pembatalan dan skenario penawaran kembali menurut sisa hari; konteks INE, libur nasional dan cuaca. |
| Machine Learning | Prediksi pembatalan. Bandingkan model dan lihat pesanan yang akan diprioritaskan jika jumlah staf terbatas. |
| Proyeksi Penjualan | Proyeksi Ridge per hotel hingga Desember 2020, total semester, skenario eksternal, dan evaluasi aktual versus prediksi. |
| Insight & Rekomendasi | Grafik pasar asal dan temuan untuk manajemen, tim reservasi dan pemasaran. Panel Status Data menampilkan sumber, kualitas dan riwayat run. |

Filter historis memakai hotel dan tanggal kedatangan. Filter tambahan mencakup negara asal, segmen, kanal dan tipe kamar yang dipesan. Filter simulasi ML terpisah menurut hotel, minggu pemesanan dan jumlah pesanan yang bisa diperiksa.

Jalankan `python -m src.room_forecast_monthly` di lingkungan pipeline untuk memperbarui proyeksi bulanan
di `mart.room_forecast`. Targetnya adalah jumlah nilai kamar dari reservasi Check-Out menurut bulan
kedatangan. Bandingkan acuan bulan yang sama tahun lalu dengan Ridge musiman, Ridge + indikator libur
bulan yang sama tahun lalu, dan Ridge + libur + perubahan bulanan tamu serta malam menginap dari INE.
Pelatihan memakai bulan yang seluruh statusnya diketahui saat proyeksi diterbitkan. Imputasi median
dan standarisasi dipelajari dari data latih dan Ridge memakai alpha 4. Model dipilih berdasarkan MAE
validasi. Uji terpisah mulai dengan proyeksi 1 Maret 2017, dengan cakupan aktual hingga Agustus 2017.
Proyeksi dimulai 1 Oktober 2017 setelah status akhir untuk kedatangan Agustus tersedia pada September.
Ridge musim dan tren menjadi proyeksi utama, sementara Ridge + libur + INE menjadi skenario.
Setelah horizon enam bulan, kontribusi tambahan tren berkurang bertahap dengan bobot tahunan 50%.
Skenario eksternal memakai libur dari bulan sepadan yang sudah tercakup dan publikasi INE terakhir
yang tersedia pada tanggal simulasi. Total semester menjumlahkan enam bulan serta menandai cakupan
yang belum lengkap. Evaluasi semester memakai Semester II 2016 dan Semester I 2017 sebagai dua
simulasi historis. Nilai September 2017 berada di antara batas cakupan aktual dan awal proyeksi.

- Nilai kamar adalah proksi **ADR × total malam** pada Check-Out dengan ADR nonnegatif, dikelompokkan pada tanggal kedatangan. Jumlah malam tetap mengikuti seluruh Check-Out; ADR tertimbang memakai malam dengan tarif yang tercakup dalam proksi. Data ini tidak mencakup pembukuan.
- Peluang penawaran kembali memakai Check-Out historis dengan lead time maksimal sebesar sisa hari yang dipilih. Peluang kanal tidak menunjukkan penggantian satu kamar tertentu.
- INE tetap berlingkup nasional, kategori Total da hotelaria dan bulan utuh. Kedua hotel tampil sebagai seri terpisah. Analisis cuaca menggunakan hujan H−8 dan reservasi yang masih aktif pada awal jendela H−7; agregatnya bersifat deskriptif.

Dashboard membaca mart PostgreSQL dengan akun **nhg_reader**, transaksi read-only, dan cache berdasarkan snapshot. `sql/004_dashboard.sql` menambah atribut pasar dan proksi nilai.

Pengujian rekonsiliasi angka, filter, navigasi, simulasi, dan pesan saat database tidak tersedia tersimpan di `outputs/validation_dashboard.json`.

## Pengembangan berikutnya

Integrasi cuaca, kalender, dan INE sudah tersedia melalui `src.external_pipeline`, dengan fakta cuaca harian,
referensi kalender, fakta pariwisata, serta mart konteks reservasi dan pasar bulanan.
Petunjuk mode snapshot/API, pengujian, provenance dan batas interpretasinya ada di [integrasi eksternal](docs/integrasi-eksternal.md).
Orkestrasi Airflow sudah ditambahkan melalui DAG `nhg_pipeline`.
Eksperimen ML A/B/C sudah dijalankan dari data mart dan hasilnya tersedia pada schema analytics.
Dashboard Streamlit sudah terhubung ke mart dan hasil ML dengan pengujian interaksi.
Uji performa lengkap, backup dan restore merupakan tahap berikutnya. Direktori terkait telah disiapkan.

Dependensi Python dipin dalam `requirements.txt`. Image PostgreSQL dan Python dipin ke digest yang berhasil diunduh dan diuji.
Petunjuk PostgreSQL official image: https://hub.docker.com/_/postgres
Petunjuk healthcheck: https://www.postgresql.org/docs/17/app-pg-isready.html
