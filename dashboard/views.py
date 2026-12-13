"""Financial and operational views for NHG."""

import gzip
import json
from html import escape
from pathlib import Path

import altair as alt
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import psycopg
import streamlit as st

from dashboard.data import (
    booking_model_evaluation, classification_state, daily_risk, market_data, national_holiday_dates,
    quality_data, recovery_status, regional_stays, summary,
)

CITY = "#A4C7FF"
RESORT = "#9DDEC5"
LILAC = "#C2AEFA"
CANCEL_COLOR = LILAC
INK = "#E0DEEB"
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
SHORT_SEGMENTS = {**SEGMENTS, "Online TA": "Agen online", "Offline TA/TO": "Agen offline / tur",
                  "Direct": "Langsung", "Complementary": "Tanpa biaya"}
CUSTOMERS = {"Transient": "Perorangan", "Transient-Party": "Perorangan dengan pesanan terkait",
             "Contract": "Kontrak", "Group": "Grup", "Unknown": "Tidak tercatat"}
COUNTRY_NAMES = json.loads(Path(__file__).with_name("country_names.json").read_text(encoding="utf-8-sig"))
CHANNEL_NAMES = {"Direct": "Langsung", "Corporate": "Perusahaan", "TA/TO": "Agen perjalanan / operator tur",
                 "GDS": "Sistem distribusi global (GDS)", "Undefined": "Kanal tidak tercatat"}
px.defaults.color_discrete_sequence = [CITY, RESORT, LILAC]


def country_name(code):
    return COUNTRY_NAMES.get(code, code)


def segment_name(code):
    return SEGMENTS.get(code, code)


def channel_name(code):
    return CHANNEL_NAMES.get(code, code)


def number(value, digits=0):
    if pd.isna(value):
        return "-"
    return f"{value:,.{digits}f}".translate(str.maketrans(",.", ".,"))


def plot(fig, key, height=310, **interaction):
    font_family = "Inter, Segoe UI, sans-serif"
    fig.update_layout(template="plotly_dark", height=height, margin=dict(l=10, r=14, t=12, b=18),
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", separators=",.",
                      font=dict(family=font_family, color=INK, size=12), legend_title_text="",
                      legend=dict(orientation="h", y=1.12),
                      hoverlabel=dict(bgcolor="#14151b", bordercolor="#454652", align="left", namelength=0,
                                      font=dict(family=font_family, color="#f1f1f5", size=12)))
    trace_name_box = "<extra>%{fullData.name}</extra>"
    for trace in fig.data:
        template = trace.hovertemplate
        if isinstance(template, str) and template.endswith(trace_name_box):
            details = template.removesuffix(trace_name_box)
            trace.hovertemplate = f"<b>%{{fullData.name}}</b><br>{details}<extra></extra>"
    fig.update_xaxes(gridcolor="#353640", zerolinecolor="#393942", automargin=True)
    fig.update_yaxes(gridcolor="#353640", zerolinecolor="#393942", automargin=True)
    st.plotly_chart(fig, theme=None, width="stretch", key=key, config={"displayModeBar": False}, **interaction)


def download(data, label, filename, key):
    st.download_button(label, data.to_csv(index=False).encode("utf-8-sig"), filename, "text/csv", key=key)


def cards(values, trends=None):
    tiles = []
    tones = ("blue", "mint", "blue", "lilac", "mint")
    for index, (label, value, caption) in enumerate(values):
        tone = tones[index % len(tones)]
        spark = ""
        if trends:
            series = trends[index].fillna(0).clip(lower=0)
            peak = series.max()
            bars = "".join(f'<i style="height:{max(3, 100*v/peak if peak else 0):.1f}%"></i>' for v in series)
            spark = f'<span class="spark" aria-hidden="true">{bars}</span>'
        tiles.append(f'<div class="kpi {tone}"><div>{escape(label)}</div><strong>{escape(value)}</strong>'
                 f'<small>{escape(caption)}</small>{spark}</div>')
    st.html(f'<div class="nhg-metrics" style="--count:{len(tiles)}">' + "".join(tiles) + "</div>")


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


def hotel_comparison(data):
    hotels = financial(data, ["hotel_name"]).set_index("hotel_name").sort_index()
    legend = "".join(
        f'<span style="--hotel:{HOTELS.get(name, CITY)}"><i></i>{escape(name)}</span>'
        for name in hotels.index
    )
    cards = []
    for field, label, digits in [
        ("Nilai", SALES, 0), ("Malam", "Malam menginap", 0),
        ("ADR tertimbang", "Tarif rata-rata per malam", 2),
        ("Tingkat batal", "Tingkat pembatalan", 1),
        ("Malam_dilepas", "Malam batal mendadak", 0),
    ]:
        percent = field == "Tingkat batal"
        values = hotels[field] * 100 if percent else hotels[field]
        limit = 100 if percent else values.max()
        labels, dots, positions = [], [], []
        for name, value in values.items():
            color = HOTELS.get(name, CITY)
            present = pd.notna(value)
            formatted = number(value, digits) + ("%" if percent and present else "")
            labels.append(f'<div style="--hotel:{color}"><small>{escape(name)}</small>'
                          f'<strong>{formatted}</strong></div>')
            if present:
                position = float(value / limit * 100) if limit > 0 else 0
                dots.append(f'<i style="--hotel:{color};left:{position:.2f}%"></i>')
                positions.append(position)
        connector = ""
        difference = ""
        if len(positions) == 2:
            lower, upper = sorted(positions)
            connector = f'<b style="left:{lower:.2f}%;width:{upper - lower:.2f}%"></b>'
            gap = number(abs(values.iloc[0] - values.iloc[1]), digits)
            unit = " poin persentase" if percent else ""
            difference = f'<footer>Selisih <strong>{gap}{unit}</strong></footer>'
        cards.append(f'<div class="hotel-metric"><h4>{escape(label)}</h4>'
                     f'<div class="hotel-metric-values">{"".join(labels)}</div>'
                     f'<div class="hotel-metric-scale" aria-hidden="true">{connector}{"".join(dots)}</div>'
                     f'{difference}</div>')
    st.html(f'<div class="hotel-legend">{legend}</div><div class="hotel-metrics">{"".join(cards)}</div>')
    with st.expander("Lihat data per hotel"):
        table(hotels.reset_index())


def horizontal(data, dimension, measure, color, key, fields, filter_key=None, max_rows=10):
    chart = data.nlargest(max_rows, measure).sort_values(measure)
    fig = px.bar(chart, x=measure, y=dimension, orientation="h", color_discrete_sequence=[color],
                 hover_data=[name for name in ("Reservasi", "Terealisasi", "Malam") if name in chart and name != measure],
                 labels={**METRICS, dimension: ""}, custom_data=fields)
    if measure == "Tingkat batal":
        fig.update_xaxes(tickformat=".0%")
    analysis_plot(fig, key, fields, filter_key)


def analysis_filters(keys):
    active = st.session_state.setdefault("analysis_chart_filters", {})
    labels = {"guest_country_code": country_name, "market_segment_name": segment_name,
              "segmen": segment_name, "distribution_channel_name": channel_name,
              "customer_type": lambda v: CUSTOMERS.get(v, v)}
    selected = [key for key in keys if key in active]
    if selected:
        with st.container(horizontal=True):
            for key in selected:
                values = active[key]
                label = " · ".join(labels.get(field, str)(value) for field, value in values.items())
                st.button(f"{label} ×", key=f"clear_analysis_{key}", on_click=active.pop,
                          args=(key,), help="Lepas pilihan dari grafik")


def analysis_subset(data, keys):
    active = st.session_state.get("analysis_chart_filters", {})
    for key in keys:
        for field, value in active.get(key, {}).items():
            data = data[data[field].eq(value)]
    return data


def selectable_plot(fig, key, fields, filter_key=None, state_key="analysis_chart_filters"):
    filter_key = filter_key or key
    selected = st.session_state.get(state_key, {}).get(filter_key)
    revision_key = f"{state_key}_{filter_key}_revision"
    selection_key = f"{key}_{st.session_state.get(revision_key, 0)}_{selected is not None}"

    def select_mark():
        points = st.session_state[selection_key]["selection"]["points"]
        if points:
            active = st.session_state.setdefault(state_key, {})
            # Ignore late events from the figure that was just replaced.
            if active.get(filter_key) != selected:
                return
            point_data = points[-1].get("customdata") or []
            if len(point_data) < len(fields):
                return
            values = dict(zip(fields, point_data))
            if selected == values:
                active.pop(filter_key)
            else:
                active[filter_key] = values
            st.session_state[revision_key] = st.session_state.get(revision_key, 0) + 1

    fig.update_traces(marker_line_width=0, selector=dict(type="bar"))
    fig.update_layout(clickmode="event+select", bargap=.24)
    plot(fig, selection_key, on_select=select_mark, selection_mode="points")


def analysis_plot(fig, key, fields, filter_key=None):
    selectable_plot(fig, key, fields, filter_key)


STATUS_NAMES = {"Check-Out": "Menginap", "Canceled": "Batal", "No-Show": "Tidak datang"}
DAYS = ["Sen", "Sel", "Rab", "Kam", "Jum", "Sab", "Min"]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]
MONTH_LABELS = dict(enumerate(MONTHS, start=1))
SALES_YEAR_CHART = "overview_sales_year"
ORIGIN_FILTER = "overview_origin"
OVERVIEW_SEGMENT = "overview_segment_mix"
OVERVIEW_MONTH = "overview_calendar_month"
OVERVIEW_TOURISM = "overview_tourism"
OVERVIEW_HOLIDAY = "overview_holiday"
ARRIVAL_DAY_TYPES = {False: "Hari biasa", True: "Libur nasional"}
OVERVIEW_ROOM = "overview_room_rate"
OVERVIEW_STAY = "overview_stay_length"


def update_chart_filter(key, values):
    active = st.session_state.setdefault("chart_filters", {})
    if active.get(key) == values:
        active.pop(key)
    else:
        active[key] = values
    if key in (SALES_YEAR_CHART, ORIGIN_FILTER, OVERVIEW_SEGMENT):
        # Recreate the charts when a previous selection is restored.
        revision = f"{key}_revision"
        st.session_state[revision] = st.session_state.get(revision, 0) + 1


def overview_chart(chart, key, fields, height, filter_key=None):
    filter_key = filter_key or key
    selected = st.session_state.get("chart_filters", {}).get(filter_key)
    selection_key = f'{key}_{"_".join(str(selected[field]) for field in fields)}' if selected else key
    if filter_key in (SALES_YEAR_CHART, ORIGIN_FILTER, OVERVIEW_SEGMENT):
        selection_key = f'{selection_key}_{st.session_state.get(f"{filter_key}_revision", 0)}'

    def select_mark():
        points = st.session_state[selection_key]["selection"].get("pick", [])
        current = st.session_state.get("chart_filters", {}).get(filter_key)
        if points and current == selected:
            values = {field: points[-1].get(field) for field in fields}
            if all(value is not None for value in values.values()):
                update_chart_filter(filter_key, values)

    pick = alt.selection_point(name="pick", fields=fields, on="click", clear=False, toggle=False)
    chart = chart.add_params(pick).properties(
        height=height, background="transparent", padding={"top": 8, "right": 8, "bottom": 8, "left": 8}
    ).configure_view(stroke=None).configure_axis(
        gridColor="#353640", labelColor=INK, titleColor=INK, domain=False,
        labelFontSize=13, titleFontSize=13, labelPadding=7
    ).configure_legend(labelColor=INK, title=None, orient="top", labelFontSize=12, offset=12)
    st.altair_chart(chart, key=selection_key, theme=None, width="stretch", on_select=select_mark, selection_mode="pick")


