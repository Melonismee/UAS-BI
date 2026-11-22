"""Financial and operational views for NHG."""

import json
from html import escape
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from dashboard.data import market_data, quality_data, summary

CITY = "#6387BA"
RESORT = "#51998B"
LILAC = "#9B86BF"
PEACH = "#C8847A"
INK = "#25354B"
HOTELS = {"City Hotel": CITY, "Resort Hotel": RESORT}
SALES = "Perkiraan penjualan kamar"
SALES_NOTE = "Penjualan kamar diperkirakan dari tarif per malam × jumlah malam untuk setiap pemesanan yang selesai menginap."
METRICS = {"Nilai": SALES, "Malam": "Malam menginap", "Batal": "Reservasi batal",
           "Terealisasi": "Reservasi yang menginap", "Tingkat batal": "Persentase reservasi batal",
           "ADR tertimbang": "Tarif rata-rata per malam", "Malam_dilepas": "Malam yang batal pada 0–7 hari sebelum tiba",
           "hotel_name": "Hotel", "reserved_room_type": "Tipe kamar yang dipesan"}
SEGMENTS = {"Online TA": "Agen perjalanan online", "Offline TA/TO": "Agen perjalanan offline / operator tur",
            "Direct": "Pesan langsung", "Corporate": "Perusahaan", "Groups": "Rombongan",
            "Aviation": "Maskapai", "Complementary": "Tamu tanpa biaya",
            "Undefined": "Tidak tercatat"}
CUSTOMERS = {"Transient": "Perorangan", "Transient-Party": "Perorangan dengan pesanan terkait",
             "Contract": "Kontrak", "Group": "Grup", "Unknown": "Tidak tercatat"}
COUNTRY_NAMES = json.loads(Path(__file__).with_name("country_names.json").read_text(encoding="utf-8-sig"))
CHANNEL_NAMES = {"Direct": "Langsung", "Corporate": "Perusahaan", "TA/TO": "Agen perjalanan / operator tur",
                 "GDS": "Sistem distribusi global (GDS)", "Undefined": "Kanal tidak tercatat"}
px.defaults.color_discrete_sequence = [CITY, RESORT, LILAC, PEACH]


def country_name(code):
    return COUNTRY_NAMES.get(code, code)


def segment_name(code):
    return SEGMENTS.get(code, code)


def channel_name(code):
    return CHANNEL_NAMES.get(code, code)


def number(value, digits=0):
    if pd.isna(value):
        return "—"
    return f"{value:,.{digits}f}".translate(str.maketrans(",.", ".,"))


def plot(fig, key, height=310):
    fig.update_layout(template="plotly_white", height=height, margin=dict(l=10, r=14, t=12, b=18),
                      paper_bgcolor="#FFFFFF", plot_bgcolor="#FFFFFF", separators=",.",
                      font=dict(family="Arial", color=INK, size=12), legend_title_text="",
                      legend=dict(orientation="h", y=1.12), hoverlabel=dict(bgcolor="white", font_color=INK))
    fig.update_xaxes(gridcolor="#EDF0F6", automargin=True)
    fig.update_yaxes(gridcolor="#EDF0F6", automargin=True)
    st.plotly_chart(fig, width="stretch", key=key, config={"displayModeBar": False})


def download(data, label, filename, key):
    st.download_button(label, data.to_csv(index=False).encode("utf-8-sig"), filename, "text/csv", key=key)


def cards(values):
    for col, (label, value, caption), tone in zip(st.columns(len(values)), values, ["blue", "mint", "lilac", "rose"]):
        col.html(f'<div class="kpi {tone}"><div>{escape(label)}</div><strong>{escape(value)}</strong>'
                 f'<small>{escape(caption)}</small></div>')


