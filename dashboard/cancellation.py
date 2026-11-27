<<<<<<< HEAD
"""Evaluasi klasifikasi dari snapshot Data Mart yang aktif."""
from zoneinfo import ZoneInfo

import psycopg
import streamlit as st

from dashboard.cancellation_benchmark import show_benchmark, show_methodology, show_priorities
from dashboard.data import classification_state


@st.fragment(run_every=30)
def show_cancellation():
    try:
        latest, published = classification_state()
    except psycopg.Error:
        st.warning("Hasil klasifikasi belum dapat dibaca dari PostgreSQL. Halaman ini akan mencoba lagi dalam 30 detik.")
        return
    if latest and latest["status"] == "failed":
        st.warning("Pembaruan klasifikasi gagal. Periksa tugas ml_experiments di Airflow.")
    elif latest and latest["status"] == "running":
        st.info("Airflow sedang melatih model untuk data ini.")
    if not published:
        st.info("Hasil pengujian untuk versi data ini belum tersedia.")
        return
    finished = published["finished_at"].astimezone(ZoneInfo("Asia/Singapore"))
    st.caption(f"Hasil terakhir diterbitkan {finished:%d/%m/%Y %H:%M} WITA · Data Mart reservasi")
    report = published["report"]
    sections = ["Hasil pengujian", "Prioritas per model", "Cara kerja model"]
    section = st.segmented_control("Tampilan prediksi", sections, default=sections[0],
                                   key="prediction_view", label_visibility="collapsed")
    if section == sections[1]:
        show_priorities(report)
    elif section == sections[2]:
        show_methodology(report)
    else:
        show_benchmark(report)
=======
"""Model pembatalan, hasil pengujian, dan cara kerja eksperimen."""

import pandas as pd
import plotly.express as px
import streamlit as st

from dashboard.data import cancellation_evaluation, model_data
from dashboard.evaluation import BASE_MODEL_NAMES as NAMES, EVALUATION_NAMES, outcome_matrix, show_evaluation
from dashboard.model_priority import show_model_priority
from dashboard.views import cards, download, number, plot

ROLES = {"A_internal_logistic": "A · Model dasar", "B_calendar_logistic": "B · Tambah kalender",
         "C_calendar_forest": "C · Ganti algoritme"}


def load_cancellation(current):
    ml = current["ml"]
    if not ml or not ml["matches_current_sources"]:
        st.info("Belum ada hasil prediksi untuk data reservasi ini.")
        st.stop()
    return model_data(str(ml["run_id"]))