def monthly_sales_by_year(data, first_year, selected_month):
    sales = financial(data, ["arrival_month"]).sort_values("arrival_month")
    sales["month"] = sales.arrival_month.dt.strftime("%Y-%m")
    sales["Bulan"] = sales.arrival_month.dt.month.map(dict(enumerate(MONTHS, start=1)))
    sales["Tahun"] = sales.arrival_month.dt.year.astype(str)
    years = list(sales.Tahun.unique())
    colors = [CITY, LILAC, RESORT]
    chart = alt.Chart(sales).mark_bar(cursor="pointer").encode(
        x=alt.X("Bulan:N", sort=MONTHS, scale=alt.Scale(domain=MONTHS), title=None,
                axis=alt.Axis(labelAngle=0, labelOverlap="greedy")),
        y=alt.Y("Nilai:Q", stack="zero", title=SALES, axis=alt.Axis(format="~s")),
        color=alt.Color("Tahun:N", sort=years, scale=alt.Scale(
            domain=years, range=[colors[(int(year) - first_year) % len(colors)] for year in years],
        )),
        order=alt.Order("Tahun:O", sort="ascending"),
        tooltip=["Bulan:N", "Tahun:N", alt.Tooltip("Nilai:Q", title=SALES, format=",.0f"),
                 alt.Tooltip("Malam:Q", title="Malam menginap", format=",.0f")],
    )
    if selected_month:
        chart = chart.encode(stroke=alt.value(INK), strokeWidth=alt.condition(
            alt.datum.month == selected_month, alt.value(2), alt.value(0),
        ))
    overview_chart(chart, SALES_YEAR_CHART, ["month"], 270)


@st.cache_data(show_spinner=False)
def world_countries():
    with gzip.open(Path(__file__).with_name("world_countries.geojson.gz"), "rt", encoding="utf-8") as source:
        return json.load(source)["features"]


def guest_origin_map(data, selected_country):
    stayed = data.loc[data.reservation_status.eq("Check-Out")]
    guests = stayed.groupby("guest_country_code", observed=True).total_guests.sum()
    total = stayed.total_guests.sum()
    boundaries = world_countries()
    rows = []
    for feature in boundaries:
        code = feature["id"]
        count = int(guests.get(code, 0))
        share = count / total if total else 0
        rows.append({
            "map_code": code,
            "guest_country_code": code if count else None,
            "Negara": country_name(code),
            "Porsi": share,
            "Jumlah tamu": number(count),
            "Porsi tamu": f"{number(share * 100, 2)}%",
        })
    peak = max(row["Porsi"] for row in rows)
    selected = alt.datum.guest_country_code == (selected_country or "")
    # Keep the GeoJSON inline in the lookup so Streamlit only serializes the guest counts as a table.
    chart = alt.Chart(pd.DataFrame(rows)).transform_lookup(
        lookup="map_code", from_=alt.LookupData(
            data=alt.InlineData(name="country_boundaries", values=boundaries), key="id",
        ), as_="boundary",
    ).mark_geoshape(cursor="pointer").encode(
        shape=alt.Shape("boundary:G"),
        color=alt.condition(
            alt.datum.Porsi > 0,
            alt.Color("Porsi:Q", title=None,
                      scale=alt.Scale(type="sqrt", domain=[0, max(peak, .01)],
                                      range=["#555076", LILAC, RESORT]),
                      legend=alt.Legend(orient="bottom", direction="horizontal", format=".0%",
                                        gradientLength=158, labelColor=INK, tickCount=4)),
            alt.value("#2D3040"),
        ),
        stroke=alt.condition(selected, alt.value("#F3EFFF"), alt.value("#171921")),
        strokeWidth=alt.condition(selected, alt.value(1.7), alt.value(.45)),
        tooltip=["Negara:N", "Jumlah tamu:N", "Porsi tamu:N"],
    ).project(type="equalEarth")
    overview_chart(chart, "overview_origin_map", ["guest_country_code"], 270, filter_key=ORIGIN_FILTER)


def overview_subset(data, active, exclude=(), match_exact_month=True):
    for key, filters in active.items():
        if key in exclude:
            continue
        for field, value in filters.items():
            if field == "month":
                if match_exact_month:
                    data = data[data.arrival_month.eq(pd.Timestamp(value))]
            elif field == "calendar_month":
                data = data[data.arrival_date.dt.month.eq(value)]
            elif field == "weekday":
                data = data[data.arrival_date.dt.dayofweek.eq(value)]
            elif field == "stay_nights":
                data = data[data.total_nights.clip(upper=15).eq(value)]
            else:
                data = data[data[field].eq(value)]
    return data


ARRIVAL_GRID = "overview_arrival_grid"


def arrival_grid_data(data, start, end):
    dates = pd.date_range(start, end, freq="D")
    keys = ["weekday", "calendar_month"]
    calendar = pd.DataFrame({"weekday": dates.dayofweek, "calendar_month": dates.month})
    days = calendar.groupby(keys).size().rename("Hari kalender")
    grouped = data.assign(weekday=data.arrival_date.dt.dayofweek,
                          calendar_month=data.arrival_date.dt.month,
                          realized=data.reservation_status.eq("Check-Out")).groupby(keys)
    grid = grouped.agg(Reservasi=("reservation_status", "size"), Kedatangan=("realized", "sum"),
                       Batal=("is_cancellation", "sum"), Penjualan=("room_value_proxy", "sum"))
    grid = grid.join(days, how="inner").reset_index()
    grid["Hari"] = grid.weekday.map(dict(enumerate(DAYS)))
    grid["Bulan"] = grid.calendar_month.map(MONTH_LABELS)
    grid["Kedatangan per hari"] = grid.Kedatangan / grid["Hari kalender"]
    grid["Penjualan per hari"] = grid.Penjualan / grid["Hari kalender"]
    grid["Tingkat pembatalan"] = grid.Batal / grid.Reservasi
    return grid


def arrival_heatmap(data, start, end, notes):
    metrics = {"Kedatangan": "Kedatangan per hari", "Penjualan": "Penjualan per hari",
               "Pembatalan (%)": "Tingkat pembatalan"}
    with st.container(horizontal=True, vertical_alignment="center", gap="small"):
        st.subheader("Pola kedatangan per hari dan bulan")
        mode = st.segmented_control("Metrik kalender", list(metrics), default="Kedatangan",
                                    label_visibility="collapsed", key="arrival_grid_metric") or "Kedatangan"
    field = metrics[mode]
    captions = {"Kedatangan": "Rata-rata reservasi yang terealisasi per hari kalender",
                "Penjualan": "Rata-rata estimasi penjualan kamar per hari kalender",
                "Pembatalan (%)": "Persentase status Canceled dari seluruh reservasi menurut jadwal kedatangan"}
    st.caption(captions[mode] + ". Pilih sel untuk menyaring grafik lain.")
    grid = arrival_grid_data(data, start, end)
    if grid.empty:
        st.info("Tidak ada reservasi dalam periode ini.")
        return
    percent = mode == "Pembatalan (%)"
    peak = grid.loc[grid[field].idxmax()]
    picked = st.session_state.get("chart_filters", {}).get(ARRIVAL_GRID, {})
    selected = ((alt.datum.weekday == picked.get("weekday", -1)) &
                (alt.datum.calendar_month == picked.get("calendar_month", -1)))
    low, high = float(grid[field].min()), float(peak[field])
    if low == high:
        low, high = 0., high or 1.
    heat = alt.Chart(grid).mark_rect(cornerRadius=3, cursor="pointer").encode(
        x=alt.X("Bulan:N", title=None, axis=alt.Axis(labelAngle=0, grid=False, ticks=False),
                scale=alt.Scale(domain=MONTHS, paddingInner=.035)),
        y=alt.Y("Hari:N", title=None, axis=alt.Axis(grid=False, ticks=False),
                scale=alt.Scale(domain=DAYS, paddingInner=.075)),
        stroke=alt.condition(selected, alt.value(INK), alt.value("transparent")),
        strokeWidth=alt.value(2),
        color=alt.Color(field + ":Q", scale=alt.Scale(domain=[low, high], zero=False, nice=False,
                        range=["#28243F", "#504481", "#7966B7", "#AA94E5", "#DECEFF"], interpolate="rgb"),
                        legend=alt.Legend(orient="bottom", direction="horizontal",
                                          format=".0%" if percent else "~s", gradientLength=220)),
        tooltip=["Hari:N", "Bulan:N", "Hari kalender:Q", "Reservasi:Q", "Kedatangan:Q",
                 alt.Tooltip("Kedatangan per hari:Q", format=".2f"),
                 alt.Tooltip("Penjualan:Q", title="Estimasi penjualan", format=",.2f"),
                 alt.Tooltip("Penjualan per hari:Q", format=",.2f"),
                 alt.Tooltip("Tingkat pembatalan:Q", format=".1%")])
    overview_chart(heat, ARRIVAL_GRID, ["weekday", "calendar_month"], 250)
    if notes and peak[field] > 0:
        value = number(peak[field] * 100, 1) + "%" if percent else number(peak[field], 2)
        st.caption(f"{field} tertinggi pada {peak.Hari} di bulan {peak.Bulan} ({value}).")


