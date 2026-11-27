"""Integration checks against the real read-only mart and Streamlit widgets."""

import json
import re
import time
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import streamlit as st
from streamlit.testing.v1 import AppTest
from streamlit.testing.v1.element_tree import ButtonGroup

from dashboard.data import (
<<<<<<< HEAD
    booking_data, classification_state, connection, filtered, state, summary,
)
from dashboard.views import number

PAGES = ["Ringkasan", "Analisis Bisnis", "Machine Learning", "Insight & Rekomendasi"]
=======
    booking_data, cancellation_evaluation, cancellation_priority, connection, filtered, model_data,
    monthly_room_forecast, priority, state, summary,
)
from dashboard.evaluation import EVALUATION_NAMES, METRICS
from dashboard.views import number

PAGES = ["Ringkasan", "Analisis Bisnis", "Machine Learning", "Proyeksi Penjualan", "Insight & Rekomendasi"]
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935


def check(app):
    if len(app.exception) or len(app.error):
        raise AssertionError({"exceptions": [str(x.value) for x in app.exception],
                              "errors": [x.value for x in app.error]})


def single_choice_indices(widget):
    # AppTest 1.51 treats single-choice segmented controls as lists.
    values = [widget.value] if isinstance(widget.value, str) else (widget.value or [])
    return [widget.options.index(widget.format_func(value)) for value in values]


<<<<<<< HEAD
def validate_benchmark(app, published, cases):
    report = published["benchmark"]
    assert any("02/01/2017–31/08/2017 · 26.213 pesanan" in item.value for item in app.caption)
    assert app.selectbox(key="benchmark_model").options == ["Random Forest", "LightGBM", "CatBoost"]
    rows = app.dataframe[0].value
    assert len(rows) == 6
    for (code, scenarios), (_, model_rows) in zip(
            ((code, report["results"][code]) for code in ("rf", "lgbm", "catboost")),
            rows.groupby("Model", sort=False), strict=True):
        for setting, (_, row) in zip(("original", "validation_f1"), model_rows.iterrows(), strict=True):
            result = scenarios[setting]
            assert row["AUC latih"] == result["train"]["roc_auc"]
            assert row["AUC validasi"] == result["validation"]["roc_auc"]
            assert row["AUC uji"] == result["classification"]["roc_auc"]
            assert row["F1"] == result["classification"]["f1"] * 100
            assert row["Batal dalam kuota"] == result["priority"]["model"]["cancellations_detected"], code
    assert rows["Batal dalam kuota"].between(0, 3255).all()
    for code, setting in (("rf", "original"), ("lgbm", "validation_f1"), ("catboost", "validation_f1")):
        app.selectbox(key="benchmark_model").set_value(code).run()
        check(app)
        matrix = next(item.proto.body for item in app.get("html") if 'class="outcome-matrix"' in item.proto.body)
        counts = report["results"][code][setting]["classification"]["confusion_matrix"]
        assert re.findall(r"<strong>([\d.]+)</strong>", matrix) == [number(n) for row in counts for n in row]
    app.selectbox(key="benchmark_metric").set_value("ROC-AUC").run()
    check(app)
    app.button_group(key="prediction_view").set_value(["Prioritas per model"]).run()
    check(app)
    assert any("3.255" in item.proto.body and "Ditinjau per model" in item.proto.body for item in app.get("html"))
    for week in ("2017-01-02", "2017-08-28"):
        app.selectbox(key="benchmark_week").set_value(week).run()
        check(app)
        tested = report["results"]["rf"]["original"]["weekly"][week]["model"]["reviewed"]
        if tested:
            assert 0 < tested <= 100 and len(app.get("plotly_chart")) == 1
        else:
            assert any("Tidak ada pesanan yang bisa diprioritaskan" in item.value for item in app.info)
    app.button_group(key="prediction_view").set_value(["Cara kerja model"]).run()
    check(app)
    assert any("mart.booking_ml_features" in item.value for item in app.markdown)
    assert any("Model acuan tim reservasi" in item.value for item in app.markdown)
    cases.extend(["current_algorithm_benchmark", "weekly_benchmark_priorities", "model_methodology"])


=======
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
@patch.object(ButtonGroup, "indices", property(single_choice_indices))
def main():
    st.cache_data.clear()
    current = state()
    started = time.perf_counter()
    data = booking_data(current["revision"])
    seconds = time.perf_counter() - started
    actual = summary(data)
    assert actual["reservations"] == 119390 and actual["cancellations"] == 43017
    assert actual["check_outs"] == 75166 and actual["no_shows"] == 1207
    city = filtered(data, date(2016, 1, 1), date(2016, 12, 31), ["City Hotel"],
                    list(data.market_segment_name.unique()), list(data.distribution_channel_name.unique()))
    assert summary(city)["late_cancellations"] == 2106
    assert summary(city)["late_released_nights"] == 5884
    online = city[city.market_segment_name == "Online TA"]
    assert summary(online)["late_released_nights"] == 3969
    assert online[(online.lead_time <= 7) & (online.reservation_status == "Check-Out")].total_nights.sum() == 4770