def methodology(report, evaluation):
    st.subheader("Apa yang diprediksi?")
    st.write("Setiap pesanan memiliki dua kemungkinan hasil: batal (1) atau selesai menginap (0). "
             "Karena hasilnya berupa kelas, proyek ini memakai klasifikasi. Pesanan berstatus no-show dikeluarkan.")
    st.markdown("**Sumber data** · Data mart PostgreSQL `mart.booking_ml_features` menggabungkan riwayat reservasi hotel dan kalender libur Portugal.")
    st.subheader("Model yang dibandingkan")
    descriptions = {
        "A_internal_logistic": "Regresi logistik memakai data reservasi sebagai pembanding awal.",
        "B_calendar_logistic": "Regresi logistik menambahkan kalender untuk menguji manfaat fitur hari libur.",
        "C_calendar_forest": "Random Forest memakai fitur B untuk menangkap interaksi, misalnya hubungan jarak pemesanan dan jenis hotel.",
    }
    for code, role in ROLES.items():
        st.markdown(f"**{role}** · {descriptions[code]}")
    if evaluation:
        st.write("CatBoost diuji dalam lima kombinasi, mulai dari data reservasi saja sampai gabungan kalender libur, "
                 "curah hujan, dan statistik pariwisata INE.")
        if evaluation.get("forest_settings"):
            st.write("Random Forest diuji dengan kalender libur, tambahan hujan, tambahan INE, serta gabungan hujan dan INE. "
                     "Keempatnya memakai konfigurasi pohon yang sama.")
    with st.expander("Fitur, penyiapan data, dan pelatihan", expanded=True):
        st.markdown(
            "- **Fitur reservasi.** Hotel, segmen, kanal pemesanan, tipe kamar yang dipesan, paket makan, "
            "hari antara pesan dan tiba, lama inap, serta jumlah dewasa, anak, dan bayi.\n"
            "- **Fitur turunan.** Bulan dan hari kedatangan, hari pemesanan, penanda libur saat kedatangan, "
            "serta jumlah tanggal libur nasional selama masa inap.\n"
            "- **Penyiapan data.** Angka kosong diisi median data latih dan diberi penanda kosong. Nilai numerik distandarkan. "
            "Kategori kosong diberi label Unknown lalu kategori diubah dengan one-hot encoding. Bobot kelas mengikuti konfigurasi hasil validasi.")
        audit = report["split_audit"]
        st.write(f'Urutannya mengikuti waktu pemesanan. Model belajar dari **{number(audit["train"]["rows"])}** pesanan awal. '
                 f'Pengaturan model dipilih menggunakan **{number(audit["validation"]["rows"])}** pesanan validasi. '
                 f'Model kemudian dilatih ulang pada **{number(audit["refit"]["rows"])}** pesanan dengan status yang sudah diketahui, '
                 f'lalu diuji pada **{number(evaluation["rows"] if evaluation else audit["test"]["rows"])}** pesanan yang lebih baru.')
        if evaluation:
            st.write("CatBoost memakai kategori secara langsung. Curah hujan diringkas dari jendela 7 dan 30 hari yang "
                     "berakhir tujuh hari sebelum pemesanan. Statistik INE memakai jeda 60 hari dari akhir bulan sebagai "
                     "perkiraan waktu publikasi. Nilai INE dari arsip tahunan dapat memuat revisi.")
    with st.expander("Pengaturan model dan cara membaca keluarannya"):
        for code, name in NAMES.items():
            result = report["experiments"][code]
            settings = ", ".join(f"{key} = {value}" for key, value in result["parameters"].items())
            settings += ", 200 pohon" if code.endswith("forest") else ""
            st.write(f'**{name}** · {settings}.')
        if evaluation:
            st.write("Pengaturan CatBoost dipilih berdasarkan ketepatan daftar prioritas pada validasi 2016.")
            for code, settings in evaluation["catboost_settings"].items():
                st.write(f'**{EVALUATION_NAMES[code]}** · Kedalaman {settings["depth"]}, {settings["iterations"]} pohon.')
        st.write("Skor risiko mengurutkan pesanan yang perlu diprioritaskan. Label prediksi dibandingkan dengan hasil "
                 "sebenarnya untuk menghitung metrik klasifikasi.")