def management_overview(data, source, active, start, end, revision):
    color = alt.Color("hotel_name:N", title=None, scale=alt.Scale(domain=list(HOTELS), range=list(HOTELS.values())))
    notes = st.session_state.get("overview_notes", False)
    with st.container(border=True, key="panel_sales_area"):
        with st.container(horizontal=True, vertical_alignment="center"):
            st.subheader("Tren penjualan kamar")
            mode = st.segmented_control("Satuan", ["Nilai", "%"], default="Nilai",
                                        label_visibility="collapsed", key="sales_unit")
        share = mode == "%"
        st.caption("Kontribusi hotel terhadap penjualan bulanan" if share else "Estimasi penjualan menurut bulan kedatangan")
        # Calculate market share before isolating the selected hotel's series.
        trend_data = overview_subset(source, active, exclude=("overview_trend",))
        monthly = financial(trend_data, ["arrival_month", "hotel_name"]).sort_values("arrival_month")
        monthly["month"] = monthly.arrival_month.dt.strftime("%Y-%m")
        totals = monthly.groupby("month").Nilai.transform("sum")
        monthly["Porsi"] = monthly.Nilai.div(totals.where(totals.gt(0))).fillna(0)
        hotel = active.get("overview_trend", {}).get("hotel_name")
        if hotel:
            monthly = monthly.loc[monthly.hotel_name.eq(hotel)]
        unit = "Porsi" if share else "Nilai"
        single = monthly.hotel_name.nunique() == 1
        hotels = [h for h in HOTELS if h in monthly.hotel_name.values]
        base = alt.Chart(monthly).encode(
            x=alt.X("arrival_month:T", title=None, axis=alt.Axis(format="%b %y", tickCount=10, labelOverlap="greedy", grid=False)),
            y=alt.Y(unit + ":Q", stack=None if single else "zero", title=None,
                    scale=alt.Scale(domain=[0, 1]) if share else alt.Scale(zero=True),
                    axis=alt.Axis(format=".0%" if share else "~s")),
            color=alt.Color("hotel_name:N", title=None,
                            scale=alt.Scale(domain=hotels, range=[HOTELS[h] for h in hotels])),
            tooltip=[alt.Tooltip("month:N", title="Bulan"), alt.Tooltip("hotel_name:N", title="Hotel"),
                     alt.Tooltip("Nilai:Q", format=",.0f"), alt.Tooltip("Porsi:Q", format=".1%")])
        if monthly.month.nunique() == 1:
            chart = base.mark_bar(size=48, cursor="pointer")
        else:
            chart = (base.mark_line(point=True, cursor="pointer") if single else
                     base.mark_area(opacity=.32, line=True, cursor="pointer").encode(order=alt.Order("hotel_name:N")))
        overview_chart(chart, "overview_trend", ["hotel_name"], 250)
        if notes and monthly.Nilai.max() > 0:
            peak = monthly.groupby("month").Nilai.sum()
            st.caption(f"Penjualan tertinggi pada {peak.idxmax()} mencapai {number(peak.max())}.")
    calendar, right = st.columns([1.75, 1], gap="medium")
    with calendar.container(border=True, height="stretch", key="panel_arrival_grid"):
        arrival_heatmap(overview_subset(source, active, exclude=(ARRIVAL_GRID,)), start, end, notes)
    with right.container(border=True, height="stretch", key="panel_booking_status"):
        st.subheader("Hasil akhir pesanan")
        st.caption(f"Komposisi {number(len(data))} reservasi terpilih")
        status = data.reservation_status.value_counts().rename_axis("reservation_status").reset_index(name="Pesanan")
        status["Status"] = status.reservation_status.replace(STATUS_NAMES)
        status["Porsi"] = status.Pesanan / len(data)
        donut = alt.Chart(status).mark_arc(innerRadius=66, outerRadius=96, padAngle=.03, cornerRadius=4, cursor="pointer").encode(
            theta="Pesanan:Q", color=alt.Color("Status:N", scale=alt.Scale(domain=list(STATUS_NAMES.values()),
            range=[RESORT, LILAC, "#F2C9A8"]), legend=alt.Legend(orient="bottom", columns=3)),
            tooltip=["Status:N", "Pesanan:Q", alt.Tooltip("Porsi:Q", format=".1%")])
        overview_chart(donut, "overview_status", ["reservation_status"], 250)
        if notes:
            st.caption(f'{number(data.is_late_cancellation.sum())} pembatalan terjadi 0–7 hari sebelum kedatangan.')
    mix, markets = st.columns([1, 1.65], gap="medium")
    with mix.container(border=True, height="stretch", key="panel_segment_share"):
        st.subheader("Porsi pesanan per segmen")
        st.caption("Pilih segmen untuk menyaring tampilan")
        segment_booking_share(overview_subset(source, active, exclude=(OVERVIEW_SEGMENT,)))
    with markets.container(border=True, height="stretch", key="panel_top_markets"):
        st.subheader("Pasar utama")
        st.caption("Negara asal dengan estimasi penjualan tertinggi · tren bulanan")
        frame = overview_subset(source, active, exclude=(ORIGIN_FILTER,))
        top = financial(frame, ["guest_country_code"]).nlargest(8, "Nilai").reset_index(drop=True)
        monthly = frame.groupby(["guest_country_code", "arrival_month"], observed=True).room_value_proxy.sum().unstack()
        monthly = monthly.reindex(columns=pd.date_range(start.to_period("M").start_time, end, freq="MS")).fillna(0)
        top["Negara"] = top.guest_country_code.map(country_name)
        top["Tren"] = [monthly.loc[c].tolist() for c in top.guest_country_code]
        top["Batal"] = top["Tingkat batal"] * 100
        rank_key = "market_rank_" + str(st.session_state.get(f"{ORIGIN_FILTER}_revision", 0))

        def pick_market():
            rows = st.session_state[rank_key]["selection"]["rows"]
            if rows:
                update_chart_filter(ORIGIN_FILTER, {"guest_country_code": top.iloc[rows[0]].guest_country_code})
        st.dataframe(top[["Negara", "Reservasi", "Nilai", "Tren", "Batal"]], hide_index=True, width="stretch",
                     on_select=pick_market, selection_mode="single-row", key=rank_key,
                     column_config={"Nilai": st.column_config.NumberColumn("Penjualan", format="localized"),
                                    "Tren": st.column_config.AreaChartColumn("Tren", y_min=0),
                                    "Batal": st.column_config.ProgressColumn("Batal", min_value=0, max_value=100, format="%.1f%%")})
        if notes and not top.empty:
            st.caption(f"Pasar teratas: {top.iloc[0].Negara} dengan {number(top.iloc[0].Reservasi)} reservasi.")
    geo, channel = st.columns([1.25, 1], gap="medium")
    with geo.container(border=True, height="stretch", key="panel_guest_origin"):
        st.subheader("Peta asal tamu")
        st.caption("Kontribusi negara terhadap jumlah tamu yang menginap")
        guest_origin_map(frame, active.get(ORIGIN_FILTER, {}).get("guest_country_code"))
    with channel.container(border=True, height="stretch", key="panel_channels"):
        st.subheader("Kinerja kanal pemesanan")
        st.caption("Estimasi penjualan kamar dari reservasi terealisasi")
        channels = financial(data, ["distribution_channel_name", "hotel_name"])
        channels["Kanal"] = channels.distribution_channel_name.map(channel_name).replace(
            {"Agen perjalanan / operator tur": "Agen / tur", "Sistem distribusi global (GDS)": "GDS"})
        chart = alt.Chart(channels).mark_bar(cursor="pointer", size=22).encode(
            x=alt.X("Nilai:Q", title=None, axis=alt.Axis(format="~s", tickCount=5)),
            y=alt.Y("Kanal:N", sort="-x", title=None), color=color,
            tooltip=["Kanal:N", alt.Tooltip("hotel_name:N", title="Hotel"), "Malam:Q", alt.Tooltip("Nilai:Q", title="Penjualan", format=",.0f")])
        overview_chart(chart, "overview_channels", ["distribution_channel_name", "hotel_name"], 270)
    overview_room_charts(source, active)
    with st.expander("Analisis tambahan"):
        detail = st.segmented_control("Analisis", ["Hotel", "Pembatalan", "Data eksternal"], key="more_business")
        if detail == "Hotel":
            hotel_comparison(data)
        elif detail == "Pembatalan":
            monthly_cancellation_rate(data)
        elif detail == "Data eksternal":
            overview_external_charts(source, active, start, end, (start, end), revision)
    with st.expander("Cara membaca angka"):
        st.caption(SALES_NOTE)


