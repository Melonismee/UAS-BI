"""Compare historical CatBoost experiments separately from reservation triage."""
import pandas as pd
import plotly.express as px
import streamlit as st

from dashboard import data, views as v
from dashboard.boards import switch
from dashboard.evaluation import kaggle_test_results, outcome_matrix


def show_cancellation():
    section = switch(["Model Evaluation", "Model Interpretation"], "model_section")
    report = data.kaggle_replica_report()
    if not report:
        st.info("Laporan pengujian CatBoost belum tersedia.")
        return
    split = report["split"]
    labels = {"without_final_status_date":"Tanpa tanggal status akhir",
              "notebook_replica":"Dengan tanggal status akhir"}
    results = kaggle_test_results(report)
    st.caption(f'CatBoost · Data Mart  ·  {v.number(split["train_rows"])} data latih  ·  {v.number(split["test_rows"])} data uji  ·  Pembagian acak. No-show dihitung sebagai batal.')
    st.info("Tanggal status akhir baru tersedia setelah hasil pesanan diketahui. Pengujian dengan fitur tersebut mengandung kebocoran informasi dan tidak digunakan untuk prioritas konfirmasi.")
    if section == "Model Evaluation":
        metrics = {"Akurasi":"accuracy", "Precision":"precision", "Recall":"recall", "F1":"f1", "ROC-AUC":"roc_auc"}
        table = pd.DataFrame({label:[results[key][m] for m in metrics.values()] for key,label in labels.items()}, index=list(metrics))
        with st.container(border=True, key="panel_comparison"):
            st.subheader("Kinerja klasifikasi pembatalan")
            fig = px.bar(table, barmode="group", color_discrete_sequence=[v.RESORT,v.LILAC],
                         text_auto=".2%", labels={"index":"","value":"Skor","variable":"Fitur"})
            fig.update_yaxes(range=[0,1.13],tickformat=".0%")
            fig.update_traces(textposition="outside",hovertemplate="%{x} · %{y:.2%}<extra>%{fullData.name}</extra>")
            v.plot(fig,"cat_comparison",285)
        st.subheader("Aktual dan prediksi")
        for col,(key,label) in zip(st.columns(2),labels.items()):
            with col.container(border=True):
                st.markdown(f'**{label}** · {len(report["results"][key]["features"])} fitur')
                outcome_matrix(results[key], "Tidak batal")
    else:
        st.subheader("Fitur yang paling berpengaruh pada prediksi")
        st.caption("Bobot menunjukkan kontribusi relatif terhadap model. Bobot tidak menunjukkan arah pengaruh atau hubungan sebab akibat.")
        for col,(key,label) in zip(st.columns(2),labels.items()):
            with col.container(border=True):
                st.markdown(f"**{label}**")
                weights = pd.Series(report["results"][key]["feature_importance"]).nlargest(8).sort_values()
                fig = px.bar(x=weights.values,y=weights.index.str.replace("_"," "),orientation="h",
                             labels={"x":"Bobot","y":""},text_auto=".2f",color_discrete_sequence=[v.RESORT if key.startswith("without") else v.LILAC])
                v.plot(fig,"weights_"+key,340)
        st.markdown("**Keputusan operasional**  Gunakan skor untuk menentukan urutan konfirmasi. Periksa status aktual sebelum menawarkan kembali kamar.")
    with st.expander("Model untuk prioritas konfirmasi"):
        _, published = data.classification_state()
        if not published:
            st.info("Belum ada hasil untuk versi Data Mart aktif.")
            return
        model = published["report"]
        st.write(f'CatBoost menggunakan {len(model["features"])} fitur Data Mart dengan pemisahan waktu. Targetnya adalah Canceled. Ambang berdasarkan F1 validasi sebesar {model["models"]["catboost"]["thresholds"]["validation_f1"]:.4f}.')
        st.caption("Periode uji " + " hingga ".join(model["test_booking_dates"]))
        st.write(", ".join(model["features"]))
