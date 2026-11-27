"""NHG decision dashboard for room value and demand."""

import logging
import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dashboard import views
<<<<<<< HEAD
from dashboard.cancellation import show_cancellation
from dashboard.data import booking_data, filtered, state

PAGES = ["Ringkasan", "Analisis Bisnis", "Machine Learning", "Insight & Rekomendasi"]
SUBTITLES = {
    PAGES[0]: "Bandingkan penjualan kamar dan pembatalan di kedua hotel.",
    PAGES[1]: "Pilih hotel dan periode kedatangan yang ingin dilihat.",
    PAGES[3]: "Temuan utama dari hotel dan periode yang dipilih.",
=======
from dashboard.cancellation import cancellation_model, load_cancellation
from dashboard.data import booking_data, filtered, state
from dashboard.room_forecast import show_room_forecast

PAGES = ["Ringkasan", "Analisis Bisnis", "Machine Learning", "Proyeksi Penjualan", "Insight & Rekomendasi"]
SUBTITLES = {
    PAGES[0]: "Bandingkan penjualan kamar dan pembatalan di kedua hotel.",
    PAGES[1]: "Pilih hotel dan periode kedatangan yang ingin dilihat.",
    PAGES[4]: "Temuan utama dari hotel dan periode yang dipilih.",
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
}
st.set_page_config(page_title="NHG | Analitik Perhotelan", page_icon="NH", layout="wide")
st.html("""
<style>
[data-testid="stAppViewContainer"] { background: #f4f6fa; }
.block-container { max-width: 1500px; padding-top: 2.6rem; padding-bottom: 2.5rem; }
[data-testid="stSidebar"] { background: #f8f9fd; border-right: 1px solid #e3e9f2; }
[data-testid="stSidebar"] [data-testid="stSidebarContent"] { padding-top: .4rem; }
[data-testid="stSidebar"] [role="radiogroup"] { gap: .35rem; }
.st-key-page [role="radiogroup"] label { margin:0; padding:.60rem .70rem; border-radius: 9px; width:100%; }
.st-key-page [role="radiogroup"] label:has(input:checked) { background:#dce7f5; color:#20456f; font-weight:650; }
.st-key-page [role="radiogroup"] label:first-child { margin-top:.15rem; }
[data-testid="stVerticalBlockBorderWrapper"] { background:#fff; border-radius:14px; }
[data-testid="stVerticalBlockBorderWrapper"] > div { border-color:#e4eaf2; border-radius:14px; }
h1 {font-size:2.15rem!important; letter-spacing:-.045em; padding-bottom:.18rem!important;}
h3 {font-size:1.12rem!important; letter-spacing:-.025em;}
.nhg-brand {display:flex; align-items:center; gap:11px; padding:.2rem 0 .9rem;}
.nhg-mark {width:40px; height:40px; display:grid; place-items:center; border-radius:11px;
           background:#dbe7f6; color:#26486b; font-weight:800; letter-spacing:-.045em;}
.nhg-brand strong {color:#223852; font-size:.9rem;}
.nhg-brand small {display:block; color:#526681; font-size:.78rem;}
.kpi {min-height:122px; border-radius:14px; padding:15px 17px; border:1px solid #fff6; color:#263e55;}
.kpi.blue {background:#dce8f8;} .kpi.mint {background:#d9eee7;}
.kpi.lilac {background:#eae1f5;} .kpi.rose {background:#f5e3e3;}
.kpi div {font-weight:650; font-size:.87rem;}
.kpi strong {display:block; font-size:clamp(1.46rem,2.5vw,2.16rem); margin:4px 0; letter-spacing:-.045em; line-height:1.2;}
.kpi small {display:block; color:#40576c; font-size:.76rem;}
.st-key-ml_panel .kpi {min-height:145px;}
.st-key-ml_panel [data-testid="stVerticalBlock"]:is(.st-key-cancel_comparison,.st-key-cancel_outcomes) {
  background:#fff; border:1px solid #dce4ed; border-radius:14px;
}
.evaluation-table {overflow-x:auto; border:1px solid #dce4ed; border-radius:12px; background:#fff;}
.evaluation-table table {border-collapse:collapse; width:100%; min-width:620px; margin:0; font-size:.875rem;}
.evaluation-table th, .evaluation-table td {
  padding:.72rem .9rem; border:0; border-bottom:1px solid #e9eef5; text-align:right; white-space:nowrap;
}
.evaluation-table thead th {background:#eaf0f8; color:#263e55; font-weight:650;}
.evaluation-table th:first-child {text-align:left; white-space:normal; min-width:150px;}
.evaluation-table tbody th {font-weight:550;}
.evaluation-table tbody td {font-variant-numeric:tabular-nums;}
.evaluation-table tbody tr:nth-child(even) {background:#f7f9fc;}
.evaluation-table tbody tr:last-child > * {border-bottom:0;}
.evaluation-table td strong {color:#16544a;}
.outcome-matrix {width:100%; border-collapse:separate; border-spacing:.35rem; margin:0; font-size:.8rem;}
.outcome-matrix th, .outcome-matrix td {border:0; text-align:left;}
.outcome-matrix th {padding:.25rem; color:#40576c;}
.outcome-matrix td {width:37%; vertical-align:top; padding:.7rem .6rem; border-radius:8px;}
.outcome-matrix .correct {background:#dff0e9; color:#174e42;}
.outcome-matrix .wrong {background:#f8ebe8; color:#683c34;}
.outcome-matrix td strong {display:block; font-size:1.28rem; font-variant-numeric:tabular-nums;}
.outcome-matrix td span {display:block; margin-top:.12rem; line-height:1.3;}
@media(max-width:850px) {
  [data-testid="stHorizontalBlock"] {flex-wrap:wrap!important;}
  [data-testid="stColumn"] {flex:1 1 230px!important; min-width:min(100%,230px)!important;}
  [data-testid="stColumn"]:has([data-testid="stPlotlyChart"]) {flex-basis:100%!important;}
}
</style>
""")


def preserve(key):
    st.session_state[f"saved_{key}"] = st.session_state[key]


def select_filter(container, label, options, key, default, **display):
    previous = st.session_state.get(f"saved_{key}", default)
    return container.multiselect(label, options, default=[value for value in previous if value in options],
                                 key=key, on_change=preserve, args=(key,), **display)


def history_filters(data):
    hotel_col, date_col, country_col, channel_col = st.columns([1.1, 1.4, 1, 1])
    first, last = data.arrival_date.min().date(), data.arrival_date.max().date()
    hotels = sorted(data.hotel_name.unique())
    hotel = select_filter(hotel_col, "Hotel", hotels, "hotels", hotels)
    previous_dates = st.session_state.get("saved_dates", (first, last))
    if len(previous_dates) != 2 or previous_dates[0] < first or previous_dates[1] > last:
        previous_dates = (first, last)
    dates = date_col.date_input("Tanggal kedatangan", previous_dates, min_value=first, max_value=last,
                              key="dates", on_change=preserve, args=("dates",), format="DD/MM/YYYY")
    countries = select_filter(country_col, "Negara asal tamu",
                              sorted(data.guest_country_code.unique(), key=views.country_name), "countries", [],
                              format_func=views.country_name, placeholder="Semua negara")
    channels = sorted(data.distribution_channel_name.unique())
    selected_channels = select_filter(channel_col, "Kanal pemesanan", channels, "channels", [],
                                      format_func=views.channel_name, placeholder="Semua kanal")
    segments = sorted(data.market_segment_name.unique())
    with st.popover("Filter segmen & tipe kamar"):
        selected_segments = select_filter(st, "Kelompok pemesan", segments, "segments", [],
                                         format_func=views.segment_name, placeholder="Semua kelompok")
        rooms = select_filter(st, "Tipe kamar yang dipesan", sorted(data.reserved_room_type.unique()), "rooms", [],
                              placeholder="Semua tipe kamar")
    if len(dates) != 2:
        st.info("Pilih tanggal awal dan akhir.")
        st.stop()
    start, end = dates
    selected = filtered(data, start, end, hotel, selected_segments or segments, selected_channels or channels)
    if countries:
        selected = selected[selected.guest_country_code.isin(countries)]
    if rooms:
        selected = selected[selected.reserved_room_type.isin(rooms)]
    return selected, start, end


def analysis(data, current, start, end):
    options = ["Asal tamu", "Kamar & waktu pesan", "Pembatalan pesanan", "Pariwisata, libur & cuaca"]
    section = st.segmented_control("Bagian analisis", options, default=options[0], key="analysis_section",
                                   label_visibility="collapsed") or options[0]
    if section == options[0]:
        views.guest_markets(data)
    elif section == options[1]:
        views.booking_patterns(data)
    elif section == options[2]:
        views.cancellations(data)
    else:
        views.context(data, current, start, end)


def main():
    with st.sidebar:
        st.html('<div class="nhg-brand"><div class="nhg-mark">NH</div>'
                '<div><strong>Nusantara Hospitality</strong><small>Analitik perhotelan</small></div></div>')
<<<<<<< HEAD
        start_page = {"ml": 2, "bisnis": 1}.get(st.query_params.get("halaman"), 0)
=======
        start_page = {"ml": 2, "bisnis": 1, "proyeksi": 3}.get(st.query_params.get("halaman"), 0)
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
        page = st.radio("Navigasi", PAGES, index=start_page, key="page", label_visibility="collapsed")
        st.divider()
        if st.button("Muat ulang data", key="refresh", width="stretch"):
            st.cache_data.clear()
    try:
        current = state()
        with st.sidebar:
            st.caption("Data reservasi Juli 2015–Agustus 2017")
            with st.popover("Status Data", width="stretch"):
                views.data_status(current)
        st.title("Risiko pembatalan reservasi" if page == PAGES[2] else page)
        if page == PAGES[2]:
<<<<<<< HEAD
            with st.container(key="ml_panel"):
                show_cancellation()
=======
            registry, experiments, predictions = load_cancellation(current)
            with st.container(key="ml_panel"):
                cancellation_model(registry, experiments, predictions)
            return
        if page == PAGES[3]:
            show_room_forecast(current["revision"])
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
            return
        st.caption(SUBTITLES[page])
        data = booking_data(current["revision"])
        if data.empty:
            st.info("Snapshot aktif belum berisi reservasi.")
            return
        selected, start, end = history_filters(data)
        if selected.empty:
            st.info("Tidak ada reservasi untuk pilihan ini. Coba ubah hotel, tanggal, atau filter lainnya.")
            return
        if page == PAGES[0]:
            views.overview(selected)
        elif page == PAGES[1]:
            analysis(selected, current, start, end)
        else:
            views.insights(selected)
    except Exception:
        logging.exception("Dashboard gagal memuat hasil")
        st.error("Data mart belum dapat dimuat. Pilih Muat ulang data atau periksa layanan PostgreSQL.")


main()