def overview(data, history, start, end, coverage_start, revision, *, clean=False):
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    arrival_range = (start, end)
    active = st.session_state.setdefault("chart_filters", {})
    if clean and "overview_trend" in active:
        active["overview_trend"].pop("month", None)
    active.pop("overview_segment_sales", None)
    active.pop("overview_semester", None)
    active.pop("overview_risk_by_hotel", None)
    source = data
    selected_sales_month = active.get(SALES_YEAR_CHART, {}).get("month")
    selected_country = active.get(ORIGIN_FILTER, {}).get("guest_country_code")
    if active:
        labels = {"guest_country_code": country_name, "reservation_status": lambda v: STATUS_NAMES.get(v, v),
                  "distribution_channel_name": channel_name, "weekday": lambda v: DAYS[int(v)],
                  "month": lambda v: f"{MONTHS[int(v[5:7]) - 1]} {v[:4]}",
                  "market_segment_name": segment_name, "calendar_month": MONTH_LABELS.get,
                  "arrival_public_holiday": ARRIVAL_DAY_TYPES.get,
                  "stay_nights": lambda v: "15+ malam" if v == 15 else f"{v} malam"}
        chart_names = {"overview_trend": "Tren penjualan", ORIGIN_FILTER: "Negara asal",
                       "overview_status": "Hasil akhir", "overview_channels": "Kanal",
                       ARRIVAL_GRID: "Hari dan bulan", "overview_weekdays": "Hari kedatangan", "overview_drivers": "Malam dan tarif",
                       "overview_late": "Pembatalan mendadak", SALES_YEAR_CHART: "Penjualan per bulan",
                       OVERVIEW_SEGMENT: "Segmen", OVERVIEW_MONTH: "Bulan kedatangan", OVERVIEW_TOURISM: "Lama menginap di wilayah",
                       "overview_weather_rate": "Suhu dan tarif", OVERVIEW_HOLIDAY: "Hari kedatangan",
                       OVERVIEW_ROOM: "Tipe kamar", OVERVIEW_STAY: "Lama menginap"}
        with st.container(horizontal=True, vertical_alignment="center"):
            for key, filters in active.items():
                picked = [str(labels.get(field, str)(value)) for field, value in filters.items()]
                st.button(f"{chart_names[key]} · {' · '.join(picked)} ×", key=f"clear_{key}",
                          on_click=active.pop, args=(key,), help="Lepas pilihan dari grafik ini")
            if len(active) > 1:
                st.button("Hapus semua pilihan grafik", key="clear_chart_filters",
                          on_click=active.clear)
        for filters in active.values():
            if "month" in filters:
                month_start = pd.Timestamp(filters["month"])
                start = max(start, month_start)
                end = min(end, month_start + pd.offsets.MonthEnd(1))
    data = overview_subset(source, active)
    if data.empty:
        st.info("Tidak ada pesanan yang cocok. Hapus filter grafik atau ubah pilihan di atas.")
        return
    control = summary(data)
    nights = int(data.loc[data.reservation_status.eq("Check-Out"), "total_nights"].sum())
    priced_nights = int(data.loc[data.room_value_proxy.notna(), "total_nights"].sum())
    value = data.room_value_proxy.sum()
    prior_start, prior_end = start - pd.DateOffset(years=1), end - pd.DateOffset(years=1)
    comparison = "Tarif × malam menginap"
    if prior_start >= coverage_start:
        prior_rows = history.loc[history.arrival_date.between(prior_start, prior_end)]
        prior = overview_subset(prior_rows, active, match_exact_month=False).room_value_proxy.sum()
        period = f"{prior_start:%d/%m/%y} - {prior_end:%d/%m/%y}"
        comparison = (f"{number((value / prior - 1) * 100, 1)}% dibanding {period}"
                      if prior > 0 else f"Penjualan pembanding 0 pada {period}")
    by_month = financial(data, ["arrival_month"]).sort_values("arrival_month")
    with st.container(key="overview_kpis" if clean else "performance_kpis"):
        cards([
            ("Total reservasi", number(len(data)), "Seluruh status pesanan"),
            (SALES, number(value), comparison),
            ("Malam menginap", number(nights), f'{number(control["check_outs"])} reservasi menginap'),
            ("Tarif rata-rata per malam", number(value / priced_nights if priced_nights else None, 2), "Per malam bertarif valid"),
            ("Tingkat pembatalan", number(control["cancellation_rate"]*100,1)+"%", f'{number(control["cancellations"])} pesanan batal'),
        ], [by_month.Reservasi, by_month.Nilai, by_month.Malam, by_month["ADR tertimbang"], by_month["Tingkat batal"]])
    if clean:
        return management_overview(data, source, active, start, end, revision)
    with st.container(key="overview_primary_charts" if clean else "performance_primary_charts"):
        left, status_col, right = st.columns([2, 1.08, 1.16] if clean else [1.6, 1, 1.15],
                                         gap="medium" if clean else "small")
    card_height = "stretch" if clean else "content"
    with left.container(border=True, height=card_height, key="trend_card"):
        st.subheader("Tren penjualan kamar", help="Menurut bulan kedatangan. Klik titik untuk menyaring.")
        monthly = financial(data, ["arrival_month", "hotel_name"])
        monthly["month"] = monthly.arrival_month.dt.strftime("%Y-%m")
        hotel_color = alt.Color("hotel_name:N", title=None, scale=alt.Scale(domain=list(HOTELS), range=list(HOTELS.values())))
        fig = px.line(monthly, x="arrival_month", y="Nilai", color="hotel_name", markers=True,
                      color_discrete_map=HOTELS, labels=METRICS, custom_data=["month", "hotel_name"],
                      hover_data={"Malam": True, "ADR tertimbang": ":.2f"})
        fig.update_layout(clickmode="event+select")
        fig.update_traces(marker_size=6)
        fig.update_xaxes(title=None, nticks=5)
        fig.update_yaxes(title=None)

        trend_key = "overview_trend_active" if "overview_trend" in active else "overview_trend"

        def pick_month():
            points = st.session_state[trend_key]["selection"]["points"]
            if points:
                month, hotel = points[-1]["customdata"][:2]
                update_chart_filter("overview_trend", {"month": month, "hotel_name": hotel})

        plot(fig, trend_key, 245, on_select=pick_month, selection_mode="points")
    with right.container(border=True, height=card_height, key="origin_card"):
        st.subheader("5 pasar terbesar", help="Porsi penjualan kamar menurut negara asal. Klik batang untuk menyaring.")
        countries = financial(data, ["guest_country_code"])
        top = countries.nlargest(5, "Nilai").copy()
        top["Negara"] = top.guest_country_code.map(country_name)
        total = countries.Nilai.sum()
        top["Kontribusi"] = top.Nilai / total if total else 0.
        base = alt.Chart(top).encode(y=alt.Y("Negara:N", sort="-x", title=None),
                                     x=alt.X("Kontribusi:Q", title=None, axis=alt.Axis(format=".0%", tickCount=3),
                                             scale=alt.Scale(domain=[0, max(.01, top.Kontribusi.max()*1.3)])))
        bars = base.mark_bar(color=LILAC, cursor="pointer").encode(
            tooltip=["Negara:N", alt.Tooltip("Kontribusi:Q", format=".1%"), alt.Tooltip("Nilai:Q", title=SALES)])
        overview_chart(bars, ORIGIN_FILTER, ["guest_country_code"], 245)
    with status_col.container(border=True, height=card_height, key="status_card"):
        st.subheader("Hasil akhir pesanan", help=f"{number(len(data))} reservasi. Klik bagian grafik untuk menyaring.")
        status = data.reservation_status.value_counts().rename_axis("reservation_status").reset_index(name="Pesanan")
        status["Status"] = status.reservation_status.replace(STATUS_NAMES)
        chart = alt.Chart(status).mark_arc(innerRadius=53, outerRadius=84, cursor="pointer").encode(
            theta="Pesanan:Q", color=alt.Color("Status:N", scale=alt.Scale(domain=list(STATUS_NAMES.values()),
                range=[RESORT, LILAC, "#F2C9A8"]), legend=alt.Legend(columns=2, labelLimit=110) if clean else alt.Undefined),
            tooltip=["Status:N", "Pesanan:Q"])
        overview_chart(chart, "overview_status", ["reservation_status"], 245)

    def show_comparison():
        with st.container(border=True, key="panel_hotel_comparison"):
            st.subheader("Perbandingan hotel")
            hotel_comparison(data)

    def show_guest_map(container):
        with container.container(border=True, key="panel_guest_origin"):
            st.subheader("Peta asal tamu", help="Porsi tamu yang menginap. Klik negara untuk menyaring.")
            guest_origin_map(overview_subset(source, active, exclude=(ORIGIN_FILTER,)), selected_country)

    def show_yearly_sales(container):
        with container.container(border=True, key="panel_monthly_sales_by_year"):
            st.subheader("Penjualan kamar per bulan dan tahun", help="Klik batang untuk memilih tahun. Klik lagi untuk melepas pilihan.")
            sales_data = overview_subset(source, active, exclude=(SALES_YEAR_CHART,))
            if selected_sales_month:
                month = pd.Timestamp(selected_sales_month)
                sales_data = sales_data[sales_data.arrival_month.dt.year.eq(month.year)]
                st.caption(f"Tahun {month.year}")
            monthly_sales_by_year(sales_data, coverage_start.year, selected_sales_month)

    section = None
    if clean:
        show_comparison()
        st.subheader("Pendalaman data")
        section = st.segmented_control(
            "Pilih analisis tambahan", ["Pasar & tamu", "Penjualan & kamar", "Pembatalan & model", "Data eksternal"],
            key="overview_detail", label_visibility="collapsed",
        )
    if not clean or section == "Pasar & tamu":
        overview_guest_charts(source, active, start, end)
    if not clean or section == "Pembatalan & model":
        overview_cancellation_charts(source, active)
    if not clean or section == "Data eksternal":
        overview_external_charts(source, active, start, end, arrival_range, revision)
    if not clean:
        overview_room_charts(source, active)
    if not clean or section == "Pasar & tamu":
        channel_col, week_col = st.columns(2)
        with channel_col.container(border=True, key="channel_card"):
            st.subheader("Malam menginap per kanal")
            channels = financial(data, ["distribution_channel_name", "hotel_name"])
            channels["Kanal"] = channels.distribution_channel_name.replace(CHANNEL_NAMES).replace(
                {"Agen perjalanan / operator tur": "Agen / tur", "Sistem distribusi global (GDS)": "GDS"})
            chart = alt.Chart(channels).mark_bar(cursor="pointer").encode(
                x=alt.X("Malam:Q", title=None, axis=alt.Axis(tickCount=5, format="~s")),
                y=alt.Y("Kanal:N", sort="-x", title=None, axis=alt.Axis(labelOverlap=False)),
                color=hotel_color, tooltip=["Kanal:N", alt.Tooltip("hotel_name:N", title="Hotel"), "Malam:Q"])
            overview_chart(chart, "overview_channels", ["distribution_channel_name", "hotel_name"], 258)
        with week_col.container(border=True, key="weekday_card"):
            st.subheader("Hari kedatangan tamu")
            stayed = data.loc[data.reservation_status.eq("Check-Out")]
            counts = stayed.groupby([stayed.arrival_date.dt.dayofweek.rename("weekday"), "hotel_name"],
                                    observed=True).size().reset_index(name="Pesanan")
            counts["Hari"] = counts.weekday.map(dict(enumerate(DAYS)))
            chart = alt.Chart(counts).mark_bar(cursor="pointer").encode(
                x=alt.X("Hari:N", sort=DAYS, title=None, axis=alt.Axis(labelAngle=0)),
                xOffset="hotel_name:N", color=hotel_color,
                y=alt.Y("Pesanan:Q", title=None, axis=alt.Axis(tickCount=5, format="~s")),
                tooltip=["Hari:N", alt.Tooltip("hotel_name:N", title="Hotel"), "Pesanan:Q"])
            overview_chart(chart, "overview_weekdays", ["weekday", "hotel_name"], 258)
        if clean:
            show_guest_map(st)
    if not clean or section in ("Penjualan & kamar", "Pembatalan & model"):
        month_axis = alt.X("month:O", title=None, scale=alt.Scale(paddingInner=.22, paddingOuter=.18),
                           axis=alt.Axis(labelAngle=0, labelOverlap="greedy",
                                         labelExpr="timeFormat(toDate(datum.value + '-01T12:00:00'), '%b %y')"))
        by_hotel = alt.XOffset("hotel_name:N", scale=alt.Scale(domain=list(HOTELS), paddingInner=.18))
        monthly_bars = alt.Chart(monthly).mark_bar(
            cursor="pointer", cornerRadiusEnd=3, size=alt.ExprRef(expr="min(22, bandwidth('xOffset'))")
        ).encode(x=month_axis, xOffset=by_hotel, color=hotel_color)
        def show_monthly_drivers(container):
            with container.container(border=True, key="panel_drivers"):
                st.subheader("Malam menginap dan tarif per bulan")
                with st.container(key="monthly_driver_control"):
                    measure = st.segmented_control("Tampilkan", ["Malam menginap", "Tarif rata-rata"],
                                                   default="Malam menginap", key="driver_measure",
                                                   label_visibility="collapsed") or "Malam menginap"
                field = "Malam" if measure == "Malam menginap" else "ADR tertimbang"
                chart = monthly_bars.encode(
                    y=alt.Y(f"{field}:Q", title=measure),
                    tooltip=[alt.Tooltip("month:N", title="Bulan"), alt.Tooltip("hotel_name:N", title="Hotel"), "Malam:Q",
                             alt.Tooltip("ADR tertimbang:Q", title="Tarif rata-rata", format=".2f")])
                overview_chart(chart, "overview_drivers", ["month", "hotel_name"], 265)

        def show_late_cancellations(container):
            with container.container(border=True, key="panel_late"):
                st.subheader("Malam yang dibatalkan mendadak")
                with st.container(key="monthly_late_note"):
                    st.caption("Pesanan yang batal 0-7 hari sebelum kedatangan.")
                chart = monthly_bars.encode(
                    y=alt.Y("Malam_dilepas:Q", title="Malam dibatalkan", scale=alt.Scale(zero=True)),
                    tooltip=[alt.Tooltip("month:N", title="Bulan"), alt.Tooltip("hotel_name:N", title="Hotel"),
                             alt.Tooltip("Malam_dilepas:Q", title="Malam dibatalkan")])
                overview_chart(chart, "overview_late", ["month", "hotel_name"], 265)

        if not clean:
            drivers_col, late_col = st.columns(2)
            show_monthly_drivers(drivers_col)
            show_late_cancellations(late_col)
            sales_col, map_col = st.columns([1.15, 1], gap="medium")
            show_yearly_sales(sales_col)
            show_guest_map(map_col)
            show_comparison()
        elif section == "Penjualan & kamar":
            sales_col, drivers_col = st.columns([1.15, 1], gap="medium")
            show_yearly_sales(sales_col)
            show_monthly_drivers(drivers_col)
            overview_room_charts(source, active)
        else:
            show_late_cancellations(st)
    with st.expander("Cara membaca angka"):
        st.caption(SALES_NOTE + " Hasilnya dikelompokkan menurut tanggal kedatangan. Untuk mengetahui uang yang benar-benar diterima, gunakan catatan pembayaran hotel.")
        st.caption(f"Data kedatangan tersedia mulai {coverage_start:%d/%m/%Y}. Kartu menampilkan perubahan penjualan jika periode yang sama pada tahun sebelumnya tercakup penuh dan memiliki penjualan.")


def overview_guest_charts(source, active, start, end):
    mix_col, guests_col = st.columns([1, 1.1])
    with mix_col.container(border=True, key="panel_segment_share"):
        st.subheader("Porsi pesanan per segmen")
        st.caption("Persentase dari seluruh pesanan pada pilihan ini.")
        segment_booking_share(overview_subset(source, active, exclude=(OVERVIEW_SEGMENT,)))
    month_data = overview_subset(source, active, exclude=(OVERVIEW_MONTH,))
    with guests_col.container(border=True, key="panel_monthly_guests"):
        st.subheader("Rata-rata jumlah tamu per bulan")
        st.caption("Jumlah orang yang menginap, dirata-ratakan untuk bulan yang sama antartahun.")
        monthly_guest_average(month_data, start, end)


def overview_cancellation_charts(source, active):
    with st.container(key="overview_cancellation_panels"):
        actual_col, model_col = st.columns(2)
    with actual_col.container(border=True, height="stretch", key="panel_actual_cancellation_by_month"):
        st.subheader("Tingkat pembatalan per bulan")
        st.caption("Pesanan yang batal dibagi seluruh pesanan, menurut bulan rencana kedatangan.")
        monthly_cancellation_rate(overview_subset(source, active, exclude=(OVERVIEW_MONTH, "overview_status")))
    with model_col.container(border=True, height="stretch", key="panel_overview_catboost"):
        st.subheader("Ketepatan prediksi CatBoost")
        st.caption("Dari 100 pesanan uji, berapa yang status akhirnya diprediksi dengan benar?")
        catboost_accuracy()


def overview_external_charts(source, active, start, end, arrival_range, revision):
    with st.container(border=True, key="panel_weather_rate"):
        st.subheader("Tarif kamar dan suhu per bulan")
        weather_rate(overview_subset(source, active, exclude=("overview_weather_rate",)))
    with st.container(key="overview_external_panels"):
        market_col, holiday_col = st.columns(2)
    with market_col.container(border=True, height="stretch", key="panel_overview_tourism"):
        st.subheader("Lama menginap dibanding hotel di wilayahnya")
        current = overview_subset(source, active, exclude=(OVERVIEW_TOURISM,))
        regional_stay_comparison(current, start, end, revision)
    with holiday_col.container(border=True, height="stretch", key="panel_overview_holiday"):
        st.subheader("Apakah pesanan lebih ramai saat libur?")
        current = overview_subset(source, active, exclude=(OVERVIEW_HOLIDAY,))
        overview_holiday_demand(current, active, arrival_range, revision)


def overview_room_charts(source, active):
    rates_col, stays_col = st.columns(2)
    stayed = source.loc[source.reservation_status.eq("Check-Out")]
    with rates_col.container(border=True, key="panel_room_rate_distribution"):
        st.subheader("Sebaran tarif kamar")
        st.caption("Tarif kamar per malam. Klik titik median untuk menyaring.")
        room_rate_distribution(overview_subset(stayed, active, exclude=(OVERVIEW_ROOM,)))
    with stays_col.container(border=True, key="panel_stay_length"):
        st.subheader("Sebaran lama menginap")
        st.caption("Jumlah reservasi terealisasi menurut durasi menginap.")
        stay_length_share(overview_subset(stayed, active, exclude=(OVERVIEW_STAY,)))