def financial(data, dimensions):
    frame = data.assign(
        check_out=data.reservation_status.eq("Check-Out"),
        won_nights=data.total_nights.where(data.reservation_status.eq("Check-Out"), 0),
        priced_nights=data.total_nights.where(data.room_value_proxy.notna(), 0),
        late_nights=data.total_nights.where(data.is_late_cancellation, 0),
    )
    stats = frame.groupby(dimensions, observed=True).agg(
        Reservasi=("source_row_number", "size"), Batal=("is_cancellation", "sum"), Terealisasi=("check_out", "sum"),
        Malam=("won_nights", "sum"), Malam_bertarif=("priced_nights", "sum"), Malam_dilepas=("late_nights", "sum"),
        Nilai=("room_value_proxy", "sum"),
    ).reset_index()
    stats["Tingkat batal"] = stats.Batal / stats.Reservasi
    stats["ADR tertimbang"] = stats.Nilai / stats.Malam_bertarif.where(stats.Malam_bertarif.gt(0))
    return stats


def table(stats):
    display = stats.drop(columns="Malam_bertarif", errors="ignore").rename(columns=METRICS)
    st.dataframe(display, hide_index=True, width="stretch",
                 column_config={METRICS["Tingkat batal"]: st.column_config.NumberColumn(format="percent"),
                                SALES: st.column_config.NumberColumn(format="localized")})


def horizontal(data, dimension, measure, color, key, max_rows=10):
    chart = data.nlargest(max_rows, measure).sort_values(measure)
    fig = px.bar(chart, x=measure, y=dimension, orientation="h", color_discrete_sequence=[color],
                 hover_data=[name for name in ("Reservasi", "Terealisasi", "Malam") if name in chart and name != measure],
                 labels={**METRICS, dimension: ""})
    if measure == "Tingkat batal":
        fig.update_xaxes(tickformat=".0%")
    plot(fig, key)


def overview(data):
    control = summary(data)
    nights = int(data.loc[data.reservation_status.eq("Check-Out"), "total_nights"].sum())
    priced_nights = int(data.loc[data.room_value_proxy.notna(), "total_nights"].sum())
    value = data.room_value_proxy.sum()
    cards([
        (SALES, number(value), "Tarif × jumlah malam dari tamu yang menginap"),
        ("Total malam menginap", number(nights), f'{number(control["check_outs"])} reservasi selesai menginap'),
        ("Tarif rata-rata per malam", number(value / priced_nights if priced_nights else None, 2), "Dihitung dari reservasi yang selesai menginap"),
        ("Malam dari pembatalan mendadak", number(control["late_released_nights"]), f'Dari {number(control["late_cancellations"])} pembatalan pada 0–7 hari sebelum tiba'),
    ])
    st.caption(f'{number(control["reservations"])} reservasi · {number(control["cancellation_rate"]*100, 1)}% batal · {number(control["no_shows"])} tidak datang')
    left, right = st.columns([1.75, 1])
    with left.container(border=True):
        st.subheader("Perkiraan penjualan kamar per bulan")
        monthly = financial(data, ["arrival_month", "hotel_name"])
        fig = px.line(monthly, x="arrival_month", y="Nilai", color="hotel_name", markers=True,
                      color_discrete_map=HOTELS, labels={"arrival_month": "Bulan kedatangan", "Nilai": SALES, "hotel_name": "Hotel"})
        plot(fig, "overview_trend")
    with right.container(border=True):
        st.subheader("Penjualan kamar menurut asal tamu")
        countries = financial(data, ["guest_country_code"])
        countries["Negara asal"] = countries.guest_country_code.map(country_name)
        horizontal(countries, "Negara asal", "Nilai", LILAC, "overview_origin", 6)
    with st.container(border=True):
        st.subheader("Perbandingan hotel")
        hotel = financial(data, ["hotel_name"])
        table(hotel[["hotel_name", "Nilai", "Malam", "ADR tertimbang", "Tingkat batal", "Malam_dilepas"]].rename(
            columns={"hotel_name": "Hotel", "Malam": "Malam menginap", "ADR tertimbang": "Tarif rata-rata per malam",
                     "Malam_dilepas": "Malam dibatalkan pada 0–7 hari"}))
    with st.expander("Cara membaca angka"):
        st.caption(SALES_NOTE + " Hasilnya dikelompokkan menurut tanggal kedatangan. Untuk mengetahui uang yang benar-benar diterima, gunakan catatan pembayaran hotel.")


