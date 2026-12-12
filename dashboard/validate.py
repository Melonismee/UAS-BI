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
    booking_data, classification_state, connection, filtered, state, summary,
)
from dashboard.views import number

PAGES = ["Overview", "Analisis Bisnis", "Evaluasi Model", "Insight"]


def check(app):
    if len(app.exception) or len(app.error):
        raise AssertionError({"exceptions": [str(x.value) for x in app.exception],
                              "errors": [x.value for x in app.error]})


def single_choice_indices(widget):
    # AppTest 1.51 treats single-choice segmented controls as lists.
    values = [widget.value] if isinstance(widget.value, str) else (widget.value or [])
    return [widget.options.index(widget.format_func(value)) for value in values]


def validate_benchmark(app, published, cases):
    report = published["benchmark"]
    assert any("02/01/2017–31/08/2017 · 26.213 pesanan" in item.value for item in app.caption)
    assert app.selectbox(key="benchmark_model").options == ["Random Forest", "LightGBM", "CatBoost"]
    assert len(app.dataframe[0].value)==3
    rows = app.dataframe[1].value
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
    latest, published = classification_state()
    assert latest["status"]=="completed" and published
    with connection() as conn:
        role = conn.execute("SELECT current_user,current_setting('transaction_read_only') AS read_only,has_schema_privilege(current_user,'dwh','USAGE') AS dwh_access").fetchone()
    assert role["current_user"] == "nhg_reader" and role["read_only"] == "on" and not role["dwh_access"]
    assert data.source_row_number.is_unique and data.guest_country_code.nunique() > 1
    priced = data[data.reservation_status.eq("Check-Out") & data.adr.ge(0)]
    assert abs(data.room_value_proxy.sum() - (priced.adr * priced.total_nights).sum()) < 0.01
    app = AppTest.from_file("dashboard/app.py", default_timeout=90).run()
    check(app)
    assert app.title[0].value == "Overview"
    assert {item.value for item in app.subheader} >= {
        "Peta asal tamu", "Penjualan kamar per bulan dan tahun", "Tarif kamar dan suhu per bulan",
        "Ketepatan prediksi CatBoost", "Malam yang dibatalkan mendadak",
    }
    app.query_params["tampilan"] = "baru"
    app.run()
    check(app)
    assert app.title[0].value == "Overview"
    assert {item.value for item in app.subheader} >= {
        "Tren penjualan kamar", "Hasil akhir pesanan", "5 pasar terbesar", "Perbandingan hotel",
    }
    assert len(app.get("arrow_vega_lite_chart")) == 2 and len(app.get("plotly_chart")) == 1
    assert any("119.390 reservasi" in heading.proto.help for heading in app.subheader)
    assert not any(group.key == "overview_period" for group in app.button_group)
    assert app.date_input(key="dates").value == (date(2015, 7, 1), date(2017, 8, 31))
    app.date_input(key="dates").set_value((date(2017, 6, 1), date(2017, 8, 31))).run()
    check(app)
    assert app.date_input(key="dates").value == (date(2017, 6, 1), date(2017, 8, 31))
    app.button(key="reset_overview").click().run()
    check(app)
    assert app.date_input(key="dates").value == (date(2015, 7, 1), date(2017, 8, 31))
    app.multiselect(key="hotels").set_value(["City Hotel"])
    app.date_input(key="dates").set_value((date(2016, 1, 1), date(2016, 12, 31))).run()
    check(app)
    assert any("Tingkat pembatalan" in item.proto.body for item in app.get("html"))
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
        assert any("Perkiraan penjualan kamar" in table.value.columns for table in app.dataframe)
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
    for segment in ["Kamar & Waktu Pesan", "Simulasi Risiko Pembatalan", "Pembatalan Aktual", "Hotel & Pasar Portugal"]:
        app.button_group(key="analysis_section").set_value([segment]).run()
        check(app)
        assert len(app.get("plotly_chart")) >= 1
        cases.append(segment)
        if segment == "Simulasi Risiko Pembatalan":
            app.selectbox(key="risk_hotel").set_value("City Hotel").run()
            check(app)
            assert app.date_input(key="risk_day").value==date(2017,1,9)
            queue = next(table.value for table in app.dataframe if "priority" in table.value.columns)
            assert len(queue) == 25 and queue.at_risk.all()
            assert queue.hotel_name.eq("City Hotel").all() and queue.days_until_arrival.gt(0).all()
            assert queue.probability.is_monotonic_decreasing
            assert queue.priority.tolist() == list(range(1, 26))
            app.selectbox(key="risk_queue_limit").set_value(10).run()
            check(app)
            reduced_queue = next(table.value for table in app.dataframe if "priority" in table.value.columns)
            assert reduced_queue.source_row_number.tolist() == queue.source_row_number.head(10).tolist()
            cases.append("risk_queue_order_filters_and_limit")
        if segment == "Pembatalan Aktual":
            app.slider(key="days_left").set_value(7).run()
            check(app)
            cases.append("resale_window")
        if segment == "Hotel & Pasar Portugal":
            app.button_group(key="ine_indicator").set_value(["nights"]).run()
            check(app)
            assert any("malam per orang" in item.value for item in app.caption)
    app.radio(key="page").set_value(PAGES[2]).run()
    check(app)
    assert app.title[0].value == "Evaluasi Model"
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
    menu_labels = ["Overview", *PAGES[1:]]
    assert all(label.endswith(page) for label, page in zip(app.radio(key="page").options, menu_labels, strict=True))
    app.radio(key="page").set_value(PAGES[3]).run()
    check(app)
    assert not app.get("plotly_chart")
    assert sum(item.label == "Lihat angkanya" for item in app.expander) == 5
    assert any("170 pembatalan lebih banyak" in item.proto.body for item in app.get("html"))
    cases.extend(["full_cancellation_test_population", "cancellation_methodology", "five_actionable_insights", "country_filter"])
    with patch("dashboard.data.state", side_effect=RuntimeError("Simulated unavailable database")):
        failed = AppTest.from_file("dashboard/app.py", default_timeout=90).run()
        assert not len(failed.exception) and any("Data mart belum" in x.value for x in failed.error)
    cases.append("unavailable_database_friendly_message")
    report = {"status": "verified", "verified_at": datetime.now(timezone.utc).isoformat(),
              "source": "PostgreSQL mart; actual project data", "role": role,
              "rows": len(data), "cold_booking_query_seconds": round(seconds, 3),
              "city_2016_late_cancellations": 2106, "city_2016_late_released_nights": 5884,
              "ml_run_id": str(published["run_id"]),
              "cases": cases}
    Path("outputs/validation_dashboard.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2), flush=True)


if __name__ == "__main__":
    main()