def segment_booking_share(data):
    segments = data.market_segment_name.value_counts().rename_axis("market_segment_name").reset_index(name="Pesanan")
    segments["Segmen"] = segments.market_segment_name.map(lambda code: SHORT_SEGMENTS.get(code, code))
    segments["Porsi pesanan"] = segments.Pesanan / len(data)
    segments["Porsi"] = segments["Porsi pesanan"].map(
        lambda share: f"{number(share * 100, 1)}%" if share >= .001 else "<0,1%",
    )
    segments["Jumlah pesanan"] = segments.Pesanan.map(number)
    colors = [CITY, LILAC, RESORT, "#F2C9A8", "#DCB3CB", "#F1DEA6", "#A8B3DA", "#C9CDD9"]
    selected = st.session_state.get("chart_filters", {}).get(OVERVIEW_SEGMENT, {}).get("market_segment_name")
    radius = "max(0, min(width / 2 - 6, height / 2 - 8, 120))"
    chart = alt.Chart(segments).mark_arc(
        innerRadius=alt.ExprRef(expr=f"{radius} * 0.56"),
        outerRadius=alt.ExprRef(expr=radius),
        cursor="pointer",
    ).encode(
        theta="Pesanan:Q",
        order=alt.Order("Pesanan:Q", sort="descending"),
        color=alt.Color("Segmen:N", sort=segments.Segmen.tolist(), scale=alt.Scale(range=colors),
                        legend=alt.Legend(orient="bottom", columns=2, labelLimit=105, rowPadding=3)),
        stroke=alt.condition(alt.datum.market_segment_name == (selected or ""),
                             alt.value("#F3EFFF"), alt.value("#1c1d23")),
        strokeWidth=alt.condition(alt.datum.market_segment_name == (selected or ""), alt.value(2), alt.value(.5)),
        tooltip=["Segmen:N", "Jumlah pesanan:N", "Porsi:N"],
    )
    overview_chart(chart, OVERVIEW_SEGMENT, ["market_segment_name"], 265)


def monthly_guest_average(data, start, end):
    stays = data.loc[data.reservation_status.eq("Check-Out")]
    periods = pd.period_range(start, end, freq="M")
    totals = stays.groupby(["hotel_name", stays.arrival_month.dt.to_period("M").rename("periode")],
                           observed=True).total_guests.sum()
    index = pd.MultiIndex.from_product([sorted(data.hotel_name.unique()), periods], names=totals.index.names)
    monthly = totals.reindex(index, fill_value=0).reset_index()
    monthly["calendar_month"] = monthly.periode.dt.month
    averages = monthly.groupby(["calendar_month", "hotel_name"], observed=True).agg(
        **{"Rata-rata tamu": ("total_guests", "mean"), "Periode": ("total_guests", "size")},
    ).reset_index()
    averages["Bulan"] = averages.calendar_month.map(MONTH_LABELS)
    fig = px.line(averages, x="Bulan", y="Rata-rata tamu", color="hotel_name", markers=True,
                  color_discrete_map=HOTELS, category_orders={"Bulan": MONTHS},
                  custom_data=["calendar_month", "hotel_name", "Periode"], labels=METRICS)
    fig.update_traces(marker_size=8,
                      hovertemplate=("Bulan <b>%{x}</b><br>Rata-rata tamu <b>%{y:,.0f} orang</b>"
                                     "<br>Periode <b>%{customdata[2]}</b><extra>%{fullData.name}</extra>"))
    fig.update_yaxes(rangemode="tozero")
    selectable_plot(fig, "overview_monthly_guests", ["calendar_month", "hotel_name"], OVERVIEW_MONTH,
                    state_key="chart_filters")


def monthly_cancellation_rate(data):
    counts = data.groupby([data.arrival_date.dt.month.rename("calendar_month"), "hotel_name"],
                          observed=True).is_cancellation.agg(Batal="sum", Reservasi="size").reset_index()
    counts["Tingkat batal"] = counts.Batal / counts.Reservasi
    counts["Bulan"] = counts.calendar_month.map(MONTH_LABELS)
    fields = ["calendar_month", "hotel_name"]
    fig = px.bar(counts, x="Bulan", y="Tingkat batal", color="hotel_name", barmode="group",
                 color_discrete_map=HOTELS, category_orders={"Bulan": MONTHS}, labels=METRICS,
                 custom_data=[*fields, "Batal", "Reservasi"])
    fig.update_yaxes(tickformat=".0%")
    fig.update_traces(hovertemplate=("%{x}<br>%{customdata[2]:,} dari %{customdata[3]:,} pesanan batal"
                                     "<br>%{y:.1%}<extra>%{fullData.name}</extra>"))
    selectable_plot(fig, "overview_monthly_cancellations", fields, OVERVIEW_MONTH, state_key="chart_filters")


def catboost_accuracy():
    try:
        evaluation = booking_model_evaluation()
    except psycopg.Error:
        st.info("Laporan CatBoost belum bisa dibaca dari Data Mart.")
        return
    report = evaluation["report"] if evaluation else {}
    if report.get("selected_before_test") != "catboost_agency" or not report.get("selected_by_hotel"):
        st.info("Hasil uji CatBoost + profil dan agen per hotel belum tersedia.")
        return
    panels = []
    for hotel in HOTELS:
        metrics = report["selected_by_hotel"].get(hotel)
        if not metrics or not metrics["rows"]:
            panels.append(f'<div>{escape(hotel)}<p>Belum ada data uji</p></div>')
            continue
        matrix = metrics["confusion_matrix"]
        correct = matrix[0][0] + matrix[1][1]
        total = metrics["rows"]
        share = round(100 * correct / total)
        detail = f"{number(correct)} dari {number(total)} prediksi benar"
        cells = '<i class="correct"></i>' * share + '<i></i>' * (100 - share)
        panels.append(
            f'<div class="accuracy-hotel" title="{detail}"><strong>{escape(hotel)}</strong>'
            f'<div class="accuracy-value">{share} <small>dari 100</small></div>'
            f'<div class="accuracy-grid" role="img" aria-label="{detail}">{cells}</div></div>'
        )
    st.html('<div class="accuracy-pair">' + "".join(panels) + '</div>'
            '<div class="accuracy-key"><span>Benar</span><span>Keliru</span></div>')


def monthly_weather_rates(data):
    rates = financial(data, ["arrival_month"]).set_index("arrival_month")
    days = data.drop_duplicates("arrival_date").groupby("arrival_month").arrival_temp_max_c
    return rates.assign(rate=rates["ADR tertimbang"], temperature=days.mean(), days=days.count())


def weather_rate(data):
    locations = {"City Hotel": "Lisboa", "Resort Hotel": "Algarve"}
    hotels = [hotel for hotel in locations if hotel in data.hotel_name.unique()]
    if not hotels:
        st.info("Tidak ada pesanan dalam pilihan ini.")
        return
    hotel = st.radio("Lokasi hotel", hotels, horizontal=True, key="overview_weather_hotel",
                     format_func=lambda h: f"{h} · {locations[h]}")
    monthly = monthly_weather_rates(data[data.hotel_name.eq(hotel)])
    if monthly.dropna(subset=["rate", "temperature"]).empty:
        st.info("Pilihan ini belum memiliki tarif dan suhu yang bisa dibandingkan.")
        return
    monthly = monthly.reindex(pd.date_range(monthly.index.min(), monthly.index.max(), freq="MS"))
    months = monthly.index.strftime("%Y-%m")
    details = list(zip(months, [hotel] * len(months), monthly.days))
    fig = go.Figure()
    fig.add_bar(x=monthly.index, y=monthly.rate, name="Tarif per malam", marker_color=HOTELS[hotel],
                customdata=details, hovertemplate="%{x|%m/%Y} · Tarif %{y:,.2f}<extra></extra>")
    fig.add_scatter(x=monthly.index, y=monthly.temperature, name="Suhu maksimum harian", yaxis="y2",
                    mode="lines+markers", line_color=LILAC, customdata=details,
                    hovertemplate="%{x|%m/%Y} · %{y:.1f} °C · %{customdata[2]} hari tercatat<extra></extra>")
    fig.update_layout(yaxis=dict(title="Tarif per malam", rangemode="tozero"),
                      yaxis2=dict(title="Suhu (°C)", overlaying="y", side="right", showgrid=False))
    selectable_plot(fig, "overview_weather_rate", ["month", "hotel_name"], state_key="chart_filters")
    st.caption("Batang menunjukkan tarif rata-rata per malam untuk pesanan yang selesai menginap. "
               "Garis menunjukkan rata-rata suhu maksimum dari Open-Meteo pada tanggal kedatangan yang dipilih.")


def complete_month_bookings(data, start, end):
    month = data.arrival_month
    return data.loc[month.ge(start) & (month + pd.offsets.MonthEnd(0)).le(end)]


def regional_stay_comparison(data, start, end, revision):
    try:
        benchmark = regional_stays(revision)
    except (psycopg.Error, RuntimeError):
        st.info("Pembanding lama menginap dari INE belum bisa dimuat.")
        return
    years = [int(year) for year in benchmark.source_year.unique()
             if start <= pd.Timestamp(year, 1, 1) and end >= pd.Timestamp(year, 12, 31)]
    if not years:
        st.info("Sertakan Januari–Desember 2016 untuk membandingkan dengan statistik tahunan INE.")
        return
    year = max(years)
    regions = {"City Hotel": "Lisboa", "Resort Hotel": "Algarve"}
    completed = data.loc[data.arrival_date.dt.year.eq(year) & data.reservation_status.eq("Check-Out")
                         & data.total_guests.gt(0) & data.total_nights.gt(0)]
    stays = completed.assign(guest_nights=completed.total_guests * completed.total_nights)
    stats = stays.groupby("hotel_name", observed=True).agg(guests=("total_guests", "sum"),
                                                           nights=("guest_nights", "sum")).reset_index()
    stats["region_name"] = stats.hotel_name.map(regions)
    stats = stats.merge(benchmark.loc[benchmark.source_year.eq(year)], on="region_name", validate="one_to_one")
    if stats.empty:
        st.info(f"Belum ada tamu yang selesai menginap pada {year} untuk pilihan ini.")
        return

    st.caption(f"{year} · Rata-rata malam per tamu. City Hotel dibanding area Lisboa, Resort Hotel dibanding Algarve.")
    labels = stats.hotel_name.tolist()
    hover = stats[["hotel_name", "region_name"]].values.tolist()
    fig = go.Figure()
    for name, values, color in (
        ("Tamu hotel", stats.nights / stats.guests, RESORT),
        ("Rata-rata wilayah (INE)", stats.nights_per_guest.astype(float), LILAC),
    ):
        fig.add_bar(
            x=values, y=labels, orientation="h", name=name, marker_color=color, customdata=hover,
            text=[f"{number(value, 2)} malam" for value in values], textposition="outside", cliponaxis=False,
            hovertemplate="%{y} · %{customdata[1]}<br>Rata-rata %{x:.2f} malam per tamu<extra>%{fullData.name}</extra>",
        )
    fig.update_layout(barmode="group")
    fig.update_xaxes(title="Malam per tamu", rangemode="tozero")
    fig.update_yaxes(autorange="reversed", showgrid=False, title=None)
    selectable_plot(fig, OVERVIEW_TOURISM, ["hotel_name"], state_key="chart_filters")


def paired_holiday_bookings(data):
    day_types = data.groupby(["hotel_name", "arrival_month"], observed=True).arrival_public_holiday.transform("nunique")
    return data.loc[day_types.eq(2)]