def guest_markets(data):
    st.subheader("Dari kelompok tamu mana penjualan kamar paling besar?")
    st.caption(SALES_NOTE)
    groups = {"Negara asal": ("guest_country_code", country_name), "Kelompok pemesan": ("market_segment_name", segment_name),
              "Cara memesan": ("distribution_channel_name", channel_name), "Jenis pelanggan": ("customer_type", lambda v: CUSTOMERS.get(v, v))}
    dimension = st.segmented_control("Bandingkan berdasarkan", list(groups), default="Negara asal", key="market_dimension") or "Negara asal"
    column, display_name = groups[dimension]
    stats = financial(data, [column]).sort_values("Nilai", ascending=False).rename(columns={column: dimension})
    stats[dimension] = stats[dimension].map(display_name)
    top = stats.head(10)
    left, right = st.columns(2)
    with left.container(border=True):
        st.subheader(f"Penjualan kamar menurut {dimension.lower()}")
        horizontal(top, dimension, "Nilai", CITY, "market_value")
    with right.container(border=True):
        st.subheader("Seberapa sering pesanan mereka batal?")
        horizontal(top, dimension, "Tingkat batal", PEACH, "market_cancel")
    if len(stats) > len(top):
        st.caption("Kedua grafik menampilkan 10 kelompok dengan perkiraan penjualan kamar terbesar.")
    if stats.Nilai.sum() > 0:
        first = top.iloc[0]
        st.write(f'**{first[dimension]}** menyumbang **{number(first.Nilai / stats.Nilai.sum() * 100, 1)}%** '
                 f'dari perkiraan penjualan kamar pada pilihan ini. Dari {number(first.Reservasi)} reservasinya, '
                 f'{number(first.Batal)} batal.')
    with st.expander("Lihat semua kelompok tamu"):
        table(stats)
        export = stats.drop(columns="Malam_bertarif").rename(columns=METRICS)
        export[METRICS["Tingkat batal"]] *= 100
        download(export, "Unduh rincian", "nhg_pasar.csv", "market_csv")


def booking_patterns(data):
    st.subheader("Kamar apa yang banyak dipesan, dan kapan tamu memesan?")
    st.caption("Gunakan pola ini untuk memilih tipe kamar dan waktu promosi. Grafik hanya menghitung tamu yang jadi menginap.")
    realized = data[data.reservation_status.eq("Check-Out")].copy()
    if realized.empty:
        st.info("Belum ada tamu yang selesai menginap untuk pilihan ini.")
        return
    window = "Hari antara pemesanan dan kedatangan"
    realized[window] = pd.cut(realized.lead_time, [-1, 3, 7, 14, 30, 90, float("inf")],
                              labels=["0–3", "4–7", "8–14", "15–30", "31–90", "91+"])
    rooms = financial(realized, ["reserved_room_type", "hotel_name"])
    left, right = st.columns(2)
    with left.container(border=True):
        st.subheader("Tipe kamar yang paling banyak dipesan")
        st.caption("Jumlah pemesanan per tipe kamar. Arahkan kursor ke batang untuk melihat tarif rata-ratanya.")
        fig = px.bar(rooms, x="reserved_room_type", y="Reservasi", color="hotel_name", barmode="group",
                     color_discrete_map=HOTELS, labels=METRICS, hover_data={"ADR tertimbang": ":,.2f"})
        fig.update_xaxes(categoryorder="total descending")
        plot(fig, "room_mix")
    with right.container(border=True):
        st.subheader("Penjualan dari tamu yang memesan dekat atau jauh hari")
        st.caption(SALES_NOTE)
        stats = financial(realized, [window, "hotel_name"])
        plot(px.bar(stats, x=window, y="Nilai", color="hotel_name", color_discrete_map=HOTELS,
                    barmode="group", labels=METRICS), "booking_window")
    with st.expander("Bandingkan tarif dan jumlah malam per tipe kamar"):
        table(rooms[["reserved_room_type", "hotel_name", "Reservasi", "Malam", "ADR tertimbang", "Nilai"]])


