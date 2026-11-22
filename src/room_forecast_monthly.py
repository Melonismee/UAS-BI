"""Proyeksi bulanan nilai kamar dengan uji historis menurut tanggal terbit."""

import json
import uuid
from pathlib import Path

import numpy as np
import pandas as pd
from psycopg.types.json import Jsonb
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from src.booking_pipeline import connect
from src.ml_external_features import INE_LAG


PROTOCOL = "room-value-monthly-v2"
HORIZONS = range(1, 7)
VALIDATION_START = pd.Timestamp("2016-10-01")
TEST_START = pd.Timestamp("2017-03-01")
PROJECTION_END = pd.Timestamp("2020-12-01")
ANNUAL_TREND_RETENTION = 0.5
ALPHA = 4.0
SEASON = ["city", "trend", "season_sin", "season_cos", "city_sin", "city_cos"]
MODELS = {
    "seasonal_naive": [],
    "ridge_seasonal": SEASON,
    "ridge_holidays": SEASON + ["historical_holidays"],
    "ridge_ine": SEASON + ["historical_holidays", "market_nights_change", "market_guests_change"],
}


def external_context(holidays, tourism, coverage):
    calendar = pd.Series(pd.to_datetime(holidays)).dt.to_period("M").value_counts()
    market = (tourism.assign(month=pd.to_datetime(tourism.month))
             .pivot(index="month", columns="indicator_code", values="observation_value")
             .astype(float).asfreq("MS"))
    market = market.pct_change(fill_method=None).rename(columns={
        "nights": "market_nights_change", "guests": "market_guests_change",
    })
    market["available"] = market.index + pd.offsets.MonthEnd() + pd.Timedelta(days=INE_LAG)
    calendar_start = pd.Period(coverage["calendar_start"], "M")
    calendar_end = pd.Period(coverage["calendar_end"], "M")
    return calendar, market, calendar_start, calendar_end