def overview_holiday_demand(data, active, arrival_range, revision):
    try:
        holidays = national_holiday_dates(revision)
    except (psycopg.Error, RuntimeError):
        st.info("Kalender libur Portugal belum bisa dimuat.")
        return

    calendar = pd.DataFrame({"arrival_date": pd.date_range(*arrival_range, freq="D")})
    calendar["arrival_month"] = calendar.arrival_date.dt.to_period("M").dt.to_timestamp()
    calendar["arrival_public_holiday"] = calendar.arrival_date.isin(holidays)
    date_filters = {
        key: {field: value for field, value in filters.items() if field in ("month", "calendar_month", "weekday")}
        for key, filters in active.items()
    }
    calendar = overview_subset(calendar, date_filters)
    day_types = calendar.groupby("arrival_month").arrival_public_holiday.transform("nunique")
    calendar = calendar.loc[day_types.eq(2)]
    if calendar.empty or data.empty:
        st.info("Pilih bulan yang memuat libur nasional dan hari biasa untuk dibandingkan.")
        return
    st.caption("Rata-rata pesanan per hari berdasarkan rencana kedatangan, pada bulan yang memuat kedua jenis hari.")
    comparable = data.loc[data.arrival_date.isin(calendar.arrival_date)]
    hotels = sorted(data.hotel_name.unique())
    fig = go.Figure()
    for (holiday, label), color in zip(ARRIVAL_DAY_TYPES.items(), [CITY, LILAC], strict=True):
        days = int(calendar.arrival_public_holiday.eq(holiday).sum())
        bookings = comparable.loc[comparable.arrival_public_holiday.eq(holiday)]
        totals = bookings.groupby("hotel_name", observed=True).size().reindex(hotels, fill_value=0)
        daily = totals / days
        details = [[holiday, hotel, number(total), number(days)] for hotel, total in totals.items()]
        fig.add_bar(
            x=hotels, y=daily, name=label, marker_color=color, customdata=details,
            text=[number(value, 1) for value in daily], textposition="outside", cliponaxis=False,
            hovertemplate=("<b>%{x}</b><br>%{customdata[2]} pesanan dalam %{customdata[3]} hari"
                           "<extra>%{fullData.name}</extra>"),
        )
    fig.update_layout(barmode="group")
    fig.update_yaxes(title="Pesanan per hari", rangemode="tozero")
    selectable_plot(fig, OVERVIEW_HOLIDAY, ["arrival_public_holiday", "hotel_name"], state_key="chart_filters")


def guest_markets(data):
    st.subheader("Kontribusi pasar")
    st.caption(SALES_NOTE)
    groups = {"Negara asal": ("guest_country_code", country_name), "Kelompok pemesan": ("market_segment_name", segment_name),
              "Cara memesan": ("distribution_channel_name", channel_name), "Jenis pelanggan": ("customer_type", lambda v: CUSTOMERS.get(v, v))}
    dimension = st.segmented_control("Bandingkan berdasarkan", list(groups), default="Negara asal", key="market_dimension") or "Negara asal"
    column, display_name = groups[dimension]
    filter_key = f"market_{column}"
    reference_rate = data.is_cancellation.mean()
    analysis_filters([filter_key])
    data = analysis_subset(data, [filter_key])
    if data.empty:
        st.info("Tidak ada pesanan untuk pilihan grafik dan filter ini.")
        return
    stats = financial(data, [column]).sort_values("Nilai", ascending=False)
    stats[dimension] = stats[column].map(display_name)
    top = stats.head(10)
    first = top.iloc[0]
    cards([
        ("Kelompok dengan penjualan terbesar", str(first[dimension]) if stats.Nilai.sum() > 0 else "-",
         f'{number(first.Nilai / stats.Nilai.sum() * 100, 1)}% dari penjualan' if stats.Nilai.sum() > 0 else "Belum ada penjualan"),
        ("Pesanan yang menginap", number(stats.Terealisasi.sum()), f'Dari {number(stats.Reservasi.sum())} pesanan'),
        ("Rata-rata lama menginap", number(stats.Malam.sum() / stats.Terealisasi.sum(), 1) if stats.Terealisasi.sum() else "-",
         "Malam per pesanan yang jadi menginap"),
    ])
    left, right = st.columns(2)
    with left.container(border=True, key="panel_market_sales"):
        st.subheader(f"Penjualan kamar menurut {dimension.lower()}")
        horizontal(top, dimension, "Nilai", CITY, "market_value", [column], filter_key)
    with right.container(border=True, key="panel_market_cancels"):
        st.subheader("Tingkat pembatalan")
        horizontal(top, dimension, "Tingkat batal", CANCEL_COLOR, "market_cancel", [column], filter_key)
    if len(stats) > len(top):
        st.caption("Grafik menampilkan 10 kelompok dengan perkiraan penjualan kamar terbesar.")
    with st.container(border=True, key="panel_market_opportunity"):
        st.subheader("Penjualan dan risiko pembatalan")
        st.caption(f'Titik di atas garis memiliki tingkat batal di atas rata-rata pilihan filter '
                   f'({number(reference_rate * 100, 1)}%). Semakin besar titik, semakin banyak pesanan.')
        fig = px.scatter(top, x="Nilai", y="Tingkat batal", size="Reservasi", size_max=45, hover_name=dimension,
                         custom_data=[column], hover_data={"Reservasi": True, "Batal": True, "Tingkat batal": ":.1%"},
                         labels=METRICS)
        fig.update_traces(marker_color=[LILAC if value > reference_rate else RESORT for value in top["Tingkat batal"]])
        fig.add_hline(y=reference_rate, line_color=INK, line_width=1, line_dash="dot")
        fig.update_yaxes(range=[0, 1.04], tickformat=".0%")
        analysis_plot(fig, "market_sales_risk", [column], filter_key)
    if stats.Nilai.sum() > 0:
        first = top.iloc[0]
        st.write(f'**{first[dimension]}** menyumbang **{number(first.Nilai / stats.Nilai.sum() * 100, 1)}%** '
                 f'dari perkiraan penjualan kamar pada pilihan ini. Dari {number(first.Reservasi)} reservasinya, '
                 f'{number(first.Batal)} batal.')
    with st.expander("Lihat semua kelompok tamu"):
        stats = stats.drop(columns=column)
        table(stats)
        export = stats.drop(columns="Malam_bertarif").rename(columns=METRICS)
        export[METRICS["Tingkat batal"]] *= 100
        download(export, "Unduh rincian", "nhg_pasar.csv", "market_csv")


def room_rate_distribution(data):
    rates = data.loc[data.adr.ge(0) & data.total_guests.gt(0) & data.total_nights.gt(0)].copy()
    if rates.empty:
        st.info("Belum ada tarif yang bisa dibandingkan untuk pilihan ini.")
        return
    rates["rate"] = rates.adr
    fields = ["reserved_room_type", "hotel_name"]
    groups = rates.groupby(fields, observed=True).rate
    stats = groups.quantile([.25, .5, .75]).unstack().rename(columns={.25: "q1", .5: "median", .75: "q3"})
    stats["bookings"] = groups.size()
    rates = rates.join(stats[["q1", "q3"]], on=fields)
    span = rates.q3 - rates.q1
    inliers = rates[rates.rate.between(rates.q1 - 1.5 * span, rates.q3 + 1.5 * span)]
    whiskers = inliers.groupby(fields, observed=True).rate.agg(low="min", high="max")
    stats = stats.join(whiskers).reset_index()
    stats["low"] = stats.low.fillna(stats["median"])
    stats["high"] = stats.high.fillna(stats["median"])
    room_types = sorted(stats.reserved_room_type.unique())
    positions = {room: index for index, room in enumerate(room_types)}
    offsets = {"City Hotel": -.19, "Resort Hotel": .19}
    compare_hotels = stats.hotel_name.nunique() > 1
    fig = go.Figure()
    for hotel, group in stats.groupby("hotel_name", sort=True):
        color = HOTELS[hotel]
        x = group.reserved_room_type.map(positions) + (offsets[hotel] if compare_hotels else 0)
        fig.add_box(x=x, q1=group.q1, median=group["median"], q3=group.q3,
                    lowerfence=group.low, upperfence=group.high, width=.32, boxpoints=False,
                    name=hotel, marker_color=color, legendgroup=hotel, hoverinfo="skip")
        fig.add_scatter(x=x, y=group["median"], mode="markers", name=hotel, legendgroup=hotel, showlegend=False,
                        marker=dict(size=8, color=color, line=dict(width=1, color="#171921")),
                        customdata=group[[*fields, "q1", "q3", "bookings"]].values,
                        hovertemplate=("Kamar %{customdata[0]}<br>Median %{y:,.2f} per kamar per malam"
                                       "<br>50% tengah: %{customdata[2]:,.2f} - %{customdata[3]:,.2f}"
                                       "<br>%{customdata[4]:,} pesanan<extra>%{fullData.name}</extra>"))
    fig.update_xaxes(tickmode="array", tickvals=list(positions.values()), ticktext=room_types, title="Tipe kamar dipesan")
    fig.update_yaxes(title="Tarif per kamar per malam", rangemode="tozero")
    selectable_plot(fig, OVERVIEW_ROOM, fields, state_key="chart_filters")


def stay_length_share(data):
    if data.empty or not data.total_guests.sum():
        st.info("Belum ada tamu yang menginap untuk pilihan ini.")
        return
    nights = data.total_nights.clip(upper=15).rename("stay_nights")
    stays = data.groupby([nights, "hotel_name"], observed=True).size().reset_index(name="Reservasi")
    stays["Malam"] = stays.stay_nights.astype(str).replace("15", "15+")
    fig = px.bar(stays, x="Malam", y="Reservasi", color="hotel_name", barmode="group",
                 color_discrete_map=HOTELS, custom_data=["stay_nights", "hotel_name", "Reservasi"],
                 category_orders={"Malam": [str(n) for n in range(15)] + ["15+"]}, labels=METRICS)
    fig.update_xaxes(title="Lama menginap (malam)", type="category")
    fig.update_traces(hovertemplate="%{x} malam<br>%{y:,} reservasi<extra>%{fullData.name}</extra>")
    selectable_plot(fig, OVERVIEW_STAY, ["stay_nights", "hotel_name"], state_key="chart_filters")


def booking_patterns(data):
    st.subheader("Kamar dan waktu pemesanan")
    st.caption("Gunakan pola ini untuk memilih tipe kamar dan waktu promosi. Grafik hanya menghitung tamu yang jadi menginap.")
    window = "Hari antara pemesanan dan kedatangan"
    keys = ["room_mix", "booking_window"]
    analysis_filters(keys)
    realized = data[data.reservation_status.eq("Check-Out")].assign(
        **{window: pd.cut(data.lead_time, [-1, 3, 7, 14, 30, 90, float("inf")],
                          labels=["0–3", "4–7", "8–14", "15–30", "31–90", "91+"])})
    realized = analysis_subset(realized, keys)
    if realized.empty:
        st.info("Belum ada tamu yang selesai menginap untuk pilihan ini.")
        return
    rooms = financial(realized, ["reserved_room_type", "hotel_name"])
    left, right = st.columns(2)
    with left.container(border=True, key="panel_room_types"):
        st.subheader("Tipe kamar yang paling banyak dipesan")
        st.caption("Jumlah pemesanan per tipe kamar. Arahkan kursor ke batang untuk melihat tarif rata-ratanya.")
        fields = ["reserved_room_type", "hotel_name"]
        fig = px.bar(rooms, x="reserved_room_type", y="Reservasi", color="hotel_name", barmode="group",
                     color_discrete_map=HOTELS, labels=METRICS, hover_data={"ADR tertimbang": ":,.2f"},
                     custom_data=fields)
        fig.update_xaxes(categoryorder="total descending")
        analysis_plot(fig, "room_mix", fields)
    with right.container(border=True, key="panel_booking_window"):
        st.subheader("Penjualan dari tamu yang memesan dekat atau jauh hari")
        st.caption(SALES_NOTE)
        stats = financial(realized, [window, "hotel_name"])
        fields = [window, "hotel_name"]
        fig = px.bar(stats, x=window, y="Nilai", color="hotel_name", color_discrete_map=HOTELS,
                     barmode="group", labels=METRICS, custom_data=fields)
        analysis_plot(fig, "booking_window", fields)
    with st.expander("Bandingkan tarif dan jumlah malam per tipe kamar"):
        table(rooms[["reserved_room_type", "hotel_name", "Reservasi", "Malam", "ADR tertimbang", "Nilai"]])