def cancellations(data):
    st.subheader("Kalau tamu batal, berapa hari tersisa untuk mencari pengganti?")
    st.caption("Satu pesanan untuk tiga malam yang dibatalkan dihitung sebagai tiga malam batal.")
    left, right = st.columns(2)
    with left.container(border=True):
        st.subheader("Malam yang batal dalam seminggu sebelum tamu tiba")
        stats = financial(data, ["market_segment_name"]).rename(columns={"market_segment_name": "Kelompok pemesan"})
        stats["Kelompok pemesan"] = stats["Kelompok pemesan"].map(segment_name)
        horizontal(stats, "Kelompok pemesan", "Malam_dilepas", PEACH, "late_segments")
    with right.container(border=True):
        st.subheader("Kapan pembatalan tercatat?")
        canceled = data[data.is_cancellation].copy()
        if canceled.empty:
            st.info("Tidak ada pesanan yang dibatalkan pada pilihan ini.")
        else:
            days = (canceled.arrival_date - canceled.status_date).dt.days
            bands = ["Lewat jadwal tiba", "0–1", "2–3", "4–7", "8–14", "15–30", "31+"]
            canceled["Hari sebelum jadwal tiba"] = pd.cut(days, [-float("inf"), -1, 1, 3, 7, 14, 30, float("inf")], labels=bands)
            dist = canceled.groupby("Hari sebelum jadwal tiba", observed=True).total_nights.sum().reindex(bands, fill_value=0).reset_index()
            plot(px.bar(dist, x="Hari sebelum jadwal tiba", y="total_nights", color_discrete_sequence=[PEACH],
                        labels={"total_nights": "Jumlah malam yang batal"}), "cancel_window")
    with st.container(border=True):
        st.subheader("Lewat mana tamu biasanya memesan di saat terakhir?")
        days_left = st.slider("Berapa hari tersisa sebelum tamu dijadwalkan tiba?", 0, 30, 3, key="days_left")
        short = data[data.reservation_status.eq("Check-Out") & data.lead_time.le(days_left)]
        if short.empty:
            st.info("Tidak ada tamu yang memesan dalam rentang hari ini lalu menginap.")
            return
        by_channel = financial(short, ["distribution_channel_name"]).rename(columns={"distribution_channel_name": "Cara memesan"})
        by_channel["Cara memesan"] = by_channel["Cara memesan"].map(channel_name)
        st.caption(f'Menampilkan tamu yang memesan paling lama {days_left} hari sebelum tiba dan jadi menginap. '
                   'Saluran dengan malam terbanyak bisa dicoba saat ada kamar yang perlu ditawarkan lagi.')
        horizontal(by_channel, "Cara memesan", "Malam", RESORT, "channel_nights")
        with st.expander("Lihat jumlah pesanan dan malam per saluran"):
            table(by_channel[["Cara memesan", "Terealisasi", "Malam"]].sort_values("Malam", ascending=False))


