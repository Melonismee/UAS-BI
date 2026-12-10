"""NHG decision dashboard for room value and demand."""

import logging
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dashboard import views
from dashboard.cancellation import show_cancellation
from dashboard.data import booking_data, filtered, state

PAGES = ["Ringkasan Kinerja", "Analisis Bisnis", "Evaluasi Model", "Insight"]
st.set_page_config(page_title="NHG | Analitik Perhotelan", page_icon="NH", layout="wide")
st.html(Path(__file__).with_name("theme.css"))


def preserve(key):
    st.session_state[f"saved_{key}"] = st.session_state[key]


def select_filter(container, label, options, key, default, **display):
    previous = st.session_state.get(f"saved_{key}", default)
    return container.multiselect(label, options, default=[value for value in previous if value in options],
                                 key=key, on_change=preserve, args=(key,), **display)


def set_overview_period(periods):
    period = st.session_state["overview_period"]
    if period in periods:
        st.session_state["dates"] = st.session_state["saved_dates"] = periods[period]
        st.session_state.pop("chart_filters", None)


def save_overview_dates(periods):
    preserve("dates")
    st.session_state["overview_period"] = next(
        (label for label, dates in periods.items() if dates == st.session_state["dates"]), None
    )
    st.session_state.pop("chart_filters", None)


def reset_overview(first, last, hotels):
    for key, value in {"dates": (first, last), "hotels": hotels, "countries": [],
                       "channels": [], "segments": [], "rooms": []}.items():
        st.session_state[key] = value
        preserve(key)
    st.session_state["overview_period"] = "Semua"
    st.session_state.pop("chart_filters", None)


def history_filters(data, overview=False):
    first, last = data.arrival_date.min().date(), data.arrival_date.max().date()
    hotels = sorted(data.hotel_name.unique())
    previous_dates = st.session_state.get("saved_dates", (first, last))
    if len(previous_dates) != 2 or previous_dates[0] < first or previous_dates[1] > last:
        previous_dates = (first, last)
    country_options = sorted(data.guest_country_code.unique(), key=views.country_name)
    channels = sorted(data.distribution_channel_name.unique())
    segments = sorted(data.market_segment_name.unique())
    if overview:
        periods = {
            f"{months} bln": (
                (pd.Timestamp(last).replace(day=1) - pd.DateOffset(months=months - 1)).date(), last
            )
            for months in (3, 6, 12)
        }
        periods = {label: dates for label, dates in periods.items() if dates[0] > first}
        periods["Semua"] = (first, last)
        selected_period = next((label for label, dates in periods.items() if dates == previous_dates), None)
        if "overview_period" not in st.session_state:
            st.session_state["overview_period"] = selected_period
        if "dates" not in st.session_state:
            st.session_state["dates"] = previous_dates
        with st.container(key="overview_filter_bar"):
            period_col, hotel_col, extra_col, reset_col = st.columns([1.45, 1.65, .6, .55], vertical_alignment="bottom")
            period_col.segmented_control(
                "Periode kedatangan", list(periods),
                key="overview_period", on_change=set_overview_period, args=(periods,),
                help="Periode dihitung mundur dari bulan terakhir yang tersedia di data.",
            )
            hotel = select_filter(hotel_col, "Hotel", hotels, "hotels", hotels, placeholder="Pilih hotel")
            reset_col.button("Reset", icon=":material/restart_alt:", on_click=reset_overview,
                             args=(first, last, hotels), key="reset_overview")
            with extra_col.popover("Filter", icon=":material/tune:"):
                dates = st.date_input("Tanggal kedatangan", (first, last),
                                      min_value=first, max_value=last, key="dates", on_change=save_overview_dates,
                                      args=(periods,), format="DD/MM/YYYY")
                countries = select_filter(st, "Negara asal tamu", country_options, "countries", [],
                                          format_func=views.country_name, placeholder="Semua negara")
                selected_channels = select_filter(st, "Kanal pemesanan", channels, "channels", [],
                                                  format_func=views.channel_name, placeholder="Semua kanal")
                selected_segments = select_filter(st, "Kelompok pemesan", segments, "segments", [],
                                                  format_func=views.segment_name, placeholder="Semua kelompok")
                rooms = select_filter(st, "Tipe kamar yang dipesan", sorted(data.reserved_room_type.unique()),
                                      "rooms", [], placeholder="Semua tipe kamar")
    else:
        date_col, hotel_col, country_col, channel_col, extra_col = st.columns(
            [1.15, 1.55, 1, 1, .60], vertical_alignment="bottom"
        )
        hotel = select_filter(hotel_col, "Hotel", hotels, "hotels", hotels)
        dates = date_col.date_input("Tanggal kedatangan", previous_dates, min_value=first, max_value=last,
                                    key="dates", on_change=preserve, args=("dates",), format="DD/MM/YYYY")
        countries = select_filter(country_col, "Negara asal tamu", country_options, "countries", [],
                                  format_func=views.country_name, placeholder="Semua negara")
        selected_channels = select_filter(channel_col, "Kanal pemesanan", channels, "channels", [],
                                          format_func=views.channel_name, placeholder="Semua kanal")
        with extra_col.popover("Filter"):
            selected_segments = select_filter(st, "Kelompok pemesan", segments, "segments", [],
                                              format_func=views.segment_name, placeholder="Semua kelompok")
            rooms = select_filter(st, "Tipe kamar yang dipesan", sorted(data.reserved_room_type.unique()),
                                  "rooms", [], placeholder="Semua tipe kamar")
    if len(dates) != 2:
        st.info("Pilih tanggal awal dan akhir.")
        st.stop()
    start, end = dates
    if overview:
        scope = [f"{start:%d/%m/%Y} - {end:%d/%m/%Y}", ", ".join(hotel) or "Belum memilih hotel"]
        for values, formatter in ((countries, views.country_name), (selected_channels, views.channel_name),
                                  (selected_segments, views.segment_name), (rooms, lambda value: f"Kamar {value}")):
            if values:
                scope.append(", ".join(map(formatter, values)))
        st.caption(" · ".join(scope))
    selected = filtered(data, first, last, hotel, selected_segments or segments, selected_channels or channels)
    if countries:
        selected = selected[selected.guest_country_code.isin(countries)]
    if rooms:
        selected = selected[selected.reserved_room_type.isin(rooms)]
    return selected, start, end