<<<<<<< HEAD
    latest, published = classification_state()
    assert latest["status"]=="completed" and published
=======
    registry, experiments, scores = model_data(str(current["ml"]["run_id"]))
    frozen = scores[scores.experiment == registry["selected_experiment"]]
    eligible, model, lead = priority(frozen, 100, sorted(scores.hotel_name.unique()))
    assert len(eligible) == 12068 and len(model) == len(lead) == 1300
    active_metrics = registry["report"]["experiments"][registry["selected_experiment"]]
    for listing, method in [(model, "model"), (lead, "lead_time")]:
        reference = active_metrics["test_quota"][method]
        assert listing.target.sum() == reference["cancellations_detected"]
        assert listing.loc[listing.target == 1, "total_nights"].sum() == reference["canceled_booking_nights_covered"]
    inferred_matrix = pd.crosstab(frozen.target, frozen.predicted).reindex(index=[0, 1], columns=[0, 1], fill_value=0)
    assert inferred_matrix.values.tolist() == active_metrics["test"]["confusion_matrix"]
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
    with connection() as conn:
        role = conn.execute("SELECT current_user,current_setting('transaction_read_only') AS read_only,has_schema_privilege(current_user,'dwh','USAGE') AS dwh_access").fetchone()
    assert role["current_user"] == "nhg_reader" and role["read_only"] == "on" and not role["dwh_access"]
    assert data.source_row_number.is_unique and data.guest_country_code.nunique() > 1
    priced = data[data.reservation_status.eq("Check-Out") & data.adr.ge(0)]
    assert abs(data.room_value_proxy.sum() - (priced.adr * priced.total_nights).sum()) < 0.01
    app = AppTest.from_file("dashboard/app.py", default_timeout=90).run()
    check(app)
    assert len(app.get("plotly_chart")) == 2
    assert any("119.390 reservasi" in caption.value for caption in app.caption)
    app.multiselect(key="hotels").set_value(["City Hotel"])
    app.date_input(key="dates").set_value((date(2016, 1, 1), date(2016, 12, 31))).run()
    check(app)
    assert any("5.884" in item.proto.body for item in app.get("html"))
    app.multiselect(key="hotels").set_value([]).run()
    check(app)
    assert any("Tidak ada reservasi" in x.value for x in app.info)
    app.multiselect(key="hotels").set_value(["City Hotel", "Resort Hotel"])
    app.date_input(key="dates").set_value((date(2015, 7, 1), date(2017, 8, 31))).run()
    cases = ["management_kpi", "city_2016_reconciled", "empty_filter", "financial_proxy_reconciled"]
    app.radio(key="page").set_value(PAGES[1]).run()
    check(app)
    for dimension in ["Kelompok pemesan", "Cara memesan", "Jenis pelanggan", "Negara asal"]:
        app.button_group(key="market_dimension").set_value([dimension]).run()
        check(app)
        assert "Perkiraan penjualan kamar" in app.dataframe[0].value.columns
    app.multiselect(key="countries").set_value(["PRT"]).run()
    check(app)
    app.multiselect(key="channels").set_value(["Direct"]).run()
    check(app)
    app.radio(key="page").set_value(PAGES[0]).run()
    check(app)
    expected = int((data.guest_country_code.eq("PRT") & data.distribution_channel_name.eq("Direct")).sum())
    assert any(f'{expected:,}'.replace(",", ".") + " reservasi" in x.value for x in app.caption)
    app.multiselect(key="countries").set_value([])
    app.multiselect(key="channels").set_value([]).run()
    app.radio(key="page").set_value(PAGES[1]).run()
    check(app)
    for segment in ["Kamar & waktu pesan", "Pembatalan pesanan", "Pariwisata, libur & cuaca"]:
        app.button_group(key="analysis_section").set_value([segment]).run()
        check(app)
        assert len(app.get("plotly_chart")) >= 2
        cases.append(segment)
        if segment == "Pembatalan pesanan":
            app.slider(key="days_left").set_value(7).run()
            check(app)
            cases.append("resale_window")
        if segment == "Pariwisata, libur & cuaca":
            app.button_group(key="ine_indicator").set_value(["nights"]).run()
            check(app)
            assert any("malam per orang" in item.value for item in app.caption)
    app.radio(key="page").set_value(PAGES[2]).run()
    check(app)
    assert app.title[0].value == "Risiko pembatalan reservasi"