def context(data, current, start, end):
    st.subheader("Saat pariwisata Portugal ramai, apakah hotel kita juga ramai?")
    market = market_data(current["revision"])
    first = pd.Timestamp(start).to_period("M").start_time
    last = pd.Timestamp(end).to_period("M").start_time
    with st.container(border=True):
        st.subheader("Kunjungan hotel dan pariwisata Portugal per bulan")
        signal = st.segmented_control("Angka pembanding dari Portugal", ["guests", "nights"], default="guests", key="ine_indicator",
                                      format_func=lambda v: {"guests": "Jumlah tamu", "nights": "Jumlah malam menginap"}[v]) or "guests"
        national = market[market.market_month.between(first, last) & market.indicator_code.eq(signal)]
        hotels = financial(data, ["arrival_month", "hotel_name"])
        hotel_metric = "Terealisasi" if signal == "guests" else "Malam"
        hotel_axis = "Reservasi yang menginap" if signal == "guests" else "Malam dari reservasi hotel"
        market_axis = "Tamu di Portugal" if signal == "guests" else "Malam menginap tamu di Portugal"
        fig = go.Figure()
        for name, series in hotels.groupby("hotel_name"):
            fig.add_scatter(x=series.arrival_month, y=series[hotel_metric], name=name, mode="lines+markers",
                            line_color=HOTELS.get(name, CITY))
        if not national.empty:
            fig.add_scatter(x=national.market_month, y=national.observation_value, name="Portugal (INE)",
                            mode="lines", line=dict(color=LILAC, dash="dot"), yaxis="y2")
        else:
            st.info("Angka nasional belum tersedia untuk bulan yang dipilih.")
        fig.update_layout(yaxis=dict(title=hotel_axis), yaxis2=dict(title=market_axis, overlaying="y", side="right",
                                                                     showgrid=False, automargin=True))
        plot(fig, "market_context")
        st.caption("Baca garis hotel di sumbu kiri dan garis Portugal di sumbu kanan. "
                   "Bandingkan bulan saat garis naik atau turun. Angka nasional selalu mencakup satu bulan penuh.")
        st.caption("Hotel menghitung pesanan yang jadi menginap. Portugal menghitung orang yang menginap."
                   if signal == "guests" else
                   "Hotel menghitung malam per pesanan. Portugal menghitung malam per orang.")
    left, right = st.columns(2)
    groups = data.assign(bulan=data.arrival_month)
    strata = groups.groupby(["hotel_name", "bulan"]).arrival_public_holiday.transform("nunique")
    calendar = groups[strata.eq(2)].copy()
    with left.container(border=True):
        st.subheader("Apakah pesanan lebih sering batal saat tanggal tiba jatuh pada hari libur?")
        if calendar.empty:
            st.info("Pilih periode yang memuat kedatangan saat libur nasional dan hari biasa di hotel yang sama.")
        else:
            calendar["Konteks"] = calendar.arrival_public_holiday.map({True: "Libur nasional", False: "Hari biasa"})
            stats = financial(calendar, ["Konteks", "hotel_name"])
            fig = px.bar(stats, x="Konteks", y="Tingkat batal", color="hotel_name", color_discrete_map=HOTELS,
                         barmode="group", hover_data=["Reservasi", "Malam"], labels={**METRICS, "Konteks": "Hari kedatangan"})
            fig.update_yaxes(tickformat=".0%")
            plot(fig, "holiday_context")
            detail = calendar.groupby(["hotel_name", "Konteks"]).agg(
                Reservasi=("source_row_number", "size"), **{"Rata-rata malam yang dipesan": ("total_nights", "mean")}).reset_index()
            st.caption("Perbandingan memakai hotel dan bulan yang punya kedatangan pada kedua jenis hari.")
            with st.expander("Jumlah pesanan dan lama menginap yang dipesan"):
                table(detail.rename(columns={"Konteks": "Hari kedatangan"}))
    with right.container(border=True):
        st.subheader("Setelah hari hujan, berapa persen pesanan yang batal mendadak?")
        risk = data[data.lead_time.ge(8) & data.status_date.ge(data.arrival_date - pd.Timedelta(days=7))].copy()
        analyzed = risk.dropna(subset=["lead_weather_mm"]).copy()
        if analyzed.empty:
            st.info("Belum ada pesanan dengan catatan hujan yang bisa dibandingkan pada pilihan ini.")
        else:
            analyzed["Hujan H−8"] = pd.cut(analyzed.lead_weather_mm, [-0.01, 0, 5, float("inf")], labels=["0 mm", ">0–5 mm", ">5 mm"])
            stats = analyzed.groupby(["hotel_name", "Hujan H−8"], observed=True).is_late_cancellation.agg(
                **{"Tingkat batal": "mean", "Observasi": "size"}).reset_index()
            fig = px.bar(stats, x="Hujan H−8", y="Tingkat batal", color="hotel_name", color_discrete_map=HOTELS,
                         barmode="group", hover_data=["Observasi"], labels={**METRICS, "Hujan H−8": "Hujan 8 hari sebelum tiba",
                         "Tingkat batal": "Persentase batal pada 0–7 hari sebelum tiba", "Observasi": "Jumlah pesanan"})
            fig.update_yaxes(tickformat=".0%")
            plot(fig, "weather_context")
            st.caption(f'{number(len(analyzed))} pesanan masih aktif seminggu sebelum tiba dan punya catatan hujan sehari sebelumnya. {number(len(risk) - len(analyzed))} pesanan tanpa catatan hujan dikeluarkan. Penyebab pembatalan tidak tercatat.')