def cancellations(data):
    band = "Hari sebelum jadwal tiba"
    bands = ["Lewat jadwal tiba", "0–1", "2–3", "4–7", "8–14", "15–30", "31+"]
    days = (data.arrival_date - data.status_date).dt.days.where(data.is_cancellation)
    data = data.assign(**{band: pd.cut(days, [-float("inf"), -1, 1, 3, 7, 14, 30, float("inf")], labels=bands)})
    keys = ["late_segments", "cancel_window", "channel_nights"]
    analysis_filters(keys)
    # The resale comparison uses completed stays, which have no cancellation date.
    resale = analysis_subset(data, ["late_segments", "channel_nights"])
    data = analysis_subset(resale, ["cancel_window"])
    control = summary(data)
    cards([("Pesanan batal",number(control["cancellations"]),"Seluruh pembatalan"),
           ("Batal mendadak",number(control["late_cancellations"]),"0–7 hari sebelum tiba"),
           ("Malam dilepas mendadak",number(control["late_released_nights"]),"Total malam dari pembatalan 0–7 hari")])
    st.caption("Satu pesanan untuk tiga malam yang dibatalkan dihitung sebagai tiga malam batal.")
    left, right = st.columns(2)
    with left.container(border=True, key="panel_late_segments"):
        st.subheader("Malam yang batal dalam seminggu sebelum tamu tiba")
        stats = financial(data, ["market_segment_name"])
        stats["Kelompok pemesan"] = stats.market_segment_name.map(segment_name)
        horizontal(stats, "Kelompok pemesan", "Malam_dilepas", CANCEL_COLOR, "late_segments", ["market_segment_name"])
    with right.container(border=True, key="panel_cancel_time"):
        st.subheader("Kapan pembatalan tercatat?")
        canceled = data[data.is_cancellation].copy()
        if canceled.empty:
            st.info("Tidak ada pesanan yang dibatalkan pada pilihan ini.")
        else:
            dist = canceled.groupby(band, observed=True).total_nights.sum().reset_index()
            fig = px.bar(dist, x=band, y="total_nights", color_discrete_sequence=[CANCEL_COLOR],
                         labels={"total_nights": "Jumlah malam yang batal"}, custom_data=[band])
            analysis_plot(fig, "cancel_window", [band])
    with st.container(border=True, key="panel_last_minute"):
        st.subheader("Kanal untuk pesanan mendadak")
        days_left = st.slider("Berapa hari tersisa sebelum tamu dijadwalkan tiba?", 0, 30, 3, key="days_left")
        short = resale[resale.reservation_status.eq("Check-Out") & resale.lead_time.le(days_left)]
        if short.empty:
            st.info("Tidak ada tamu yang memesan dalam rentang hari ini lalu menginap.")
            return
        by_channel = financial(short, ["distribution_channel_name"])
        by_channel["Cara memesan"] = by_channel.distribution_channel_name.map(channel_name)
        st.caption(f'Menampilkan tamu yang memesan paling lama {days_left} hari sebelum tiba dan jadi menginap. '
                   'Saluran dengan malam terbanyak bisa dicoba saat ada kamar yang perlu ditawarkan lagi.')
        horizontal(by_channel, "Cara memesan", "Malam", RESORT, "channel_nights", ["distribution_channel_name"])
        with st.expander("Lihat jumlah pesanan dan malam per saluran"):
            table(by_channel[["Cara memesan", "Terealisasi", "Malam"]].sort_values("Malam", ascending=False))


def context(data, current, start, end):
    layer = st.radio("Pembanding", ["Pasar Portugal","Hari libur","Hujan"], horizontal=True,key="context_layer")

    market = market_data(current["revision"])
    first = pd.Timestamp(start).to_period("M").start_time
    last = pd.Timestamp(end).to_period("M").start_time
    if layer == "Pasar Portugal":
        key = "market_context"
        analysis_filters([key])
        data = analysis_subset(data.assign(month=data.arrival_month.dt.strftime("%Y-%m")), [key])
        with st.container(border=True, key="panel_market_context"):
            st.subheader("Kunjungan hotel dan pariwisata Portugal per bulan")
            signal = st.segmented_control("Angka pembanding dari Portugal", ["guests", "nights"], default="guests", key="ine_indicator",
                                          format_func=lambda v: {"guests": "Jumlah tamu", "nights": "Jumlah malam menginap"}[v]) or "guests"
            national = market[market.market_month.between(first, last) & market.indicator_code.eq(signal)].copy()
            national["month"] = national.market_month.dt.strftime("%Y-%m")
            picked = st.session_state["analysis_chart_filters"].get(key, {})
            if "month" in picked:
                national = national[national.month.eq(picked["month"])]
            hotels = financial(data, ["arrival_month", "hotel_name"])
            hotel_metric = "Terealisasi" if signal == "guests" else "Malam"
            hotel_axis = "Reservasi yang menginap" if signal == "guests" else "Malam dari reservasi hotel"
            market_axis = "Tamu di Portugal" if signal == "guests" else "Malam menginap tamu di Portugal"
            fig = go.Figure()
            for name, series in hotels.groupby("hotel_name"):
                fig.add_scatter(x=series.arrival_month, y=series[hotel_metric], name=name, mode="lines+markers",
                                line_color=HOTELS.get(name, CITY), marker_size=8,
                                hovertemplate=f"%{{x|%m/%Y}}<br>{hotel_axis} <b>%{{y:,.0f}}</b><extra>%{{fullData.name}}</extra>",
                                customdata=[[month] for month in series.arrival_month.dt.strftime("%Y-%m")])
            if not national.empty:
                fig.add_scatter(x=national.market_month, y=national.observation_value, name="Portugal (INE)",
                                mode="lines+markers", marker_size=8, line=dict(color=LILAC, dash="dot"), yaxis="y2",
                                hovertemplate=f"%{{x|%m/%Y}}<br>{market_axis} <b>%{{y:,.0f}}</b><extra>%{{fullData.name}}</extra>",
                                customdata=[[month] for month in national.month])
            else:
                st.info("Angka nasional belum tersedia untuk bulan yang dipilih.")
            fig.update_layout(yaxis=dict(title=hotel_axis), yaxis2=dict(title=market_axis, overlaying="y", side="right",
                                                                         showgrid=False, automargin=True))
            analysis_plot(fig, key, ["month"])
            st.caption("Baca garis hotel di sumbu kiri dan garis Portugal di sumbu kanan. "
                       "Bandingkan bulan saat garis naik atau turun. Angka nasional selalu mencakup satu bulan penuh.")
            st.caption("Hotel menghitung pesanan yang jadi menginap. Portugal menghitung orang yang menginap."
                       if signal == "guests" else
                       "Hotel menghitung malam per pesanan. Portugal menghitung malam per orang.")
        return
    if layer == "Hari libur":
        key = "holiday_context"
        analysis_filters([key])
        st.subheader("Pembatalan saat hari libur")
        calendar = paired_holiday_bookings(data).assign(
            Konteks=lambda rows: rows.arrival_public_holiday.map(ARRIVAL_DAY_TYPES),
        )
        calendar = analysis_subset(calendar, [key])
        if calendar.empty:
            st.info("Pilih periode yang memuat kedatangan saat libur nasional dan hari biasa di hotel yang sama.")
        else:
            stats = financial(calendar, ["Konteks", "hotel_name"])
            fields = ["Konteks", "hotel_name"]
            fig = px.bar(stats, x="Konteks", y="Tingkat batal", color="hotel_name", color_discrete_map=HOTELS,
                         barmode="group", hover_data=["Reservasi", "Malam"], labels={**METRICS, "Konteks": "Hari kedatangan"},
                         custom_data=fields)
            fig.update_yaxes(tickformat=".0%")
            with st.container(border=True, key="panel_holiday"):
                analysis_plot(fig, key, fields)
            detail = calendar.groupby(["hotel_name", "Konteks"]).agg(
                Reservasi=("source_row_number", "size"), **{"Rata-rata malam yang dipesan": ("total_nights", "mean")}).reset_index()
            st.caption("Perbandingan memakai hotel dan bulan yang punya kedatangan pada kedua jenis hari.")
            with st.expander("Jumlah pesanan dan lama menginap yang dipesan"):
                table(detail.rename(columns={"Konteks": "Hari kedatangan"}))
        return
    with st.container(border=True, key="panel_rain"):
        key = "weather_context"
        analysis_filters([key])
        st.subheader("Pembatalan setelah hari hujan")
        risk = data[data.lead_time.ge(8) & data.status_date.ge(data.arrival_date - pd.Timedelta(days=7))].copy()
        analyzed = risk.dropna(subset=["lead_weather_mm"]).copy()
        missing_weather = len(risk) - len(analyzed)
        rainfall = "Hujan 8 hari sebelum tiba"
        analyzed[rainfall] = pd.cut(analyzed.lead_weather_mm, [-0.01, 0, 5, float("inf")], labels=["0 mm", ">0–5 mm", ">5 mm"])
        analyzed = analysis_subset(analyzed, [key])
        if analyzed.empty:
            st.info("Belum ada pesanan dengan catatan hujan yang bisa dibandingkan pada pilihan ini.")
        else:
            fields = [rainfall, "hotel_name"]
            stats = analyzed.groupby(fields, observed=True).is_late_cancellation.agg(
                **{"Tingkat batal": "mean", "Observasi": "size"}).reset_index()
            fig = px.bar(stats, x=rainfall, y="Tingkat batal", color="hotel_name", color_discrete_map=HOTELS,
                         barmode="group", hover_data=["Observasi"], labels={**METRICS,
                         "Tingkat batal": "Persentase batal pada 0–7 hari sebelum tiba", "Observasi": "Jumlah pesanan"},
                         custom_data=fields)
            fig.update_yaxes(tickformat=".0%")
            analysis_plot(fig, key, fields)
            st.caption(f'{number(len(analyzed))} pesanan dalam pilihan ini masih aktif seminggu sebelum tiba dan punya catatan hujan sehari sebelumnya. '
                       f'{number(missing_weather)} pesanan tanpa catatan hujan dikeluarkan sebelum penyaringan grafik. Penyebab pembatalan tidak tercatat.')


def insight(panel, key, team, title, metric, explanation, action, evidence):
    with panel.container(border=True, key=f"panel_insight_{key}"):
        st.html(f'<div class="insight-heading"><small>{escape(team)}</small>'
                f'<h3>{escape(title)}</h3><strong>{escape(metric)}</strong></div>')
        st.write(explanation)
        st.markdown(f"**Langkah berikutnya** · {action}")
        with st.expander("Lihat angkanya"):
            st.write(evidence)


def catboost_insight(panel):
    try:
        evaluation = booking_model_evaluation()
    except psycopg.Error:
        panel.info("Hasil uji CatBoost sementara belum bisa dimuat.")
        return
    report = evaluation["report"] if evaluation else {}
    if report.get("selected_before_test") != "catboost_agency":
        panel.info("Hasil uji CatBoost per hotel belum tersedia.")
        return

    outcomes = []
    for hotel in HOTELS:
        metrics = report.get("selected_by_hotel", {}).get(hotel)
        if not metrics or not metrics["rows"]:
            panel.info("Hasil uji CatBoost per hotel belum lengkap.")
            return
        matrix = metrics["confusion_matrix"]
        outcomes.append((hotel, matrix[0][0] + matrix[1][1], metrics["rows"]))
    by_hotel = " ".join(
        f"{name} mencatat {round(100 * correct / total)} prediksi benar per 100 pesanan uji."
        for name, correct, total in outcomes
    )
    hotel, correct, total = max(outcomes, key=lambda row: row[1] / row[2])
    counts = " ".join(f"{name} mencatat {number(correct)} prediksi benar dari {number(total)} pesanan."
                      for name, correct, total in outcomes)
    insight(
        panel, "catboost", "Tim reservasi · Ketepatan prediksi CatBoost", "Ketepatan model berbeda antarhotel",
        f"{round(100 * correct / total)} dari 100 benar di {hotel}",
        by_hotel,
        "Uji kembali ketepatan model per hotel pada periode berikutnya. Saat menyusun daftar konfirmasi, "
        "ukur juga berapa pesanan yang ditandai model benar-benar batal.",
        f"{counts} Sumbernya adalah uji historis CatBoost + profil dan agen dari Overview.",
    )


