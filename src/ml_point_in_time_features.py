"""Fitur reservasi dan proksi eksternal yang dibatasi oleh tanggal pemesanan."""

import numpy as np
import pandas as pd

from src.ml_external_features import INE, INE_LAG, WEATHER_LAG
from src.ml_forest_expanding import GUEST_FIELDS, NEW_CATEGORIES, NEW_NUMERIC


BASE_ADDITIONS = NEW_NUMERIC
BOOKING_ADDITIONS = ["cancel_ratio_history", "is_long_weekend"]
STAY_WEATHER = ["analog_stay_temperature", "analog_stay_rain_mm_per_day"]
EXTERNAL_ADDITIONS = INE + STAY_WEATHER
EXTRA_CATEGORIES = NEW_CATEGORIES


def add_booking_features(data):
    frame = data.copy()
    frame["total_guests"] = frame[GUEST_FIELDS].sum(axis=1, min_count=3)
    frame["lead_time_group"] = pd.cut(
        frame.lead_time, [-np.inf, 7, 30, 90, 180, np.inf], labels=["0–7", "8–30", "31–90", "91–180", "181+"],
    ).astype(object)
    return frame


def add_prior_history(data, history, holidays):
    frame = data.merge(history, on="source_row_number", how="left", validate="one_to_one", sort=False)
    previous_canceled = pd.to_numeric(frame.previous_cancellations, errors="coerce")
    previous_completed = pd.to_numeric(frame.previous_bookings_not_canceled, errors="coerce")
    frame["cancel_ratio_history"] = previous_canceled / (previous_canceled + previous_completed + 1)
    calendar = pd.date_range(frame.arrival_date.min() - pd.Timedelta(days=3),
                             frame.arrival_date.max() + pd.Timedelta(days=3))
    closed = pd.Series((calendar.weekday >= 5) | calendar.isin(pd.to_datetime(holidays)), index=calendar)
    streak = closed.groupby(closed.ne(closed.shift()).cumsum()).transform("sum")
    frame["is_long_weekend"] = frame.arrival_date.map((closed & (streak >= 3)).astype(int))
    return frame.drop(columns=["previous_cancellations", "previous_bookings_not_canceled"])


def add_ine_context(data, tourism):
    months = (tourism.assign(market_month=pd.to_datetime(tourism.market_month))
              .pivot(index="market_month", columns="indicator_code", values="observation_value")
              .astype(float).sort_index().asfreq("MS"))
    prior = pd.DataFrame({
        "market_month": months.index,
        "ine_available_on": months.index + pd.offsets.MonthEnd() + pd.Timedelta(days=INE_LAG),
        INE[0]: months.guests.to_numpy(),
        INE[1]: months.nights.to_numpy(),
        INE[2]: months.nights.pct_change(fill_method=None).to_numpy(),
    })
    frame = pd.merge_asof(data.sort_values("booking_date_estimated"), prior,
                          left_on="booking_date_estimated", right_on="ine_available_on", allow_exact_matches=False)
    present = frame.ine_available_on.notna()
    previous_booking_month = frame.booking_date_estimated.dt.to_period("M") - 1
    if (frame.loc[present, "ine_available_on"] >= frame.loc[present, "booking_date_estimated"]).any():
        raise ValueError("Publikasi INE melewati tanggal pemesanan.")
    summary = {"available": int(present.sum()),
               "booking_month_t_minus_1_available": int(frame.market_month.dt.to_period("M").eq(previous_booking_month).sum())}
    return frame.drop(columns=["market_month", "ine_available_on"]).sort_values("source_row_number").reset_index(drop=True), summary


def add_stay_weather(data, weather):
    """Use past analogs of scheduled stays. Every contributing day predates booking."""
    frame = data.copy()
    for column in STAY_WEATHER:
        frame[column] = np.nan
    weather = weather.copy()
    weather["weather_date"] = pd.to_datetime(weather.weather_date)
    weather["temperature"] = (weather.temp_max_c.astype(float) + weather.temp_min_c.astype(float)) / 2
    weather["rain"] = weather.precipitation_mm.astype(float)
    audit = {}
    for hotel, location in {"City Hotel": "Lisboa", "Resort Hotel": "Algarve"}.items():
        bookings = frame.loc[frame.hotel_name.eq(hotel)]
        daily = (weather.loc[weather.location_name.eq(location)].set_index("weather_date")
                 .sort_index()[["temperature", "rain"]].asfreq("D"))
        sums = np.vstack([np.zeros(2), daily.fillna(0).to_numpy().cumsum(axis=0)])
        counts = np.r_[0, daily.notna().all(axis=1).to_numpy().cumsum()]
        days = bookings.total_nights.to_numpy(dtype=int)
        covered = np.zeros(len(bookings), dtype=bool)
        for years in (1, 2):
            start = bookings.arrival_date - pd.DateOffset(years=years)
            end = start + pd.to_timedelta(days - 1, unit="D")
            offsets = (start - daily.index[0]).dt.days.to_numpy()
            stop = offsets + days
            earlier = end.le(bookings.booking_date_estimated - pd.Timedelta(days=WEATHER_LAG)).to_numpy()
            possible = np.flatnonzero(~covered & (days > 0) & (offsets >= 0) & (stop <= len(daily)) & earlier)
            complete = counts[stop[possible]] - counts[offsets[possible]] == days[possible]
            positions = possible[complete]
            averages = (sums[stop[positions]] - sums[offsets[positions]]) / days[positions, None]
            frame.loc[bookings.index[positions], STAY_WEATHER] = averages
            covered[positions] = True
        audit[hotel] = int(covered.sum())
    return frame, audit