def features(hotel, month, issue, context):
    calendar, market, calendar_start, calendar_end = context
    same_month = month.to_period("M") - 12
    latest_calendar = min(calendar_end, issue.to_period("M") - 1)
    if same_month > latest_calendar:
        months_ahead = same_month.ordinal - latest_calendar.ordinal
        same_month -= 12 * ((months_ahead + 11) // 12)
    known_market = market.loc[market.available.lt(issue)]
    latest = known_market.iloc[-1] if len(known_market) else {}
    city = int(hotel == "City Hotel")
    season = 2 * np.pi * (month.month - 1) / 12
    return {
        "city": city, "trend": (month.year - 2015) * 12 + month.month,
        "season_sin": np.sin(season), "season_cos": np.cos(season),
        "city_sin": city * np.sin(season), "city_cos": city * np.cos(season),
        "historical_holidays": float(calendar.get(same_month, 0)) if same_month >= calendar_start else np.nan,
        "market_nights_change": latest.get("market_nights_change", np.nan),
        "market_guests_change": latest.get("market_guests_change", np.nan),
    }


def trend_reduction(horizon):
    """Reduce future time steps while preserving separate monthly predictions."""
    extension = max(0, horizon - max(HORIZONS))
    monthly_retention = ANNUAL_TREND_RETENTION ** (1 / 12)
    effective_extension = monthly_retention * (1 - monthly_retention ** extension) / (1 - monthly_retention)
    return extension - effective_extension


def forecast_at(actual, context, issue, targets, *, projection=False):
    # Only arrived months with every status date known may serve as target labels.
    known = actual.loc[actual.ready.lt(issue) & actual.month.lt(issue)]
    if len(known) < 12:
        raise ValueError(f"Data latih bulanan terlalu sedikit pada {issue.date()}.")
    historical = known.set_index(["hotel", "month"]).actual
    hotels = actual.hotel.unique()
    fitted = {}
    rows = []
    for horizon, target in targets:
        trained_horizon = min(horizon, max(HORIZONS))
        if trained_horizon not in fitted:
            offset = pd.DateOffset(months=trained_horizon - 1)
            train = pd.DataFrame([
                features(row.hotel, row.month, row.month - offset, context) for row in known.itertuples()
            ])
            estimators = {}
            for name, columns in MODELS.items():
                if columns:
                    estimator = make_pipeline(SimpleImputer(strategy="median", keep_empty_features=True),
                                              StandardScaler(), Ridge(alpha=ALPHA))
                    estimator.fit(train[columns], np.log1p(known.actual))
                    estimators[name] = estimator
            fitted[trained_horizon] = estimators
        scoring = pd.DataFrame([features(hotel, target, issue, context) for hotel in hotels])
        if projection:
            scoring["trend"] = scoring.trend - trend_reduction(horizon)
        predictions = {}
        if not projection:
            predictions["seasonal_naive"] = [historical.loc[(hotel, target - pd.DateOffset(years=1))] for hotel in hotels]
        for name, model in fitted[trained_horizon].items():
            predictions[name] = np.maximum(0, np.expm1(model.predict(scoring[MODELS[name]])))
        for i, hotel in enumerate(hotels):
            rows.append({"hotel": hotel, "month": target, "issue": issue, "horizon": horizon,
                         **{name: float(values[i]) for name, values in predictions.items()}})
    return rows


def compare(data):
    result = {}
    for name in MODELS:
        absolute = (data.actual - data[name]).abs()
        result[name] = {
            "mae": float(absolute.mean()),
            "rmse": float(np.sqrt(absolute.pow(2).mean())),
            "wape": float(absolute.sum() / data.actual.sum()),
        }
    return result


def make_report(actual, holidays, tourism, coverage):
    actual["month"] = pd.to_datetime(actual.month)
    actual["ready"] = pd.to_datetime(actual.ready)
    actual["actual"] = actual.actual.astype(float)
    months = pd.date_range(actual.month.min(), actual.month.max(), freq="MS")
    if any(not group.month.sort_values().reset_index(drop=True).equals(pd.Series(months))
           for _, group in actual.groupby("hotel")) or not actual.actual.ge(0).all():
        raise ValueError("Seri bulanan hotel tidak lengkap atau nilainya tidak valid.")
    context = external_context(holidays, tourism, coverage)
    end = actual.month.max()
    historical = []
    for issue in pd.date_range(VALIDATION_START, end, freq="MS"):
        targets = [(h, issue + pd.DateOffset(months=h-1)) for h in HORIZONS]
        historical.extend(forecast_at(actual, context, issue, [(h, target) for h, target in targets if target <= end]))
    backtest = pd.DataFrame(historical).merge(actual, on=["hotel", "month"], validate="many_to_one")
    validation = backtest.loc[backtest.issue.lt(TEST_START) & backtest.ready.lt(TEST_START)]
    test = backtest.loc[backtest.issue.ge(TEST_START)]
    if validation.empty or test.empty or not test.horizon.isin(HORIZONS).all():
        raise ValueError("Pembagian uji bulanan tidak lengkap.")
    validation_scores = compare(validation)
    winner = min(validation_scores, key=lambda model: validation_scores[model]["mae"])
    # After the final recorded checkout, start at the next first-of-month issue.
    issue = max(end + pd.offsets.MonthBegin(), actual.ready.max() + pd.offsets.MonthBegin())
    projection_months = pd.date_range(issue, PROJECTION_END, freq="MS")
    if projection_months.empty:
        raise ValueError("Bulan awal proyeksi berada setelah Desember 2020.")
    projected = pd.DataFrame(forecast_at(actual, context, issue, list(enumerate(projection_months, 1)), projection=True))
    if not np.isfinite(projected[list(MODELS)[1:]]).all().all():
        raise ValueError("Model menghasilkan proyeksi bulanan yang tidak valid.")
    semester_forecasts = []
    for semester_start in pd.to_datetime(["2016-07-01", "2017-01-01"]):
        targets = list(enumerate(pd.date_range(semester_start, periods=6, freq="MS"), 1))
        semester_forecasts.extend(forecast_at(actual, context, semester_start, targets))
    semesters = pd.DataFrame(semester_forecasts).merge(actual, on=["hotel", "month"], validate="many_to_one")
    semester_totals = semesters.groupby(["hotel", "issue"])[["actual", *MODELS]].sum().reset_index()
    columns = ["hotel", "month", "issue", "horizon", "actual", *MODELS]
    records = lambda frame: json.loads(frame.to_json(orient="records", date_format="iso", date_unit="s"))
    return {
        "protocol": PROTOCOL, "target": "Sum of valid ADR times booked nights for checkouts, by arrival month.",
        "selected": winner, "features": MODELS, "ridge_alpha": ALPHA, "ine_delay_days": INE_LAG,
        "projection_primary": "ridge_seasonal", "projection_scenario": "ridge_ine",
        "forecast_end": str(PROJECTION_END.date()), "forecast_months": len(projection_months),
        "trend_annual_retention": ANNUAL_TREND_RETENTION,
        "semester_comparison": compare(semester_totals), "semester_cases": len(semester_totals),
        "semester_test": records(semester_totals),
        "validation_comparison": validation_scores, "test_comparison": compare(test),
        "test_by_horizon": {str(h): {"rows": len(group), "metrics": compare(group)} for h, group in test.groupby("horizon")},
        "validation_rows": len(validation), "test_rows": len(test),
        "actual": records(actual[["hotel", "month", "actual"]]),
        "test": records(test[columns]), "forecast": records(projected),
    }


def main():
    with connect() as conn:
        if not conn.execute("SELECT pg_try_advisory_lock(7492016) AS locked").fetchone()["locked"]:
            raise RuntimeError("Tunggu pipeline NHG selesai sebelum menjalankan peramalan.")
        with conn.transaction():
            conn.execute(Path("sql/005_room_forecast.sql").read_text(encoding="utf-8"))
            snapshots = {row["source_name"]: row["snapshot_id"] for row in
                         conn.execute("SELECT source_name,snapshot_id FROM audit.active_snapshot")}
            actual = pd.DataFrame(conn.execute("""
                SELECT hotel_name AS hotel, date_trunc('month',arrival_date)::date AS month,
                       sum(room_value_proxy) AS actual, max(status_date) AS ready
                FROM mart.dashboard_booking GROUP BY 1,2 ORDER BY 2,1
            """).fetchall())
            holidays = [r["holiday_date"] for r in conn.execute("""
                SELECT DISTINCT holiday_date FROM mart.external_holidays WHERE is_global AND 'Public'=ANY(holiday_types)
            """)]
            tourism = pd.DataFrame(conn.execute("""
                SELECT market_month AS month, indicator_code, observation_value FROM mart.tourism_monthly
                WHERE region_code='PT' AND accommodation_category='Total da hotelaria'
            """).fetchall())
            coverage = conn.execute("""
                SELECT calendar_start,calendar_end FROM audit.external_bundle WHERE snapshot_id=%s
            """, (snapshots["external"],)).fetchone()
            report = make_report(actual, holidays, tourism, coverage)
            conn.execute("""
                INSERT INTO analytics.room_forecast (booking_snapshot_id,external_snapshot_id,protocol,run_id,report)
                VALUES (%s,%s,%s,%s,%s)
                ON CONFLICT (booking_snapshot_id,external_snapshot_id,protocol) DO UPDATE SET report=excluded.report
            """, (snapshots["hotel"], snapshots["external"], PROTOCOL, uuid.uuid4(), Jsonb(report)))
    print(json.dumps({key: report[key] for key in ("selected", "test_comparison", "semester_comparison", "forecast_months")}, indent=2))


if __name__ == "__main__":
    main()
