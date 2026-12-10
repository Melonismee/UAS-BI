"""Current classification benchmark and weekly priority simulation."""

from datetime import date

import pandas as pd
import plotly.express as px
import streamlit as st

from dashboard.evaluation import METRICS, outcome_matrix, percentage
from dashboard.views import CITY, LILAC, RESORT, cards, download, number, plot


MODELS = {
    "rf": "Random Forest",
    "lgbm": "LightGBM",
    "catboost": "CatBoost",
}
DISPLAY_SETTING = {"rf": "original", "lgbm": "validation_f1", "catboost": "validation_f1"}
LABELS = {"original": "Bawaan", "validation_f1": "Dipilih saat validasi"}
COLORS = {"Random Forest": RESORT, "LightGBM": CITY, "CatBoost": LILAC}


def setting_label(model, setting):
    return "Acuan proyek" if model == "rf" and setting == "original" else LABELS[setting]


def comparison_rows(report):
    rows = []
    for code, name in MODELS.items():
        for setting in LABELS:
            result = report["results"][code][setting]
            test = result["classification"]
            rows.append({
                "Model": name,
                "Setelan": setting_label(code, setting),
                "AUC latih": result["train"]["roc_auc"],
                "AUC validasi": result["validation"]["roc_auc"],
                "AUC uji": test["roc_auc"],
                "Akurasi": test["accuracy"] * 100,
                "Precision batal": test["precision"] * 100,
                "Recall batal": test["recall"] * 100,
                "F1": test["f1"] * 100,
                "Batal dalam kuota": result["priority"]["model"]["cancellations_detected"],
            })
    return pd.DataFrame(rows)


def show_benchmark(report):
    results = report["results"]
    start, end = (date.fromisoformat(value).strftime("%d/%m/%Y") for value in report["test_booking_dates"])
    st.caption(f'Periode pemesanan pada data uji · {start}–{end} · {number(report["splits"]["test"]["rows"])} pesanan')
    st.subheader(f'Pengujian seluruh {number(report["splits"]["test"]["rows"])} pesanan')
    chosen = st.selectbox("Lihat hasil model", list(MODELS), format_func=MODELS.get, key="benchmark_model")
    setting = DISPLAY_SETTING[chosen]
    result = results[chosen][setting]
    metrics = result["classification"]
    quota = result["priority"]["model"]
    cards([("Akurasi", f'{number(metrics["accuracy"] * 100, 2)}%', "Prediksi yang benar dari semua pesanan uji"),
           ("Precision batal", f'{number(metrics["precision"] * 100, 2)}%', "Yang benar-benar batal dari prediksi batal"),
           ("Recall batal", f'{number(metrics["recall"] * 100, 2)}%', "Yang dikenali dari semua pembatalan"),
           ("F1", f'{number(metrics["f1"] * 100, 2)}%', "Ringkasan precision dan recall batal")])

    left, right = st.columns(2)
    with left.container(border=True, key="panel_model_chart"):
        st.subheader("Perbandingan tiga model")
        metric = st.selectbox("Metrik uji", list(METRICS), index=3, key="benchmark_metric")
        key = METRICS[metric]
        comparison = pd.DataFrame([{"Model": name, metric: results[code][DISPLAY_SETTING[code]]["classification"][key]}
                                   for code, name in MODELS.items()]).sort_values(metric)
        labels = comparison[metric].map(lambda value: number(value, 4) if key == "roc_auc" else percentage(value))
        fig = px.bar(comparison, x=metric, y="Model", orientation="h", text=labels, labels={"Model": ""})
        fig.update_traces(marker_color=[COLORS[name] for name in comparison["Model"]],
                          textposition="outside", cliponaxis=False)
        fig.update_layout(bargap=.35)
        fig.update_xaxes(range=[0, 1.10], tickformat=".2f" if key == "roc_auc" else ".0%")
        plot(fig, "benchmark_chart", 235)
        st.caption("Random Forest memakai setelan acuan. LightGBM dan CatBoost memakai setelan hasil validasi.")
    with right.container(border=True, key="panel_model_outcomes"):
        st.subheader("Prediksi dan hasil sebenarnya")
        st.caption(f"{MODELS[chosen]} · {setting_label(chosen, setting)}")
        outcome_matrix(metrics)

    with st.container(border=True, key="panel_model_results"):
        st.subheader("Perbandingan hasil uji")
        comparison = comparison_rows(report)
        formats = {key: st.column_config.NumberColumn(format="%.4f") for key in ("AUC latih", "AUC validasi", "AUC uji")}
        formats.update({key: st.column_config.NumberColumn(format="%.2f%%") for key in METRICS if key != "ROC-AUC"})
        primary = comparison[comparison.apply(lambda row: row["Setelan"] == (setting_label("rf","original") if row["Model"] == MODELS["rf"] else LABELS["validation_f1"]), axis=1)]
        summary_formats = {**formats, "F1": st.column_config.ProgressColumn(
            "F1", min_value=0, max_value=100, format="%.2f%%"
        )}
        st.dataframe(primary[["Model","Akurasi","Precision batal","Recall batal","F1","AUC uji"]], hide_index=True, width="stretch", column_config=summary_formats)
        with st.expander("Semua setelan model"):
            st.dataframe(comparison, hide_index=True, width="stretch", column_config=formats)
        winner = report["selected_before_test"]
        st.caption(f'{MODELS[chosen]} memasukkan {number(quota["cancellations_detected"])} pembatalan dalam '
                   f'{number(quota["reviewed"])} pesanan yang diprioritaskan. {MODELS[winner]} terpilih saat validasi 2016.')
        download(comparison, "Unduh hasil pengujian", "nhg_evaluasi_pembatalan_2017.csv", "benchmark_csv")


