"""Proyeksi penjualan kamar untuk perencanaan keuangan."""

import pandas as pd
import plotly.express as px
import streamlit as st

from dashboard.data import monthly_room_forecast
from dashboard.views import cards, download, number, plot


BASELINE = "seasonal_naive"
NAMES = {
    BASELINE: "Bulan yang sama tahun lalu",
    "ridge_seasonal": "Ridge · musim dan tren",
    "ridge_holidays": "Ridge + libur",
    "ridge_ine": "Ridge + libur + INE",
}
MONTHS = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]


def month_label(day):
    return f"{MONTHS[day.month - 1]} {day.year}"


def monthly_rows(rows, hotel):
    data = pd.DataFrame(rows)
    data["month"] = pd.to_datetime(data.month)
    return data if hotel == "Kedua hotel" else data[data.hotel.eq(hotel)]


def plot_series(data, key):
    labels = {"month": "Bulan kedatangan", "value": "Nilai kamar", "series": "Seri"}
    series = data.rename(columns={"actual": "Aktual", **NAMES})
    series = series.melt(id_vars="month", var_name="series", value_name="value").dropna()
    fig = px.line(series, x="month", y="value", color="series", markers=True, labels=labels,
                  color_discrete_map={"Aktual": "#425d7b", NAMES[BASELINE]: "#51998B",
                                      NAMES["ridge_seasonal"]: "#327d70", NAMES["ridge_ine"]: "#8b77ad"})
    fig.update_traces(hovertemplate="%{x|%m/%Y}<br>%{y:,.0f}<extra>%{fullData.name}</extra>")
    tick = "M1" if len(data) <= 12 else "M6"
    fig.update_xaxes(dtick=tick, tickformat="%m/%Y")
    fig.update_yaxes(tickformat=".2s", rangemode="tozero")
    plot(fig, key, 320)


def show_projection(report, hotel):
    future = monthly_rows(report["forecast"], hotel)
    primary = report["projection_primary"]
    alternative = report["projection_scenario"]
    columns = [primary, alternative]
    forecast = future.groupby("month")[columns].sum()
    actual = monthly_rows(report["actual"], hotel).groupby("month").actual.sum()
    timeline = actual.to_frame().join(forecast, how="outer").sort_index().asfreq("MS")
    first = timeline.index.min()
    first_semester = pd.Timestamp(first.year, 1 if first.month <= 6 else 7, 1)
    semester_starts = list(pd.date_range(first_semester, timeline.index.max(), freq="6MS"))
    options = ["Seluruh periode", *semester_starts]
    first_full_projection = next((month for month in semester_starts if month >= forecast.index.min()), options[-1])
    period = st.selectbox("Periode", options, index=options.index(first_full_projection),
                          format_func=lambda month: month if isinstance(month, str) else
                          f'Semester {"I" if month.month == 1 else "II"} {month.year}', key="forecast_period")
    view = timeline if isinstance(period, str) else timeline.loc[period:period + pd.DateOffset(months=5)]
    observed = view.actual.dropna()
    projected = view[primary].dropna()
    combined = view.actual.combine_first(view[primary])
    issued = pd.Timestamp(future.issue.iloc[0])
    st.caption(f'Simulasi proyeksi per {issued:%d/%m/%Y}. Targetnya estimasi penjualan kamar berdasarkan tarif harian '
               '× malam untuk reservasi yang selesai menginap.')
    if len(observed) and len(projected):
        cards([("Nilai aktual", number(observed.sum()), f"{len(observed)} bulan"),
               ("Nilai proyeksi", number(projected.sum()), f"{len(projected)} bulan · {NAMES[primary]}"),
               ("Total periode tercakup", number(combined.sum()), f"{combined.count()} dari {len(view)} bulan")])
    elif len(projected):
        peak = projected.idxmax()
        cards([("Total proyeksi utama", number(projected.sum()), NAMES[primary]),
               ("Total skenario eksternal", number(view[alternative].sum()), NAMES[alternative]),
               ("Bulan proyeksi tertinggi", month_label(peak), number(projected.loc[peak]))])
    else:
        cards([("Total aktual", number(observed.sum()), f"{len(observed)} bulan")])
    with st.container(border=True):
        st.subheader("Nilai kamar aktual dan proyeksi")
        plot_series(view.reset_index(), "monthly_room_projection")
        missing = [month_label(day) for day in combined.index[combined.isna()]]
        if missing:
            st.caption(f'Bulan tanpa nilai dalam periode ini · {", ".join(missing)}.')
    detail = view.rename(columns={"actual": "Aktual", **NAMES}).reset_index()
    detail["month"] = detail.month.map(month_label)
    detail = detail.rename(columns={"month": "Bulan kedatangan"})
    if len(detail) <= 6:
        st.table(detail.set_index("Bulan kedatangan").apply(lambda column: column.map(number)))
    else:
        st.dataframe(detail, hide_index=True, width="stretch",
                     column_config={label: st.column_config.NumberColumn(format="localized")
                                    for label in detail.columns[1:]})
    download(detail, "Unduh nilai bulanan", "nhg_proyeksi_bulanan.csv", "room_forecast_export")
    with st.expander("Asumsi proyeksi"):
        retention = number(report["trend_annual_retention"] * 100)
        st.write(f'Setelah enam bulan pertama, tambahan tren diturunkan bertahap hingga bobotnya tinggal {retention}% '
                 'setiap 12 bulan. Proyeksi jangka panjang digunakan sebagai skenario perencanaan.')
        st.write("Skenario eksternal memakai jumlah libur dari bulan sepadan terakhir yang telah tercakup dan perubahan "
                 "statistik INE terakhir yang tersedia pada tanggal simulasi.")


