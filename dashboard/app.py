"""NHG decision dashboard for room value and demand."""

import logging
import sys
from pathlib import Path

import pandas as pd
import psycopg
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dashboard import views, boards
from dashboard.skeleton import loading_skeleton
from dashboard.cancellation import show_cancellation
from dashboard.data import booking_data, filtered, state

PAGES = ["Overview", "Business Analytics", "Machine Learning", "Insights & Pipeline"]
st.set_page_config(page_title="NHG | Analitik Perhotelan", page_icon="NH", layout="wide")
st.html(Path(__file__).with_name("theme.css"))


def preserve(key):
    st.session_state[f"saved_{key}"] = st.session_state[key]


def select_filter(container, label, options, key, default, **display):
    previous = st.session_state.get(f"saved_{key}", default)
    st.session_state.setdefault(key, [value for value in previous if value in options])
    return container.multiselect(label, options,
                                 key=key, on_change=preserve, args=(key,), **display)


def save_overview_dates():
    preserve("dates")
    st.session_state.pop("chart_filters", None)


def reset_overview(first, last, hotels):
    for key, value in {"dates": (first, last), "hotels": hotels, "countries": [],
                       "channels": [], "segments": [], "rooms": []}.items():
        st.session_state[key] = value
        st.session_state[f"saved_{key}"] = value
    st.session_state.pop("analysis_chart_filters", None)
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
        scope_text = st.container(key="overview_filters")
        with st.container(key="overview_filter_bar", horizontal=True, vertical_alignment="center", gap="small"):
            with st.popover("Filter", icon=":material/tune:"), st.container(key="overview_filter_fields", gap="small"):
                hotel = select_filter(st, "Hotel", hotels, "hotels", hotels, placeholder="Pilih hotel")
                countries = select_filter(st, "Negara asal", country_options, "countries", [],
                                          format_func=views.country_name, placeholder="Semua negara")
                selected_channels = select_filter(st, "Kanal", channels, "channels", [],
                                                  format_func=views.channel_name, placeholder="Semua kanal")
                selected_segments = select_filter(st, "Segmen", segments, "segments", [],
                                                  format_func=views.segment_name, placeholder="Semua segmen")
                rooms = select_filter(st, "Tipe kamar", sorted(data.reserved_room_type.unique()),
                                      "rooms", [], placeholder="Semua tipe kamar")
                # Keep the date picker out of the popover's initial focus position.
                dates = st.date_input("Tanggal kedatangan", previous_dates,
                                      min_value=first, max_value=last, key="dates", on_change=save_overview_dates,
                                      format="DD/MM/YYYY")
            st.button("Reset", icon=":material/restart_alt:", on_click=reset_overview,
                      args=(first, last, hotels), key="reset_overview")
            if st.session_state.page == PAGES[0] and st.query_params.get("tampilan") != "lama":
                st.toggle("Anotasi", key="overview_notes")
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
        hotel_scope = ", ".join(hotel) if hotel else "Belum memilih hotel"
        if set(hotel) == set(hotels):
            hotel_scope = "Semua hotel"
        scope = [f"{start:%d/%m/%Y} – {end:%d/%m/%Y}", hotel_scope]
        extra_count = sum(bool(values) for values in (countries, selected_channels, selected_segments, rooms))
        if extra_count:
            scope.append(f"{extra_count} filter tambahan")
        scope_text.caption(" · ".join(scope))
    selected = filtered(data, first, last, hotel, selected_segments or segments, selected_channels or channels)
    if countries:
        selected = selected[selected.guest_country_code.isin(countries)]
    if rooms:
        selected = selected[selected.reserved_room_type.isin(rooms)]
    return selected, start, end


def main():
    clean_overview = st.query_params.get("tampilan") != "lama"
    with st.container(key="top_navigation"):
        navigation, actions = st.columns([3, 1.15], vertical_alignment="center")
        with navigation.container(horizontal=True, vertical_alignment="center", gap="small"):
            st.html('<div class="nhg-brand" title="Nusantara Hospitality Group">'
                    '<span class="nhg-mark" aria-label="Nusantara Hospitality Group">NHG</span></div>',
                    width="content")
            start_page = {"ml": 2, "bisnis": 1, "insight": 3}.get(st.query_params.get("halaman"), 0)
            icons = ["space_dashboard", "query_stats", "model_training", "lightbulb"]
            page = st.radio("Navigasi", PAGES, format_func=lambda page: (
                f":material/{icons[PAGES.index(page)]}:  {page}"
            ), index=start_page, key="page", label_visibility="collapsed", horizontal=True, width="content")
        with actions.container(horizontal=True, horizontal_alignment="right", vertical_alignment="center", gap="small"):
            if st.button("Muat ulang", icon=":material/refresh:", key="refresh", help="Muat ulang data"):
                st.cache_data.clear()
            status = st.popover("Status Data", icon=":material/database:")
    try:
        with loading_skeleton(f"Memuat {page}", cards=4, panels=(7, 4) if page == PAGES[0] else (1, 1)):
            try:
                current = state()
            except RuntimeError:
                logging.exception("Status Data Mart tidak tersedia")
                st.error("Data mart belum siap. Periksa versi data dan pilih Muat ulang.")
                return
            with status, st.container(key="data_status_content"):
                st.caption("Juli 2015 - Agustus 2017")
                views.data_status(current)
        with st.container(key='overview_title'):
            st.title(page)
        if page == PAGES[2]:
            with st.container(key="ml_panel"):
                show_cancellation()
            return
        if page == PAGES[3]:
            section = boards.switch(["Business Insights", "Pipeline Monitoring"], "insight_section")
            if section == "Pipeline Monitoring":
                boards.monitor(current)
                return
        if page == PAGES[1]:
            section = boards.switch(["Reservation Analysis", "Market Analysis", "Business Actions"], "analysis_section")
            if section == "Business Actions":
                action = st.radio("Tindakan", ["Penawaran ulang", "Prioritas konfirmasi"], key="action", horizontal=True, label_visibility="collapsed")
                if action == "Prioritas konfirmasi":
                    views.risk_simulation()
                    return
        with loading_skeleton("Memuat reservasi", cards=5, panels=(7,4)):
            data = booking_data(current["revision"])
        if data.empty:
            st.info("Snapshot aktif belum berisi reservasi.")
            return
        history, start, end = history_filters(data, overview=True)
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
                if section == "Reservation Analysis":
                    boards.reservations(selected)
                elif section == "Market Analysis":
                    views.guest_markets(selected)
                    st.divider()
                    views.context(selected, current, start, end)
                    with st.expander("Perbandingan lama menginap regional"):
                        views.regional_stay_comparison(selected, pd.Timestamp(start), pd.Timestamp(end), current["revision"])
                else:
                    views.cancellations(selected)
        else:
            boards.insights(selected)
    except psycopg.Error:
        logging.exception("Kueri Data Mart gagal")
        st.error("Data mart belum dapat dimuat. Pilih Muat ulang atau periksa layanan PostgreSQL.")
    except Exception as exc:
        logging.exception("Dashboard gagal menampilkan hasil")
        st.error(f"Tampilan {page} gagal diproses ({type(exc).__name__}). Periksa log dashboard.")


main()
