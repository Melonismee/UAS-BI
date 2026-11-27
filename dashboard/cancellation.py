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