def show_priorities(report):
    results = {code: report["results"][code]["original"] for code in MODELS}
    baseline = results["rf"]
    weeks = sorted(baseline["weekly"])
    week = st.selectbox("Minggu pemesanan", [None, *weeks], key="benchmark_week",
                        format_func=lambda day: date.fromisoformat(day).strftime("Mulai %d/%m/%Y") if day else "Semua minggu")
    priorities = {code: result["weekly"][week] if week else result["priority"] for code, result in results.items()}
    reference = priorities["rf"]
    reviewed = reference["model"]["reviewed"]
    st.subheader(f"Simulasi prioritas pada {number(reviewed)} pesanan")
    cap = reference["quota_per_week"]
    st.caption(f"Simulasi historis pada kedua hotel · Maksimal {cap} pesanan per minggu. Hanya pesanan yang masih aktif "
               "dan belum tiba saat ditinjau yang masuk peringkat.")
    if not reviewed:
        st.info("Tidak ada pesanan yang bisa diprioritaskan pada minggu ini.")
        return
    cards([("Kandidat aktif", number(reference["candidate_reservations"]), "Memenuhi syarat saat ditinjau"),
           ("Ditinjau per model", number(reviewed), "Setiap model mendapat kuota yang sama"),
           ("Pembatalan dalam daftar Random Forest", number(reference["model"]["cancellations_detected"]),
            f'{percentage(reference["model"]["precision_at_k"])} dari pesanan yang ditinjau')])
    with st.container(border=True, key="panel_model_priority"):
        st.subheader("Pembatalan yang masuk daftar")
        counts = pd.DataFrame([{"Model": MODELS[code], "Pesanan batal": priority["model"]["cancellations_detected"]}
                               for code, priority in priorities.items()])
        fig = px.bar(counts, x="Pesanan batal", y="Model", orientation="h", text="Pesanan batal",
                     color="Model", color_discrete_map=COLORS, labels={"Model": ""})
        fig.update_layout(showlegend=False)
        fig.update_traces(textposition="outside", cliponaxis=False)
        fig.update_xaxes(range=[0, max(5, counts["Pesanan batal"].max() * 1.17)])
        plot(fig, "benchmark_priority_chart", 245)
    st.caption("Setiap model mengurutkan kandidat berdasarkan skor risiko. Hasil akhir di data historis dipakai untuk menghitung pembatalan yang masuk daftar.")


def show_methodology(report):
    winner = report["selected_before_test"]
    st.subheader("Cara model mengenali risiko batal")
    st.markdown("Model membedakan pesanan **batal** dan **selesai menginap**. Pesanan no-show dilaporkan terpisah. "
                "Data pelatihan berasal dari data mart PostgreSQL `mart.booking_ml_features`.")
    splits = report["splits"]
    st.markdown(f'**Pembagian berdasarkan tanggal pemesanan.** Pengaturan dipilih pada data validasi 2016. Model lalu '
                f'dilatih ulang dengan {number(splits["refit"]["rows"])} pesanan yang status akhirnya sudah diketahui '
                f'sebelum periode uji, kemudian diuji pada {number(splits["test"]["rows"])} pesanan tahun 2017.')
    with st.expander("Fitur dan persiapan data"):
        st.write("Ke-18 fitur mencakup hotel, segmen dan kanal pemesanan, tipe kamar yang dipesan, paket makan, waktu dan lama "
                 "menginap, jumlah tamu, kelompok jarak waktu pesan, serta kalender libur Portugal. Status akhir, tanggal "
                 "status, deposit, ADR, dan tipe kamar yang ditempati dikeluarkan dari fitur.")
        st.write("Random Forest mengisi nilai numerik kosong dari median data latih dan mengodekan kategori menjadi kolom indikator. "
                 "LightGBM dan CatBoost menangani fitur kategori secara langsung. Cuaca, INE, dan riwayat tambahan diuji terpisah.")
        st.write(f'Random Forest memakai {report["models"]["rf"]["trees"]} pohon dengan kedalaman maksimal 12. '
                 f'LightGBM memakai {report["models"]["lgbm"]["trees"]} pohon dan CatBoost {report["models"]["catboost"]["trees"]} '
                 "pohon setelah penghentian dini pada validasi.")
    st.markdown(f"**Model acuan tim reservasi:** Random Forest. **F1 tertinggi saat validasi:** {MODELS[winner]}.")
    st.caption("Periode uji 2017 sudah digunakan dalam beberapa eksperimen. Hasil perlu diperiksa kembali saat tersedia pesanan baru.")
