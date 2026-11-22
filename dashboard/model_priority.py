"""Bandingkan prioritas model pada pesanan aktif di awal minggu."""

from datetime import date, timedelta

import pandas as pd
import plotly.express as px
import streamlit as st

from dashboard.data import cancellation_priority
from dashboard.evaluation import EVALUATION_NAMES
from dashboard.views import cards, number, plot


def show_model_priority(run_id, evaluation, winner):
    if not evaluation:
        st.info("Simulasi prioritas belum tersedia untuk hasil pengujian model ini.")
        return

    quota = evaluation["quota_per_week"]
    st.caption(f"Simulasi historis. Setiap Senin, model mengurutkan pesanan dari minggu sebelumnya yang masih aktif "
               f"dan belum tiba. Maksimal {quota} pesanan dipilih dari skor risiko tertinggi.")
    dates = evaluation["results"][winner]["weekly"]
    weeks = sorted(date.fromisoformat(week) for week in dates)
    names = [code for code in EVALUATION_NAMES if code in evaluation["results"]]
    filters = st.columns([1.1, .8, 1.3, 1.3])
    week = filters[0].selectbox("Minggu pemesanan", weeks, key="priority_week",
                                format_func=lambda day: f'{day:%d/%m}–{day + timedelta(days=6):%d/%m/%Y}')
    hotel = filters[1].selectbox("Hotel", ["Kedua hotel", "City Hotel", "Resort Hotel"], key="priority_hotel")
    chosen = filters[2].selectbox("Model utama", names, index=names.index(winner),
                                  format_func=EVALUATION_NAMES.get, key="priority_model")
    alternatives = [code for code in names if code != chosen]
    other = filters[3].selectbox("Model pembanding", alternatives, index=None, placeholder="Pilih model",
                                 format_func=EVALUATION_NAMES.get, key="priority_compare")
    st.caption(f'Tanggal tinjau {week + timedelta(days=7):%d/%m/%Y}. Semua model dinilai pada kandidat dan kuota yang sama.')
    scores = cancellation_priority(run_id, week)
    if scores is None:
        st.info("Skor prioritas per pesanan belum dipublikasikan untuk hasil pengujian ini.")
        return
    if not scores.empty and hotel != "Kedua hotel":
        scores = scores.loc[scores.hotel_name.eq(hotel)]
    if scores.empty:
        st.info("Pada tanggal tinjau ini, semua pesanan yang tercatat sudah tiba atau berstatus akhir.")
        return
    scores = scores.copy()
    scores["priority"] = scores.groupby("experiment").cumcount() + 1
    top = scores.loc[scores.priority.le(quota)]
    listed = top.loc[top.experiment.eq(chosen)].copy()
    hits = int(listed.canceled.sum())
    cards([("Kandidat aktif", number(scores.source_row_number.nunique()), "Pesanan yang bisa diprioritaskan"),
           ("Masuk daftar", number(len(listed)), f"Maksimal {quota} pesanan"),
           ("Akhirnya batal", number(hits), f'{number(100 * hits / len(listed), 1)}% dari daftar model utama')])

    with st.container(border=True):
        st.subheader("Pembatalan yang masuk daftar setiap model")
        counts = top.groupby("experiment").canceled.sum().reindex(names).rename("Pesanan batal").reset_index()
        counts["Model"] = counts.experiment.map(EVALUATION_NAMES)
        counts = counts.sort_values("Pesanan batal", kind="stable")
        fig = px.bar(counts, x="Pesanan batal", y="Model", orientation="h", text="Pesanan batal", labels={"Model": ""})
        colors = {chosen: "#51998B", other: "#8b77ad"}
        fig.update_traces(marker_color=[colors.get(code, "#BBC9DC") for code in counts.experiment],
                          textposition="outside", cliponaxis=False, hovertemplate="%{y}<br>%{x} pesanan batal<extra></extra>")
        fig.update_xaxes(range=[0, max(5, int(counts["Pesanan batal"].max()) * 1.18)], rangemode="tozero")
        plot(fig, "weekly_model_cancellations", max(310, 85 + 27 * len(names)))

    st.subheader(f'Urutan pesanan · {EVALUATION_NAMES[chosen]}')
    columns = ["priority", "source_row_number", "hotel_name", "arrival_date", "probability", "canceled"]
    if other:
        ranks = scores.loc[scores.experiment.eq(other)].set_index("source_row_number").priority
        listed["other_priority"] = listed.source_row_number.map(ranks)
        columns.insert(1, "other_priority")
        overlap = int(listed.other_priority.le(quota).sum())
        st.caption(f'{number(overlap)} pesanan juga dipilih oleh {EVALUATION_NAMES[other]}. '
                   f'Urutan pembanding di atas {quota} berarti pesanan berada di luar daftarnya.')
    listed["canceled"] = listed.canceled.map({True: "Batal", False: "Menginap"})
    st.dataframe(listed[columns], hide_index=True, width="stretch", column_config={
        "priority": "Urutan utama", "other_priority": "Urutan pembanding", "source_row_number": "No. pesanan (baris)",
        "hotel_name": "Hotel", "canceled": "Hasil historis",
        "arrival_date": st.column_config.DateColumn("Kedatangan", format="DD/MM/YYYY"),
        "probability": st.column_config.NumberColumn("Skor risiko", format="%.4f"),
    })
