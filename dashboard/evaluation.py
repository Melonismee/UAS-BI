"""Perbandingan model pembatalan pada periode uji gabungan."""

from html import escape

import pandas as pd
import plotly.express as px
import streamlit as st

from dashboard.views import cards, download, number, plot


BASE_MODEL_NAMES = {
    "A_internal_logistic": "Regresi logistik",
    "B_calendar_logistic": "Regresi logistik + libur",
    "C_calendar_forest": "Random Forest + libur",
}
EVALUATION_NAMES = {
    **BASE_MODEL_NAMES,
    "forest_calendar_rain": "Random Forest + libur + hujan",
    "forest_calendar_ine": "Random Forest + libur + INE",
    "forest_calendar_rain_ine": "Random Forest + libur + hujan + INE",
    "catboost_internal": "CatBoost · Reservasi",
    "catboost_calendar": "CatBoost + libur",
    "catboost_calendar_rain": "CatBoost + libur + hujan",
    "catboost_calendar_ine": "CatBoost + libur + INE",
    "catboost_calendar_rain_ine": "CatBoost + libur + hujan + INE",
}
METRICS = {"Akurasi": "accuracy", "Precision batal": "precision", "Recall batal": "recall",
           "F1": "f1", "ROC-AUC": "roc_auc"}


def percentage(value):
    return f"{number(value * 100, 1)}%"


def outcome_matrix(metrics):
    (correct_stays, false_alarms), (missed, found) = metrics["confusion_matrix"]
    st.html(f"""
        <table class="outcome-matrix" aria-label="Jumlah pesanan menurut prediksi dan hasil sebenarnya">
          <thead><tr>
            <th scope="col">Hasil sebenarnya</th>
            <th scope="col">Diprediksi menginap</th>
            <th scope="col">Diprediksi batal</th>
          </tr></thead>
          <tbody>
            <tr>
              <th scope="row">Menginap</th>
              <td class="correct"><strong>{number(correct_stays)}</strong><span>Benar</span></td>
              <td class="wrong"><strong>{number(false_alarms)}</strong><span>Keliru · tamu tetap menginap</span></td>
            </tr>
            <tr>
              <th scope="row">Batal</th>
              <td class="wrong"><strong>{number(missed)}</strong><span>Keliru · pembatalan terlewat</span></td>
              <td class="correct"><strong>{number(found)}</strong><span>Benar · pembatalan dikenali</span></td>
            </tr>
          </tbody>
        </table>
    """)
    st.caption(f'Dari {number(found + missed)} pesanan yang benar-benar batal, model mengenali {number(found)} '
               f'({percentage(metrics["recall"])}). Sebanyak {number(missed)} diprediksi menginap.')


def calibration_chart(calibration):
    fig = px.scatter(calibration, x="mean_score", y="actual_rate", size="rows",
                     labels={"mean_score": "Rata-rata skor risiko", "actual_rate": "Reservasi yang akhirnya batal",
                             "rows": "Jumlah pesanan"})
    fig.add_scatter(x=[0, 1], y=[0, 1], mode="lines", line=dict(color="#aab8b9", dash="dash"), name="Acuan y = x")
    fig.update_xaxes(tickformat=".0%")
    fig.update_yaxes(tickformat=".0%")
    plot(fig, "score_actual")
    st.caption("Titik yang lebih besar mewakili lebih banyak pesanan. Garis putus-putus menunjukkan saat skor dan tingkat batal aktual sama.")


def comparison_table(comparison):
    headers = "".join(f'<th scope="col">{escape(label)}</th>' for label in comparison)
    best = comparison[list(METRICS)].max()
    rows = []
    for row in comparison.to_dict("records"):
        cells = [f'<th scope="row">{escape(row["Model"])}</th>']
        for label in METRICS:
            value = row[label]
            text = number(value, 3) if label == "ROC-AUC" else f"{number(value * 100, 2)}%"
            cells.append(f"<td><strong>{text}</strong></td>" if value == best[label] else f"<td>{text}</td>")
        rows.append(f'<tr>{"".join(cells)}</tr>')
    st.html('<div class="evaluation-table" role="region" aria-label="Hasil semua model" tabindex="0">'
            f'<table aria-label="Perbandingan metrik model"><thead><tr>{headers}</tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>')


def show_evaluation(evaluation, winner):
    results = evaluation["results"]
    start, end = [pd.Timestamp(day).strftime("%d/%m/%Y") for day in evaluation["booking_dates"]]
    st.caption(f'Periode pemesanan pada data uji · {start}–{end} · {number(evaluation["rows"])} pesanan dengan status akhir.')
    names = [code for code in EVALUATION_NAMES if code in results]
    classification = {code: results[code]["classification"] for code in names}
    classification.update(evaluation.get("classification_f1", {}))
    name = st.selectbox("Model yang ditampilkan", names, index=names.index(winner),
                        format_func=EVALUATION_NAMES.get, key="model")
    result = results[name]
    metrics = classification[name]
    cards([("Akurasi", percentage(metrics["accuracy"]), "Semua prediksi yang benar"),
           ("Precision batal", percentage(metrics["precision"]), "Benar-benar batal dari semua prediksi batal"),
           ("Recall batal", percentage(metrics["recall"]), "Dikenali dari semua pembatalan"),
           ("F1", percentage(metrics["f1"]), "Keseimbangan precision dan recall batal")])
    rows = []
    for code in names:
        test = classification[code]
        rows.append({"Model": EVALUATION_NAMES[code], **{label: test[key] for label, key in METRICS.items()}})
    comparison = pd.DataFrame(rows)
    left, right = st.columns(2)
    with left.container(border=True):
        st.subheader("Perbandingan model")
        metric_name = st.selectbox("Metrik yang dibandingkan", list(METRICS), index=3, key="comparison_metric")
        ordered = comparison.sort_values(metric_name)
        labels = ordered[metric_name].map(lambda value: number(value, 3) if metric_name == "ROC-AUC" else percentage(value))
        fig = px.bar(ordered, x=metric_name, y="Model", orientation="h", text=labels, labels={"Model": ""})
        fig.update_traces(marker_color=["#51998B" if model == EVALUATION_NAMES[name] else "#BBC9DC" for model in ordered.Model],
                          textposition="outside", cliponaxis=False)
        fig.update_xaxes(range=[0, 1.12], tickformat=".2f" if metric_name == "ROC-AUC" else ".0%")
        plot(fig, "comparison_2017", max(320, 110 + 28 * len(names)))
    with right.container(border=True):
        st.subheader("Prediksi dan hasil sebenarnya")
        st.caption(EVALUATION_NAMES[name])
        outcome_matrix(metrics)

    st.subheader("Hasil semua model")
    comparison_table(comparison)
    st.caption("Angka tebal menunjukkan skor tertinggi pada tiap metrik.")
    export = comparison.copy()
    percentage_columns = [label for label in METRICS if label != "ROC-AUC"]
    export[percentage_columns] *= 100
    download(export, "Unduh perbandingan model", "nhg_evaluasi_2017.csv", "model_csv")
    with st.expander("Hubungan skor risiko dengan pembatalan sebenarnya"):
        calibration_chart(pd.DataFrame(result["calibration"]))
