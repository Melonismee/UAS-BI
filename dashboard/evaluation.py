"""Perbandingan model pembatalan pada periode uji gabungan."""

from html import escape

import pandas as pd
import plotly.express as px
import streamlit as st

from dashboard.views import LILAC, RESORT, cards, download, number, plot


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
GROUPED_MODEL_NAMES = {
    "rf_baseline": "Random Forest acuan",
    "rf_profile": "Random Forest + profil inap",
    "rf_agency": "Random Forest + profil dan agen",
    "extra_trees": "Extra Trees",
    "catboost_base": "CatBoost acuan",
    "catboost_profile": "CatBoost + profil inap",
    "catboost_agency": "CatBoost + profil dan agen",
    "lightgbm": "LightGBM",
}
STATUS_DATE_MODEL_NAMES = {
    "notebook_replica": "CatBoost + tanggal status akhir",
    "without_final_status_date": "CatBoost tanpa tanggal status akhir",
}


def percentage(value):
    return f"{number(value * 100, 1)}%"


def outcome_matrix(metrics, negative_label="Menginap", *, show_caption=True):
    (correct_stays, false_alarms), (missed, found) = metrics["confusion_matrix"]
    negative = escape(negative_label.lower())
    actual_negative = "tamu tetap menginap" if negative_label == "Menginap" else "pesanan tidak batal"
    st.html(f"""
        <table class="outcome-matrix" aria-label="Jumlah pesanan menurut prediksi dan hasil sebenarnya">
          <thead><tr>
            <th scope="col">Hasil sebenarnya</th>
            <th scope="col">Diprediksi {negative}</th>
            <th scope="col">Diprediksi batal</th>
          </tr></thead>
          <tbody>
            <tr>
              <th scope="row">{escape(negative_label)}</th>
              <td class="correct"><strong>{number(correct_stays)}</strong><span>Benar</span></td>
              <td class="wrong"><strong>{number(false_alarms)}</strong><span>Keliru · {actual_negative}</span></td>
            </tr>
            <tr>
              <th scope="row">Batal</th>
              <td class="wrong"><strong>{number(missed)}</strong><span>Keliru · pembatalan terlewat</span></td>
              <td class="correct"><strong>{number(found)}</strong><span>Benar · pembatalan dikenali</span></td>
            </tr>
          </tbody>
        </table>
    """)
    if show_caption:
        st.caption(f'Dari {number(found + missed)} pesanan yang benar-benar batal, model mengenali {number(found)} '
                   f'({percentage(metrics["recall"])}). Sebanyak {number(missed)} diprediksi {negative_label.lower()}.')


def calibration_chart(calibration):
    fig = px.scatter(calibration, x="mean_score", y="actual_rate", size="rows",
                     labels={"mean_score": "Rata-rata skor risiko", "actual_rate": "Reservasi yang akhirnya batal",
                             "rows": "Jumlah pesanan"})
    fig.add_scatter(x=[0, 1], y=[0, 1], mode="lines", line=dict(color="#aab8b9", dash="dash"), name="Acuan y = x")
    fig.update_xaxes(tickformat=".0%")
    fig.update_yaxes(tickformat=".0%")
    plot(fig, "score_actual")
    st.caption("Titik yang lebih besar mewakili lebih banyak pesanan. Garis putus-putus menunjukkan saat skor dan tingkat batal aktual sama.")


def comparison_table(comparison, auc_digits=3):
    headers = "".join(f'<th scope="col">{escape(label)}</th>' for label in comparison)
    best = comparison[list(METRICS)].max()
    rows = []
    for row in comparison.to_dict("records"):
        cells = [f'<th scope="row">{escape(row["Model"])}</th>']
        for label in METRICS:
            value = row[label]
            text = number(value, auc_digits) if label == "ROC-AUC" else f"{number(value * 100, 2)}%"
            cells.append(f"<td><strong>{text}</strong></td>" if value == best[label] else f"<td>{text}</td>")
        rows.append(f'<tr>{"".join(cells)}</tr>')
    st.html('<div class="evaluation-table" role="region" aria-label="Hasil semua model" tabindex="0">'
            f'<table aria-label="Perbandingan metrik model"><thead><tr>{headers}</tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>')


def kaggle_test_results(report):
    if not report:
        return {}
    results = {}
    for code in STATUS_DATE_MODEL_NAMES:
        result = report["results"][code]
        positive = result["classification_report"]["1"]
        results[code] = {
            "rows": report["split"]["test_rows"],
            "accuracy": result["accuracy"],
            "precision": positive["precision"],
            "recall": positive["recall"],
            "f1": positive["f1-score"],
            "roc_auc": result["roc_auc"],
            "confusion_matrix": result["confusion_matrix"],
        }
    return results