def show_backtest(report, hotel):
    test = monthly_rows(report["test"], hotel)
    winner = report["selected"]
    dates = sorted(test.issue.unique())
    a, b = st.columns(2)
    issue = a.selectbox("Tanggal simulasi", dates, format_func=lambda day: pd.Timestamp(day).strftime("%d/%m/%Y"))
    candidate = b.selectbox("Model pembanding", list(NAMES), index=list(NAMES).index(winner), format_func=NAMES.get)
    columns = list(dict.fromkeys(["actual", BASELINE, candidate]))
    actual_vs_prediction = test.loc[test.issue.eq(issue)].groupby("month")[columns].sum().reset_index()
    with st.container(border=True):
        st.subheader("Aktual dan prediksi pada tanggal simulasi")
        plot_series(actual_vs_prediction, "monthly_room_backtest")
    st.subheader("Perbandingan model pada kedua hotel")
    results = []
    for name, metrics in report["test_comparison"].items():
        results.append({
            "Model": NAMES[name],
            "MAE validasi": number(report["validation_comparison"][name]["mae"]),
            "MAE uji bulanan": number(metrics["mae"]),
            "RMSE uji bulanan": number(metrics.get("rmse")),
            "WAPE uji bulanan": number(metrics["wape"] * 100, 1) + "%",
            "WAPE simulasi semester": number(report["semester_comparison"][name]["wape"] * 100, 1) + "%",
        })
    st.table(pd.DataFrame(results).set_index("Model"))
    metrics = report["test_comparison"][candidate]
    semester = report["semester_comparison"][candidate]
    st.markdown(f'**Arti hasil uji {NAMES[candidate]}**')
    st.write(f'Dalam uji bulanan kedua hotel, prediksi meleset rata-rata **{number(metrics["mae"])} satuan nilai kamar** '
             f'per hotel dan bulan (MAE). Jika nilai aktual totalnya 100 satuan, total besar selisihnya setara '
             f'**{number(metrics["wape"] * 100, 1)} satuan** (WAPE).')
    if "rmse" in metrics:
        st.write(f'**RMSE {number(metrics["rmse"])}** memberi bobot lebih besar pada selisih yang besar. '
                 'Ini membantu menilai risiko meleset jauh dari anggaran pada bulan tertentu.')
    st.caption(f'WAPE semester {number(semester["wape"] * 100, 1)}% dihitung setelah enam prediksi bulanan '
               f'dijumlahkan per hotel. Simulasinya mencakup {report["semester_cases"]} pasangan hotel dan semester '
               'pada Semester II 2016 dan Semester I 2017.')
    with st.expander("Cara pengujian"):
        st.write(f'Model dipilih dari galat MAE validasi terendah. Model terpilih pada validasi adalah {NAMES[winner]}. '
                 'Uji mulai Maret 2017 memakai model yang dilatih ulang pada data yang sudah selesai saat masing-masing '
                 'prediksi dibuat. Semakin jauh bulan yang diproyeksi, semakin sedikit contoh untuk menguji galatnya.')
        st.write(f'Ridge memakai musim, tren, dan jenis hotel. Variannya menambahkan jumlah hari libur pada bulan '
                 f'sepadanan yang sudah tercakup serta perubahan tamu dan malam menginap INE dengan jeda publikasi perkiraan '
                 f'{report["ine_delay_days"]} hari. Nilai kosong diisi dari data latih, fitur dinormalisasi, '
                 f'dan parameter Ridge alpha adalah {number(report["ridge_alpha"], 1)}.')


def show_room_forecast(revision):
    report = monthly_room_forecast(revision)
    if not report:
        st.info("Proyeksi penjualan belum tersedia untuk snapshot data ini.")
        return
    hotel = st.selectbox("Hotel", ["Kedua hotel", "City Hotel", "Resort Hotel"], key="forecast_hotel")
    projection, backtest = st.tabs(["Proyeksi bulanan", "Uji historis"])
    with projection:
        show_projection(report, hotel)
    with backtest:
        show_backtest(report, hotel)