def insights(data):
    lead = financial(data, ["hotel_name"]).nlargest(1, "Nilai").iloc[0]
    market = financial(data, ["guest_country_code"]).nlargest(7, "Nilai").copy()
    market["Negara asal"] = market.guest_country_code.map(country_name)
    late = financial(data, ["market_segment_name"]).nlargest(1, "Malam_dilepas").iloc[0]
    quick = data[data.reservation_status.eq("Check-Out") & data.lead_time.le(3)]
    swift = financial(quick, ["distribution_channel_name"]).nlargest(1, "Malam")
    with st.container(border=True):
        st.subheader("Penjualan kamar menurut asal tamu")
        st.caption(SALES_NOTE)
        horizontal(market, "Negara asal", "Nilai", LILAC, "insight_market", 7)
    notes = [
        ("Manajemen", "Penjualan kamar", f'Perkiraan penjualan kamar {lead.hotel_name} sebesar {number(lead.Nilai)}. '
         'Lihat tarif dan jumlah malam menginap untuk memahami angka ini.'),
        ("Tim reservasi", "Pesanan yang batal mendekati kedatangan",
         f'Kelompok {segment_name(late.market_segment_name)} mencatat {number(late.Malam_dilepas)} malam yang batal '
         'dalam tujuh hari terakhir sebelum tiba, termasuk hari kedatangan. Tim bisa memeriksa kembali pesanan kelompok ini lebih awal.'
         if late.Malam_dilepas else "Tidak ada pesanan yang batal dalam tujuh hari terakhir sebelum tiba pada pilihan ini."),
    ]
    if not swift.empty:
        channel = swift.iloc[0]
        message = (f'{channel_name(channel.distribution_channel_name)} mencatat {number(channel.Malam)} malam dari tamu yang '
                   'memesan paling lama tiga hari sebelum tiba. Coba saluran ini saat menawarkan kamar mendadak.')
    else:
        message = "Tidak ada tamu yang memesan dalam tiga hari sebelum tiba lalu menginap pada pilihan ini."
    notes.append(("Pemasaran", "Saluran untuk tawaran mendadak", message))
    for col, (owner, title, message) in zip(st.columns(len(notes)), notes):
        with col.container(border=True):
            st.caption(owner)
            st.markdown(f"**{title}**")
            st.write(message)


def data_status(current):
    quality, runs = quality_data(current["revision"])
    sources = pd.DataFrame(current["sources"])
    st.caption("Snapshot aktif dan proses terakhir dapat memiliki status berbeda.")
    st.dataframe(sources[["source_description", "published_at", "external_mode", "snapshot_id"]],
                 hide_index=True, width="stretch")
    if not quality.empty:
        st.dataframe(quality.drop(columns="run_id"), hide_index=True, width="stretch")
    st.dataframe(runs, hide_index=True, width="stretch")
    st.link_button("Buka Airflow", "http://localhost:8080")
