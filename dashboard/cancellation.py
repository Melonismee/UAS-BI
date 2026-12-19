"""Compare baseline, ensemble, and CatBoost experiments separately from reservation triage."""
import pandas as pd
import plotly.express as px
import streamlit as st

from dashboard import data, views as v
from dashboard.boards import switch
from dashboard.evaluation import kaggle_test_results, outcome_matrix
from dashboard.predictor import show_prediction_simulator

MODEL_META = [
    ("logistic_regression_23f", "Regresi Logistik (23 fitur · Baseline)", "#8FA3BF"),
    ("random_forest_23f", "Random Forest (23 fitur · Pembanding)", v.CITY),
    ("without_final_status_date", "CatBoost (23 fitur · Model Terpilih)", v.RESORT),
    ("notebook_replica", "CatBoost (26 fitur · Uji Leakage)", v.LILAC),
]


def show_cancellation():
    section = switch(["Model Evaluation", "Model Interpretation", "Prediksi Reservasi"], "model_section")
    if section == "Prediksi Reservasi":
        show_prediction_simulator()
        return
    report = data.kaggle_replica_report()
    if not report:
        st.info("Laporan pengujian model klasifikasi belum tersedia.")
        return
    split = report["split"]
    results = kaggle_test_results(report)
    available = [(key, label, color) for key, label, color in MODEL_META if key in results]
    st.caption(
        f'Data Mart · {v.number(split["train_rows"])} data latih · {v.number(split["test_rows"])} data uji · '
        'Pembagian acak yang sama (seed 42). No-show dihitung sebagai batal.'
    )
    if section == "Model Evaluation":
        metrics = {"Akurasi": "accuracy", "Precision": "precision", "Recall": "recall", "F1": "f1", "ROC-AUC": "roc_auc"}
        table = pd.DataFrame(
            {label: [results[key][m] for m in metrics.values()] for key, label, _ in available},
            index=list(metrics),
        )
        colors = [color for _, _, color in available]
        with st.container(border=True, key="panel_comparison"):
            st.subheader("Perbandingan kinerja klasifikasi pembatalan")
            fig = px.bar(
                table,
                barmode="group",
                color_discrete_sequence=colors,
                text_auto=".2%",
                labels={"index": "", "value": "Skor", "variable": "Model"},
            )
            fig.update_yaxes(range=[0, 1.15], tickformat=".0%")
            fig.update_traces(textposition="outside", hovertemplate="%{x} · %{y:.2%}<extra>%{fullData.name}</extra>")
            v.plot(fig, "cat_comparison", 315)
            if "logistic_regression_23f" in results and "random_forest_23f" in results:
                lr_acc = v.number(results["logistic_regression_23f"]["accuracy"] * 100, 2)
                rf_acc = v.number(results["random_forest_23f"]["accuracy"] * 100, 2)
                cb23 = results["without_final_status_date"]
                cb26 = results["notebook_replica"]
                st.caption(
                    f"Alur pemilihan (23 fitur): Regresi Logistik ({lr_acc}%) → Random Forest ({rf_acc}%) → "
                    f"CatBoost 23 fitur terpilih ({v.number(cb23['accuracy'] * 100, 2)}%, F1 {v.number(cb23['f1'] * 100, 2)}%, "
                    f"ROC-AUC {v.number(cb23['roc_auc'], 4)}). "
                    f"CatBoost 26 fitur ({v.number(cb26['accuracy'] * 100, 2)}%) hanya dipakai sebagai uji kebocoran target "
                    "karena memasukkan tanggal status akhir."
                )
        st.subheader("Aktual dan prediksi")
        for idx in range(0, len(available), 2):
            pair = available[idx:idx + 2]
            for col, (key, label, _) in zip(st.columns(len(pair)), pair):
                with col.container(border=True):
                    st.markdown(f'**{label}** · {len(report["results"][key]["features"])} fitur')
                    outcome_matrix(results[key], "Tidak batal")
    else:
        st.subheader("Fitur yang paling berpengaruh pada prediksi")
        st.caption(
            "Bobot menunjukkan kontribusi relatif terhadap masing-masing model (pada Regresi Logistik ditampilkan nilai absolut koefisien terstandardisasi). "
            "Bobot tidak menunjukkan hubungan sebab akibat."
        )
        for idx in range(0, len(available), 2):
            pair = available[idx:idx + 2]
            for col, (key, label, color) in zip(st.columns(len(pair)), pair):
                with col.container(border=True):
                    st.markdown(f"**{label}**")
                    weights = pd.Series(report["results"][key]["feature_importance"]).nlargest(8).sort_values()
                    fig = px.bar(
                        x=weights.values,
                        y=weights.index.str.replace("_", " "),
                        orientation="h",
                        labels={"x": "Bobot", "y": ""},
                        text_auto=".2f",
                        color_discrete_sequence=[color],
                    )
                    v.plot(fig, "weights_" + key, 310)
        st.markdown("**Keputusan operasional**  Gunakan CatBoost 23 fitur (model terpilih bebas kebocoran target) untuk memprediksi reservasi baru dan menentukan urutan konfirmasi.")
    with st.expander("Model untuk prioritas konfirmasi"):
        _, published = data.classification_state()
        if not published:
            st.info("Belum ada hasil untuk versi Data Mart aktif.")
            return
        model = published["report"]
        st.write(f'CatBoost menggunakan {len(model["features"])} fitur Data Mart dengan pemisahan waktu. Targetnya adalah Canceled. Ambang berdasarkan F1 validasi sebesar {model["models"]["catboost"]["thresholds"]["validation_f1"]:.4f}.')
        st.caption("Periode uji " + " hingga ".join(model["test_booking_dates"]))
        st.write(", ".join(model["features"]))