<<<<<<< HEAD
    with patch("dashboard.cancellation.classification_state", return_value=({"status":"failed"}, None)):
        app.run()
        assert any("Pembaruan klasifikasi gagal" in item.value for item in app.warning)
        assert not app.selectbox
    with patch("dashboard.cancellation.classification_state", return_value=({"status":"failed"}, published)):
        app.run()
        assert app.warning and app.selectbox(key="benchmark_model")
    app.run()
    cases.append("failed_classification_with_and_without_published_result")
    validate_benchmark(app, {"benchmark": published["report"]}, cases)
    assert app.radio(key="page").options == PAGES
    app.radio(key="page").set_value(PAGES[3]).run()
    check(app)
=======
    evaluation = cancellation_evaluation(str(registry["run_id"]))
    if evaluation:
        week = app.selectbox(key="priority_week").value
        weekly = cancellation_priority(str(registry["run_id"]), week)
        assert app.selectbox(key="priority_model").options == [
            name for code, name in EVALUATION_NAMES.items() if code in evaluation["results"]
        ]
        for code, result in evaluation["results"].items():
            candidates = weekly[weekly.experiment.eq(code)]
            expected = result["weekly"][str(week)]["model"]
            assert candidates.probability.is_monotonic_decreasing
            assert candidates.head(100).canceled.sum() == expected["cancellations_detected"]
        app.selectbox(key="priority_hotel").set_value("Resort Hotel")
        app.selectbox(key="priority_model").set_value("catboost_calendar").run()
        check(app)
        app.selectbox(key="priority_compare").set_value("C_calendar_forest").run()
        check(app)
        actual = app.dataframe[0].value
        expected = weekly[weekly.hotel_name.eq("Resort Hotel")]
        first = expected[expected.experiment.eq("catboost_calendar")].head(100)
        second = expected[expected.experiment.eq("C_calendar_forest")].reset_index(drop=True)
        correct_ranks = pd.Series(second.index + 1, index=second.source_row_number)
        assert actual.source_row_number.tolist() == first.source_row_number.tolist()
        assert actual.other_priority.tolist() == actual.source_row_number.map(correct_ranks).tolist()
        app.selectbox(key="priority_week").set_value(date(2017, 8, 28)).run()
        check(app)
        assert any("Pada tanggal tinjau ini" in item.value for item in app.info)
        cases.append("weekly_priorities_for_all_models")
    assert app.radio(key="page").options == PAGES
    cases.append("dashboard_navigation")
    app.button_group(key="prediction_view").set_value(["Hasil pengujian"]).run()
    check(app)
    assert not any(item.key == "classifier_threshold" for item in app.selectbox)
    assert any("Periode pemesanan pada data uji" in item.value for item in app.caption)
    combined = cancellation_evaluation(str(registry["run_id"]))
    if combined:
        alternatives = combined.get("classification_f1", {})
        assert combined["rows"] == 26213 and len(combined["results"]) == (11 if alternatives else 8)
        assert any("02/01/2017–31/08/2017" in item.value for item in app.caption)
        active_code = registry["selected_experiment"]
        active_classification = alternatives.get(active_code, combined["results"][active_code]["classification"])
        missed, found = active_classification["confusion_matrix"][1]
        table = next(item.proto.body for item in app.get("html") if '<table aria-label="Perbandingan metrik model">' in item.proto.body)
        assert table.count('scope="row"') == len(combined["results"])
        assert not any(item.value == "Daftar prioritas telepon" for item in app.subheader)
        for code, result in combined["results"].items():
            name = EVALUATION_NAMES[code]
            row = table.split(f'<th scope="row">{name}</th>', 1)[1].split("</tr>", 1)[0]
            values = re.findall(r"<td>(?:<strong>)?([0-9,%]+)", row)
            metrics = alternatives.get(code, result["classification"])
            assert values == [number(metrics[key], 3) if label == "ROC-AUC" else number(metrics[key] * 100, 2) + "%"
                              for label, key in METRICS.items()]
        assert app.selectbox(key="comparison_metric").options == list(METRICS)
        app.selectbox(key="comparison_metric").set_value("Akurasi").run()
        check(app)
        app.selectbox(key="model").set_value("catboost_calendar_rain_ine").run()
        check(app)
        assert any("Dari 8.123 pesanan yang benar-benar batal, model mengenali 306 (3,8%)."
                   in item.value for item in app.caption)
        matrix = next(item.proto.body for item in app.get("html") if 'class="outcome-matrix"' in item.proto.body)
        assert re.findall(r"<strong>([\d.]+)</strong>", matrix) == ["17.971", "119", "7.817", "306"]
        if alternatives:
            app.selectbox(key="model").set_value("forest_calendar_rain_ine").run()
            check(app)
            assert any("model mengenali 3.700 (45,5%)" in item.value for item in app.caption)
            assert any("70,07%" in item.proto.body and "48,54%" in item.proto.body
                       for item in app.get("html") if 'class="evaluation-table"' in item.proto.body)
            cases.append("forest_optimized_classification_metrics")
        app.selectbox(key="model").set_value(registry["selected_experiment"]).run()
        check(app)
    else:
        missed, found = inferred_matrix.loc[1]
    counts = f"Dari {number(found + missed)} pesanan yang benar-benar batal, model mengenali {number(found)}"
    assert any(counts in item.value and f"Sebanyak {number(missed)} diprediksi menginap." in item.value for item in app.caption)
    assert not any("Kuota" in item.label for item in app.selectbox)
    app.selectbox(key="model").set_value("C_calendar_forest").run()
    check(app)
    assert any("Random Forest" in item.value for item in app.caption)
    app.button_group(key="prediction_view").set_value(["Cara kerja model"]).run()
    check(app)
    assert any("mart.booking_ml_features" in item.value for item in app.markdown)
    tested = number(combined["rows"] if combined else len(frozen))
    assert any(tested in item.value for item in app.markdown)
    app.radio(key="page").set_value(PAGES[3]).run()
    check(app)
    forecast = monthly_room_forecast(current["revision"])
    if forecast:
        projection = pd.DataFrame(forecast["forecast"])
        assert projection.groupby("hotel").size().eq(39).all()
        assert projection.month.min().startswith("2017-10-01")
        assert projection.month.max().startswith("2020-12-01")
        assert len(app.get("plotly_chart")) == 2 and len(app.table) == 2
        assert forecast["test_rows"] == len(forecast["test"]) == 42
        assert forecast["semester_cases"] == 4
        assert any("RMSE uji bulanan" in table.value.columns for table in app.table)
        ridge_test = pd.DataFrame(forecast["test"])
        rmse = ((ridge_test.actual - ridge_test["ridge_ine"]).pow(2).mean()) ** 0.5
        assert abs(forecast["test_comparison"]["ridge_ine"]["rmse"] - rmse) < 1e-5
        assert any(f'RMSE {number(rmse)}' in item.value for item in app.markdown)
        assert "seasonal_naive" not in projection.columns
        january = projection[projection.month.str.startswith(("2018-01", "2019-01", "2020-01"))]
        assert january.groupby("hotel")["ridge_seasonal"].nunique().eq(3).all()
        app.selectbox(key="forecast_hotel").set_value("Resort Hotel").run()
        check(app)
        semester = projection.month.ge("2018-01") & projection.month.lt("2018-07")
        resort_total = projection.loc[projection.hotel.eq("Resort Hotel") & semester, "ridge_seasonal"].sum()
        assert any(number(resort_total) in item.proto.body for item in app.get("html"))
        app.selectbox(key="forecast_period").set_value(pd.Timestamp("2017-07-01")).run()
        check(app)
        assert any("Sep 2017" in item.value for item in app.caption)
        app.selectbox(key="forecast_period").set_value("Seluruh periode").run()
        check(app)
        details = next(item.value for item in app.dataframe if "Bulan kedatangan" in item.value.columns)
        assert len(details) == 66
        cases.append("monthly_projection_to_2020_and_semester_backtest")
    app.radio(key="page").set_value(PAGES[4]).run()
    check(app)
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
    assert len(app.get("plotly_chart")) == 1
    cases.extend(["full_cancellation_test_population", "cancellation_methodology", "insight_chart", "country_filter"])
    with patch("dashboard.data.state", side_effect=RuntimeError("Simulated unavailable database")):
        failed = AppTest.from_file("dashboard/app.py", default_timeout=90).run()
        assert not len(failed.exception) and any("Data mart belum" in x.value for x in failed.error)
    cases.append("unavailable_database_friendly_message")
    report = {"status": "verified", "verified_at": datetime.now(timezone.utc).isoformat(),
              "source": "PostgreSQL mart; actual project data", "role": role,
              "rows": len(data), "cold_booking_query_seconds": round(seconds, 3),
              "city_2016_late_cancellations": 2106, "city_2016_late_released_nights": 5884,
<<<<<<< HEAD
              "ml_run_id": str(published["run_id"]),
=======
              "ml_run_id": str(registry["run_id"]), "priority_model": int(model.target.sum()), "priority_lead_time": int(lead.target.sum()),
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
              "cases": cases}
    Path("outputs/validation_dashboard.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2), flush=True)


if __name__ == "__main__":
    main()
