"""Fitur eksternal berdasarkan tanggal pesan dan acuan prediksi historis."""

from pathlib import Path

import joblib
import pandas as pd

from src.ml_experiments import connect, fetch_data, file_hash


RAIN = ["precipitation_7d", "precipitation_30d", "wet_days_30d"]
INE = ["ine_guests_lagged", "ine_nights_lagged", "ine_nights_change_monthly"]
WEATHER_LAG = 7
INE_LAG = 60


def with_external(data, weather, tourism):
    weather["weather_date"] = pd.to_datetime(weather.weather_date)
    weather["precipitation_mm"] = weather.precipitation_mm.astype(float)
    weather = weather.sort_values("weather_date")
    rain = []
    for location, observed in weather.groupby("location_name"):
        daily = observed.set_index("weather_date").precipitation_mm.asfreq("D")
        rain.append(pd.DataFrame({
            "location_name": location, "weather_through": daily.index,
            RAIN[0]: daily.rolling(7).sum().to_numpy(),
            RAIN[1]: daily.rolling(30).sum().to_numpy(),
            RAIN[2]: daily.ge(1).where(daily.notna()).rolling(30).sum().to_numpy(),
        }))
    data = data.assign(
        location_name=data.hotel_name.map({"City Hotel": "Lisboa", "Resort Hotel": "Algarve"}),
        weather_through=data.booking_date_estimated - pd.Timedelta(days=WEATHER_LAG),
    ).merge(pd.concat(rain), on=["location_name", "weather_through"], how="left", validate="many_to_one")
    tourism["market_month"] = pd.to_datetime(tourism.market_month)
    months = tourism.pivot(index="market_month", columns="indicator_code", values="observation_value").astype(float)
    months = months.sort_index().asfreq("MS")
    market = pd.DataFrame({
        "market_month": months.index,
        "ine_available_on": months.index + pd.offsets.MonthEnd() + pd.Timedelta(days=INE_LAG),
        INE[0]: months.guests.to_numpy(), INE[1]: months.nights.to_numpy(),
        INE[2]: months.nights.pct_change(fill_method=None).to_numpy(),
    })
    merged = pd.merge_asof(data.sort_values("booking_date_estimated"), market,
                           left_on="booking_date_estimated", right_on="ine_available_on",
                           allow_exact_matches=False)
    known = merged.ine_available_on.notna()
    if not (merged.loc[known, "ine_available_on"] < merged.loc[known, "booking_date_estimated"]).all():
        raise ValueError("Statistik INE belum tersedia pada waktu pemesanan.")
    return merged.sort_values("source_row_number").reset_index(drop=True)


def load_experiment_data():
    with connect() as conn, conn.transaction():
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        data = fetch_data(conn)
        active = conn.execute("SELECT report FROM mart.ml_run WHERE matches_current_sources").fetchone()
        if active is None:
            raise ValueError("Model pembanding untuk snapshot ini belum tersedia.")
        reference = active["report"]
        snapshot = (reference["external_snapshot_id"],)
        weather = pd.DataFrame(conn.execute("""
            SELECT location_name, weather_date, precipitation_mm FROM mart.external_weather_daily
            WHERE external_snapshot_id=%s
        """, snapshot).fetchall())
        tourism = pd.DataFrame(conn.execute("""
            SELECT market_month, indicator_code, observation_value FROM mart.tourism_monthly
            WHERE external_snapshot_id=%s AND region_code='PT' AND accommodation_category='Total da hotelaria'
        """, snapshot).fetchall())

    data = with_external(data, weather, tourism)
    if len(data) != data.source_row_number.nunique() or not data[RAIN + INE].notna().any().all():
        raise ValueError("Cakupan data eksternal tidak valid.")
    return data, reference


def reference_scores(entry, frame):
    path = Path(entry["artifact_path"])
    if file_hash(path) != entry["artifact_sha256"]:
        raise ValueError(f"Checksum model tidak cocok: {path}")
    stored = joblib.load(path)
    return stored["pipeline"].predict_proba(frame[stored["features"]])[:, 1], stored["threshold"]
