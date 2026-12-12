# Handoff Proyek UAS BI

Catatan per 10 Desember 2026 untuk melanjutkan pengembangan dashboard Nusantara Hospitality Group di `C:\UAS BI`.

## Posisi pekerjaan

- [Ringkasan Kinerja lengkap](http://localhost:8502/) menjadi tampilan awal. Gunakan halaman ini untuk mengambil tangkapan layar dan mendata visual sebelum merombak desain.
- [Overview yang lebih ringkas](http://localhost:8502/?tampilan=baru) dapat dibuka lewat parameter URL. Gunakan tampilan ini sebagai titik awal untuk perombakan berikutnya.
- Dashboard memiliki menu **Ringkasan Kinerja**, **Analisis Bisnis**, **Evaluasi Model**, dan **Insight**. **Status Data** berada di sidebar.
- Pengecekan terakhir pada 10 Desember 2026 menunjukkan Streamlit dan Airflow merespons HTTP 200. Mart `mart.dashboard_booking` berisi **119.390 reservasi** dari City Hotel dan Resort Hotel dengan periode kedatangan Juli 2015 sampai Agustus 2017.

## Cadangan di GitHub

Versi dashboard saat ini sudah dikirim ke GitHub pada commit `2d79daf`. Cadangan mencakup perubahan dan aset di folder `dashboard/`. Branch kerja lokal masih `main`, dengan perubahan pipeline, SQL, konfigurasi Docker, dan dokumen pendukung yang masih tersimpan di folder kerja. Untuk menjalankan salinan di perangkat lain, siapkan kembali Data Mart dan dependensinya agar semua panel dapat menampilkan data. Kredensial `.env`, sumber data lokal, keluaran eksperimen, dan cadangan database dikelola di luar branch ini. [Branch cadangan `codex/dashboard-backup-2026-12-10`](https://github.com/Melonismee/UAS-BI/tree/codex/dashboard-backup-2026-12-10)

## Menjalankan proyek

Nyalakan Docker Desktop. Dari PowerShell di folder `C:\UAS BI`, jalankan perintah berikut untuk lingkungan yang sudah disiapkan.

```powershell
docker compose --profile airflow --profile dashboard up -d --wait
docker compose --profile airflow --profile dashboard ps
```

| Layanan      | Alamat                                   |
| ------------ | ---------------------------------------- |
| Streamlit BI | [localhost:8502](http://localhost:8502/) |
| Airflow      | [localhost:8080](http://localhost:8080/) |
| Konsol MinIO | [localhost:9001](http://localhost:9001/) |

Untuk instalasi baru atau pembuatan ulang Data Mart, ikuti [petunjuk setup](README.md). Airflow menjalankan DAG `nhg_pipeline` setiap hari pukul 02.00 WITA sesuai konfigurasi. Saat memicu DAG secara manual, gunakan `external_mode=snapshot` untuk arsip lokal atau `external_mode=api` untuk mengambil cuaca dan hari libur dari API. Data INE menggunakan arsip lokal.

## Inventaris Ringkasan Kinerja

| Kelompok             | Visual dan indikator yang tersedia                                                                                                                                                  |
| -------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Kinerja hotel        | Perkiraan penjualan kamar, malam menginap, tarif rata-rata per malam, tingkat pembatalan, tren penjualan, perbandingan hotel, serta batang bertumpuk penjualan per bulan dan tahun. |
| Tamu dan pemesanan   | Lima pasar terbesar, peta asal tamu, porsi pesanan per segmen, malam menginap per kanal, hari kedatangan, dan rata-rata jumlah tamu per bulan.                                      |
| Kamar dan tarif      | Malam menginap dan tarif per bulan, sebaran tarif per orang, serta sebaran lama menginap.                                                                                           |
| Pembatalan dan model | Hasil akhir pesanan, tingkat pembatalan per bulan, malam yang dibatalkan mendadak, dan visual ketepatan prediksi CatBoost per hotel.                                                |
| Data eksternal       | Tarif kamar dan suhu per bulan, lama menginap dibanding hotel di wilayahnya berdasarkan data INE, serta perbandingan jumlah pesanan saat libur.                                     |

Perkiraan penjualan kamar dihitung dari tarif per malam dikali jumlah malam pada reservasi yang selesai menginap. Klasifikasi memprediksi pembatalan reservasi. Visual CatBoost di Ringkasan Kinerja memakai hasil uji historis **CatBoost + profil dan agen** per hotel. Di Evaluasi Model, eksperimen yang memakai tanggal status akhir perlu diberi konteks karena informasi tersebut baru tersedia setelah pemesanan.

## Melanjutkan perombakan dashboard

1. Ambil tangkapan layar dari Ringkasan Kinerja lengkap, lalu gunakan inventaris di atas untuk menentukan visual yang masuk ke Overview ringkas.
2. Mulai dari Overview. Pertahankan tema gelap dengan aksen biru, ungu, dan hijau pastel, serta gunakan judul dan keterangan singkat.
3. Pertahankan filter dan interaksi grafik. Saat mengubah tata letak, uji ulang klik negara dan segmen, pemilihan tahun pada grafik penjualan, serta cara kembali ke tampilan semua data. Periksa juga tooltip dan ukuran panel yang berdampingan.
4. Buka kedua versi Overview setelah perubahan. Pastikan tampilan lengkap tetap bisa dipakai sebagai rujukan selama proses perombakan.

## Berkas rujukan

- [dashboard/app.py](dashboard/app.py) untuk navigasi, filter, dan akses ke dua versi Overview.
- [dashboard/views.py](dashboard/views.py) dan [dashboard/theme.css](dashboard/theme.css) untuk tata letak, grafik, dan tema.
- [dashboard/evaluation.py](dashboard/evaluation.py) dan [dashboard/data.py](dashboard/data.py) untuk evaluasi model dan pengambilan data dari mart.
- [compose.yaml](compose.yaml), [dags/nhg_pipeline.py](dags/nhg_pipeline.py), dan [sql/004_dashboard.sql](sql/004_dashboard.sql) untuk layanan, orkestrasi, dan definisi mart dashboard.
- [docs/disaster-recovery.md](docs/disaster-recovery.md) untuk backup dan pemulihan. Berkas laporan Word berada di [dokument/01-Laporan](dokument/01-Laporan/).
- [dashboardbefore/] merupakan gambar dari dashboard awal