def main():
    clean_overview = st.query_params.get("tampilan") == "baru"
    with st.sidebar:
        st.html('<div class="nhg-brand"><div class="nhg-mark">NHG</div>'
                '<div><strong>Nusantara Hospitality</strong><small>Analitik perhotelan</small></div></div>')
        start_page = {"ml": 2, "bisnis": 1, "insight": 3}.get(st.query_params.get("halaman"), 0)
        icons = ["space_dashboard", "query_stats", "model_training", "lightbulb"]
        page = st.radio("Navigasi", PAGES, format_func=lambda page: (
            f":material/{icons[PAGES.index(page)]}:  " + ("Overview" if clean_overview and page == PAGES[0] else page)
        ), index=start_page, key="page", label_visibility="collapsed")
        st.divider()
        if st.button("Muat ulang data", key="refresh", width="stretch"):
            st.cache_data.clear()
    try:
        current = state()
        with st.sidebar:
            st.caption("Juli 2015 – Agustus 2017")
            with st.popover("Status Data", width="stretch"):
                with st.container(key="data_status_content"):
                    views.data_status(current)
        st.title("Overview" if clean_overview and page == PAGES[0] else page)
        if page == PAGES[2]:
            with st.container(key="ml_panel"):
                show_cancellation()
            return
        data = booking_data(current["revision"])
        if data.empty:
            st.info("Snapshot aktif belum berisi reservasi.")
            return
        if page == PAGES[0] and not clean_overview:
            st.caption("Lihat kinerja penjualan kamar, malam menginap, dan pembatalan pada periode pilihan.")
        if page == PAGES[1]:
            st.caption("Telusuri pasar, pembatalan, dan pola pemesanan untuk menentukan tindakan.")
            sections = ["Tamu & Kanal Pemesanan", "Pembatalan Aktual", "Hotel & Pasar Portugal", "Simulasi Risiko Pembatalan", "Kamar & Waktu Pesan"]
            section = st.segmented_control("Analisis", sections, default=sections[0], key="analysis_section") or sections[0]
            if section == sections[3]:
                with st.container(key="business_board"):
                    views.risk_simulation()
                return
        history, start, end = history_filters(data, overview=clean_overview and page == PAGES[0])
        selected = history[history.arrival_date.between(str(start), str(end))]
        if selected.empty:
            st.info("Tidak ada reservasi untuk pilihan ini. Coba ubah hotel, tanggal, atau filter lainnya.")
            return
        if page == PAGES[0]:
            with st.container(key="performance_board"):
                views.overview(selected, history, start, end, data.arrival_date.min(), current["revision"],
                               clean=clean_overview)
        elif page == PAGES[1]:
            with st.container(key="business_board"):
                if section == sections[0]:
                    views.guest_markets(selected)
                elif section == sections[1]:
                    views.cancellations(selected)
                elif section == sections[4]:
                    views.booking_patterns(selected)
                else:
                    views.context(selected, current, start, end)
        else:
            views.insights(selected, start, end)
    except Exception:
        logging.exception("Dashboard gagal memuat hasil")
        st.error("Data mart belum dapat dimuat. Pilih Muat ulang data atau periksa layanan PostgreSQL.")


main()