def show_model_results(booking_report, kaggle_report, *, initial_kaggle=False):
    booking_report = booking_report or {}
    booking_results = booking_report.get("test", {})
    winner = booking_report.get("selected_before_test")
    top_results = {}
    represented = {"catboost"}
    for name in sorted(booking_results, key=lambda name: (-booking_results[name]["f1"], name)):
        algorithm = booking_report["candidate_plans"][name]["algorithm"]
        if algorithm not in represented:
            top_results[name] = booking_results[name]
            represented.add(algorithm)
            if len(top_results) == 3:
                break
    kaggle_results = kaggle_test_results(kaggle_report)
    results = top_results | kaggle_results
    if not results:
        st.info("Hasil evaluasi belum tersedia.")
        return

    labels = {code: GROUPED_MODEL_NAMES.get(code, code) for code in booking_results} | STATUS_DATE_MODEL_NAMES
    options = list(results)
    default = "notebook_replica" if initial_kaggle and "notebook_replica" in results else options[0]
    code = st.selectbox("Pilih model", options, index=options.index(default),
                        format_func=labels.__getitem__, key="evaluation_model")
    selected = results[code]
    is_kaggle = code in kaggle_results
    with st.container(key="evaluation_model_metrics"):
        cards([
            ("Akurasi", f'{number(selected["accuracy"] * 100, 2)}%', "Prediksi benar dari seluruh pesanan uji"),
            ("Precision batal", f'{number(selected["precision"] * 100, 2)}%', "Benar batal dari semua prediksi batal"),
            ("Recall batal", f'{number(selected["recall"] * 100, 2)}%', "Dikenali dari semua pembatalan"),
            ("F1", f'{number(selected["f1"] * 100, 2)}%', "Gabungan precision dan recall"),
        ])

    if is_kaggle:
        peers = kaggle_results
        chart_labels = {"notebook_replica": "Dengan tanggal status", "without_final_status_date": "Tanpa tanggal status"}
    else:
        peers = top_results
        chart_labels = labels

    progress = pd.DataFrame([
        {"Model": chart_labels[name], "F1": metrics["f1"],
         "Warna": RESORT if name == code else LILAC,
         "Label": f'{number(metrics["f1"] * 100, 2)}%'}
        for name, metrics in peers.items()
    ])
    with st.container(key="evaluation_model_panels"):
        left, right = st.columns(2)
    with left.container(border=True, key="panel_model_f1"):
        st.subheader("Perbandingan F1")
        fig = px.bar(progress, x="F1", y="Model", orientation="h", text="Label", labels={"Model": ""})
        fig.update_traces(textposition="outside", cliponaxis=False, marker_color=progress["Warna"],
                          hovertemplate="%{y}<br>F1 %{text}<extra></extra>")
        fig.update_yaxes(autorange="reversed")
        fig.update_xaxes(range=[0, 1.13], tickformat=".0%")
        plot(fig, "selected_model_f1", 255)
        st.caption(f'ROC-AUC {number(selected["roc_auc"], 4)}')
    with right.container(border=True, key="panel_model_outcomes"):
        st.subheader("Prediksi dan hasil sebenarnya")
        outcome_matrix(selected, negative_label="Tidak batal" if is_kaggle else "Menginap", show_caption=False)

    with st.expander("Lihat tabel evaluasi"):
        comparison = pd.DataFrame([
            {"Model": labels[name], **{metric: values[key] for metric, key in METRICS.items()}}
            for name, values in peers.items()
        ])
        comparison_table(comparison, auc_digits=4)
        download(comparison, "Unduh hasil pengujian", "nhg_evaluasi_model.csv", "selected_evaluation_csv")

    st.subheader("Ringkasan pengujian")
    tested = number(selected["rows"])
    if is_kaggle:
        with_date = number(kaggle_results["notebook_replica"]["accuracy"] * 100, 2)
        without_date = number(kaggle_results["without_final_status_date"]["accuracy"] * 100, 2)
        st.write(f"Pada **{tested} pesanan uji historis**, akurasi turun dari **{with_date}%** menjadi "
                 f"**{without_date}%** saat tanggal status akhir dihapus. Tanggal ini baru diketahui setelah "
                 f"hasil reservasi tercatat, jadi skor dengan tanggal tersebut tidak mengukur kemampuan "
                 f"model memprediksi reservasi baru. [Sumber eksperimen]({kaggle_report['notebook_url']})")
        if kaggle_report.get("target_includes_no_show"):
            st.caption("Pesanan tidak datang dihitung sebagai batal dalam pengujian ini.")
    else:
        st.write(f"Setiap algoritma pembanding diwakili variasi dengan F1 tertinggi pada **{tested} pesanan uji historis**. Data dibagi secara "
                 "acak dengan menjaga proporsi pembatalan dan mengelompokkan baris identik.")
        if winner in booking_results:
            validation_f1 = booking_report["candidate_plans"][winner]["validation"]["f1"]
            st.caption(f'{labels[winner]} dipilih karena F1 validasinya paling tinggi ({number(validation_f1 * 100, 2)}%).')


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