def sales_insight(data, complete):
    monthly = financial(complete, ["arrival_month"]).set_index("arrival_month")
    current = monthly.loc[monthly.index.year == monthly.index.year.max()]
    prior_months = current.index - pd.DateOffset(years=1)
    matched = prior_months.isin(monthly.index)
    current = current.loc[matched]
    prior = monthly.loc[prior_months[matched]]
    sales_now, sales_before = current.Nilai.sum(), prior.Nilai.sum()
    if sales_now <= 0 or sales_before <= 0:
        sales = data.room_value_proxy.sum()
        nights = data.loc[data.room_value_proxy.notna(), "total_nights"].sum()
        if not nights or sales <= 0:
            st.info("Belum ada estimasi penjualan kamar untuk pilihan ini.")
            return
        insight(st, "sales", "Keuangan", "Penjualan kamar pada periode pilihan",
                number(sales), f"{number(nights)} malam terjual dengan tarif rata-rata {number(sales / nights, 2)}.",
                "Pantau tarif dan jumlah malam terjual untuk menilai perubahan penjualan.",
                f"{SALES_NOTE} Dasarnya adalah tren penjualan kamar di Overview.")
        return

    change = (sales_now / sales_before - 1) * 100
    nights_now, nights_before = current.Malam_bertarif.sum(), prior.Malam_bertarif.sum()
    rate_change = ((sales_now / nights_now) / (sales_before / nights_before) - 1) * 100
    nights_change = (nights_now / nights_before - 1) * 100
    prior_year, current_year = prior.index[0].year, current.index[0].year
    months = ", ".join(MONTH_LABELS[value] for value in current.index.month)
    driver = "tarif rata-rata" if abs(rate_change) >= abs(nights_change) else "jumlah malam terjual"
    insight(st, "sales", "Keuangan", "Perubahan penjualan kamar pada bulan yang sama",
            f"{'+' if change > 0 else ''}{number(change, 1)}% penjualan kamar",
            f"Pada {len(current)} bulan yang sebanding, estimasi penjualan berubah dari {number(sales_before)} "
            f"pada {prior_year} menjadi {number(sales_now)} pada {current_year}. "
            f"{driver.capitalize()} berubah paling besar secara persentase.",
            f"Tinjau {driver} per hotel saat menyusun target penjualan untuk periode berikutnya.",
            f"Bulan yang dibandingkan meliputi {months}. Tarif rata-rata berubah {number(rate_change, 1)}% "
            f"dan malam terjual berubah {number(nights_change, 1)}%. {SALES_NOTE} "
            "Sumbernya adalah penjualan kamar per bulan di Overview.")


def weather_insight(panel, complete):
    comparisons = []
    for hotel, reservations in complete.groupby("hotel_name", observed=True):
        monthly = monthly_weather_rates(reservations).dropna(subset=["rate", "temperature"]).sort_index()
        if len(monthly) < 6 or monthly.temperature.nunique() < 2:
            continue
        warmest = monthly.nlargest(3, "temperature")
        other = monthly.drop(warmest.index)
        warm_rate = warmest.Nilai.sum() / warmest.Malam_bertarif.sum()
        other_rate = other.Nilai.sum() / other.Malam_bertarif.sum()
        if other_rate > 0:
            comparisons.append((hotel, warm_rate, other_rate, warm_rate / other_rate - 1, warmest.index, len(other)))
    if not comparisons:
        panel.info("Pilih setidaknya enam bulan penuh dengan data tarif dan suhu di hotel yang sama.")
        return
    hotel, warm_rate, other_rate, change, warm_months, other_count = max(comparisons, key=lambda row: abs(row[3]))
    months = ", ".join(f"{MONTH_LABELS[month.month]} {month.year}" for month in warm_months.sort_values())
    insight(panel, "weather", "Keuangan · Tarif kamar dan suhu", f"Tarif {hotel} di tiga bulan terpanas",
            f"{'+' if change > 0 else ''}{number(100 * change, 1)}% tarif per malam",
            f"Tarif rata-rata mencapai {number(warm_rate, 2)} per malam pada tiga bulan terpanas. "
            f"Rata-rata pada {other_count} bulan lainnya sebesar {number(other_rate, 2)}.",
            "Gunakan selisih tarif ini untuk meninjau jadwal harga musiman. "
            "Cek juga jumlah malam terjual sebelum menetapkan tarif.",
            f"Bulan terpanas pada pilihan ini adalah {months}, berdasarkan rata-rata suhu maksimum harian "
            "Open-Meteo. Tarif dihitung dari perkiraan penjualan dibagi malam dengan tarif valid. "
            "Permintaan saat musim liburan juga dapat memengaruhi tarif.")


def insights(data, start, end):
    st.caption(f'Kedatangan {start:%d/%m/%Y} - {end:%d/%m/%Y} · {number(len(data))} pesanan sesuai filter')
    complete = complete_month_bookings(data, pd.Timestamp(start), pd.Timestamp(end))
    sales_insight(data, complete)

    late_col, channel_col = st.columns(2)
    late = data.loc[data.is_late_cancellation]
    late_nights = late.groupby("hotel_name", observed=True).total_nights.sum().sort_values(ascending=False)
    total_late_nights = late_nights.sum()
    if total_late_nights > 0:
        hotel = late_nights.index[0]
        nights = late_nights.iloc[0]
        insight(late_col, "late", "Operasional", "Malam yang batal menjelang kedatangan",
                f"{number(nights)} malam di {hotel}",
                f"{hotel} menyumbang {number(100 * nights / total_late_nights, 1)}% dari "
                f"{number(total_late_nights)} malam yang batal mendadak pada pilihan ini.",
                f"Dahulukan malam dengan tanggal kedatangan terdekat di {hotel} saat membuka kembali ketersediaan kamar.",
                f"Ada {number(len(late))} pesanan yang batal pada 0–7 hari sebelum tiba. "
                "Jumlah malam berasal dari durasi reservasi yang batal.")
    else:
        late_col.info("Pilihan ini belum memiliki malam yang batal mendadak.")

    stays = data.loc[data.reservation_status.eq("Check-Out")]
    nights_by_channel = stays.groupby("distribution_channel_name", observed=True).total_nights.sum()
    total_nights = nights_by_channel.sum()
    direct_nights = nights_by_channel.get("Direct", 0)
    if not direct_nights:
        channel_col.info("Pilihan ini belum memiliki malam menginap dari pesanan langsung.")
    else:
        insight(channel_col, "channel", "Pemasaran · Malam menginap per kanal", "Kontribusi pemesanan langsung",
                f"{number(direct_nights)} malam dari kanal langsung",
                f"Pemesanan langsung menyumbang {number(100 * direct_nights / total_nights, 1)}% dari "
                f"{number(total_nights)} malam yang benar-benar terisi pada pilihan ini.",
                "Gunakan porsi ini sebagai acuan saat menguji promosi pemesanan langsung. "
                "Catat tambahan malam terjual dan biaya promosinya.",
                "Grafik Malam menginap per kanal menjumlahkan durasi reservasi yang selesai menginap.")

    weather_col, model_col = st.columns(2)
    weather_insight(weather_col, complete)
    catboost_insight(model_col)


def risk_simulation():
    _, published = classification_state()
    if not published:
        st.info("Hasil CatBoost untuk data aktif belum tersedia.")
        return
    threshold = published["report"]["models"]["catboost"]["thresholds"]["validation_f1"]
    st.caption(f"Simulasi historis CatBoost · {len(published['report']['features'])} fitur Data Mart · ambang F1 validasi {threshold:.4f}. "
               "Target Canceled. Tanggal status hanya menentukan apakah pesanan masih aktif.")
    start,end = [pd.Timestamp(v).date() for v in published["report"]["test_booking_dates"]]
    left,right = st.columns(2)
    day = left.date_input("Tanggal simulasi",min(start+pd.Timedelta(days=7),end),min_value=start,max_value=end,
                          format="DD/MM/YYYY",key="risk_day")
    hotel = right.selectbox("Hotel",["Kedua hotel","City Hotel","Resort Hotel"],key="risk_hotel")
    reservations = daily_risk(published["run_id"], day, hotel)
    if reservations is None:
        st.info("Skor reservasi untuk versi model ini belum tersedia.")
        return
    key = "risk_by_segment"
    analysis_filters([key])
    reservations = analysis_subset(reservations, [key])
    at_risk = reservations.loc[reservations.at_risk.eq(True)]
    cards([("Pesanan aktif", number(len(reservations)), "Pada akhir hari yang dipilih"),
           ("Berisiko batal", number(len(at_risk)), "Menurut CatBoost"),
           ("Malam dalam pesanan berisiko", number(at_risk.total_nights.sum()), "Durasi yang dipesan")])
    if reservations.empty:
        st.info("Tidak ada pesanan aktif sebelum kedatangan pada pilihan ini.")
        return
    stats = reservations.assign(malam_berisiko=reservations.total_nights.where(reservations.at_risk, 0))
    stats = stats.groupby("segmen", observed=True, dropna=False).agg(
        aktif=("source_row_number", "size"), risiko=("at_risk", "sum"), malam=("malam_berisiko", "sum")
    ).reset_index()
    stats["Segmen"] = stats.segmen.map(segment_name)
    with st.container(border=True, key="panel_risk_segments"):
        st.subheader("Pesanan berisiko per segmen")
        fields = ["segmen"]
        fig = px.bar(stats.sort_values("risiko"), x="risiko", y="Segmen", orientation="h",
                     hover_data=["aktif", "malam"],
                     labels={"risiko": "Pesanan berisiko", "aktif": "Pesanan aktif", "malam": "Malam berisiko"},
                     color_discrete_sequence=[LILAC], custom_data=fields)
        analysis_plot(fig, key, fields)
    with st.container(border=True, key="panel_risk_queue"):
        st.subheader("Prioritas dihubungi")
        st.caption("Simulasi historis untuk pesanan yang masih aktif dan belum tiba. Urutan dimulai dari skor tertinggi, lalu tanggal kedatangan terdekat jika skornya sama.")
        if at_risk.empty:
            st.info("Tidak ada pesanan yang ditandai berisiko pada pilihan ini.")
            return
        limit = st.selectbox("Jumlah prioritas yang ditampilkan", [10, 25, 50, 100], index=1, key="risk_queue_limit")
        queue = at_risk.head(limit).copy()
        queue.insert(0, "priority", range(1, len(queue) + 1))
        queue["segmen"] = queue.segmen.map(segment_name)
        queue["days_until_arrival"] = (pd.to_datetime(queue.arrival_date) - pd.Timestamp(day)).dt.days
        st.dataframe(queue, hide_index=True, width="stretch", key="risk_queue", column_order=[
            "priority", "source_row_number", "probability", "hotel_name", "segmen",
            "arrival_date", "days_until_arrival", "total_nights",
        ], column_config={
            "priority": "Urutan",
            "source_row_number": st.column_config.NumberColumn(
                "ID historis", help="Nomor baris reservasi pada data historis", format="%d"
            ),
            "probability": st.column_config.ProgressColumn(
                "Skor risiko", min_value=0, max_value=1, format="percent"
            ),
            "hotel_name": "Hotel",
            "segmen": "Segmen pemesan",
            "arrival_date": st.column_config.DateColumn("Tanggal tiba", format="DD/MM/YYYY"),
            "days_until_arrival": "Hari menuju tiba",
            "total_nights": "Malam dipesan",
        })
        st.caption(f"Menampilkan {number(len(queue))} dari {number(len(at_risk))} pesanan berisiko.")


def data_status(current):
    with st.expander("Cadangan & Pemulihan"):
        backup, restore = recovery_status()
        if backup:
            st.markdown(f'**Backup terakhir** · {backup["created_at"]:%d/%m/%Y %H:%M} WITA')
            st.caption(f'Paket {backup.get("backup", "-")}')
        else:
            st.caption("Belum ada catatan backup yang bisa ditampilkan.")
        if (restore and restore.get("status") == "verified"
                and type(restore.get("booking_rows")) is int and type(restore.get("raw_objects")) is int):
            st.success(f'Uji restore berhasil. {number(restore["booking_rows"])} reservasi dan '
                       f'{number(restore["raw_objects"])} objek MinIO dipulihkan.')
            st.caption(f'{restore["verified_at"]:%d/%m/%Y %H:%M} WITA · Paket {restore.get("backup", "-")}')
        else:
            st.caption("Belum ada bukti uji restore yang berhasil.")

    quality, runs = quality_data(current["revision"])
    sources = pd.DataFrame(current["sources"])
    st.caption("Snapshot aktif dan proses terakhir dapat memiliki status berbeda.")
    st.dataframe(sources[["source_description", "published_at", "external_mode", "snapshot_id"]],
                 hide_index=True, width="stretch")
    if not quality.empty:
        st.dataframe(quality.drop(columns="run_id"), hide_index=True, width="stretch")
    st.dataframe(runs, hide_index=True, width="stretch")
    st.link_button("Buka Airflow", "http://localhost:8080")
