"""Evaluasi model pembatalan dan replikasi eksperimen Kaggle."""

import psycopg
import streamlit as st

from dashboard.data import booking_model_evaluation, kaggle_replica_report
from dashboard.evaluation import show_model_results


@st.fragment(run_every=30)
def show_cancellation():
    try:
        evaluation = booking_model_evaluation()
    except psycopg.Error:
        evaluation = None
        st.warning("Hasil dari Data Mart belum bisa dibaca. Halaman ini akan mencoba lagi dalam 30 detik.")
    show_model_results(evaluation["report"] if evaluation else None, kaggle_replica_report(),
                       initial_kaggle=st.query_params.get("uji") == "kaggle")