def cancellation_model(registry, experiments, predictions):
    report = registry["report"]
    winner = registry["selected_experiment"]
    default_section = "Hasil pengujian" if st.query_params.get("bagian") == "hasil" else "Prioritas per model"
    section = st.segmented_control("Tampilan prediksi", ["Prioritas per model", "Hasil pengujian", "Cara kerja model"],
                                   default=default_section, key="prediction_view", label_visibility="collapsed")
    run_id = str(registry["run_id"])
    evaluation = cancellation_evaluation(run_id)
    if section == "Cara kerja model":
        methodology(report, evaluation)
        return
    if section != "Hasil pengujian":
        show_model_priority(run_id, evaluation, winner)
        return
    if evaluation:
        show_evaluation(evaluation, winner)
        return
    rows = []
    for row in experiments.to_dict("records"):
        t = row["test_metrics"]
        rows.append({"Percobaan": ROLES[row["experiment"]], "Model": NAMES[row["experiment"]], "Dipilih validasi": row["is_selected"],
                     "Accuracy uji": t["accuracy"],
                     "Precision uji": t["precision"], "Recall uji": t["recall"], "F1 uji": t["f1"], "ROC-AUC uji": t["roc_auc"]})
    names = list(NAMES)
    name = st.selectbox("Model yang ditampilkan", names, index=names.index(winner), format_func=NAMES.get, key="model")
    result = report["experiments"][name]
    metrics = result["test"]
    start = predictions.booking_date_estimated.min().strftime("%d/%m/%Y")
    end = predictions.booking_date_estimated.max().strftime("%d/%m/%Y")
    st.caption(f'Periode pemesanan pada data uji · {start}–{end}')
    cards([("Pesanan diuji", number(metrics["rows"]), NAMES[name]),
           ("Akurasi", f'{number(metrics["accuracy"] * 100, 1)}%', "Prediksi yang benar dari semua pesanan uji"),
           ("Precision pembatalan", f'{number(metrics["precision"] * 100, 1)}%', "Benar-benar batal dari semua yang diprediksi batal"),
           ("Recall pembatalan", f'{number(metrics["recall"] * 100, 1)}%', "Terdeteksi dari semua pesanan yang benar-benar batal")])
    left, right = st.columns(2)
    with left.container(border=True, key="cancel_comparison"):
        st.subheader("Perbandingan F1 pada data uji")
        st.caption("F1 merangkum precision dan recall pembatalan. Semakin tinggi, semakin baik.")
        comparison = pd.DataFrame(rows).sort_values("F1 uji")
        fig = px.bar(comparison, x="F1 uji", y="Model", orientation="h",
                     text=comparison["F1 uji"].map(lambda v: number(v * 100, 1) + "%"),
                     labels={"F1 uji": "F1 pembatalan", "Model": ""})
        fig.update_traces(marker_color=["#51998B" if model == NAMES[name] else "#BBC9DC" for model in comparison["Model"]],
                          textposition="outside", cliponaxis=False)
        fig.update_xaxes(range=[0, 1.05], tickformat=".0%")
        plot(fig, "cancel_test_f1", 250)
        baseline = report["experiments"]["A_internal_logistic"]["test"]["f1"]
        calendar = report["experiments"]["B_calendar_logistic"]["test"]["f1"]
        best = max(rows, key=lambda row: row["F1 uji"])
        st.caption(f'F1 Regresi Logistik berubah dari {number(baseline * 100, 1)}% menjadi {number(calendar * 100, 1)}% '
                   f'setelah kalender ditambahkan dan pengaturannya dipilih ulang. F1 uji tertinggi diraih {best["Model"]}.')
    with right.container(border=True, key="cancel_outcomes"):
        st.subheader("Prediksi dan hasil sebenarnya")
        st.caption(f'Data uji · {NAMES[name]}')
        outcome_matrix(metrics)
    with st.expander("Hubungan skor risiko dengan pembatalan sebenarnya"):
        st.subheader("Skor model dan pembatalan aktual")
        selected = predictions[predictions.experiment == name].copy()
        selected["risk_band"] = pd.cut(selected.probability, bins=[i/10 for i in range(11)], include_lowest=True)
        calibration = selected.groupby("risk_band", observed=True).agg(
            mean_score=("probability", "mean"), actual_rate=("target", "mean"), rows=("target", "size")).reset_index()
        calibration["risk_band"] = calibration.risk_band.astype(str)
        fig = px.scatter(calibration, x="mean_score", y="actual_rate", size="rows", hover_data=["risk_band", "rows"],
                         labels={"mean_score": "Rata-rata skor risiko", "actual_rate": "Reservasi yang akhirnya batal"})
        fig.add_scatter(x=[0, 1], y=[0, 1], mode="lines", line=dict(color="#aab8b9", dash="dash"), name="Acuan y = x")
        fig.update_xaxes(tickformat=".0%")
        fig.update_yaxes(tickformat=".0%")
        plot(fig, "score_actual")
        st.caption("Titik yang lebih besar mewakili lebih banyak pesanan. Titik di atas garis berarti lebih banyak pesanan batal daripada yang diperkirakan dari skornya.")
    with st.expander("Nilai evaluasi dan cara pengujian"):
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", column_config={
            key: st.column_config.NumberColumn(format="%.4f") for key in rows[0] if key.endswith("uji")})
        st.caption("Precision menunjukkan seberapa sering prediksi batal benar. Recall menunjukkan bagian pembatalan yang dikenali.")
        st.write("ROC-AUC mengukur seberapa baik skor mengurutkan pesanan yang batal di atas pesanan yang menginap.")
        download(pd.DataFrame(rows), "Unduh perbandingan model", "nhg_evaluasi_model.csv", "model_csv")


>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
