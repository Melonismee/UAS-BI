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

PAGES = ["Overview", "Business Analytics", "Machine Learning", "Insights & Pipeline"]


def check(app):
    if len(app.exception) or len(app.error):
        raise AssertionError({"exceptions": [str(x.value) for x in app.exception],
                              "errors": [x.value for x in app.error]})


def single_choice_indices(widget):
    # AppTest 1.51 treats single-choice segmented controls as lists.
    values = [widget.value] if isinstance(widget.value, str) else (widget.value or [])
    return [widget.options.index(widget.format_func(value)) for value in values]


def choose(app, key, value):
    control = app.button_group(key=key)
    control.set_value([value] if isinstance(control.value, list) else value).run()
    check(app)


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
    app = AppTest.from_file(str(Path(__file__).with_name("app.py").resolve()), default_timeout=90).run()
    check(app)
    assert app.title[0].value == "Overview"
    assert {item.value for item in app.subheader} >= {
        "Tren penjualan kamar", "Hasil akhir pesanan", "Pasar utama", "Kinerja kanal pemesanan",
        "Sebaran tarif kamar", "Sebaran lama menginap",
    }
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
    assert len(app.get("plotly_chart")) >= 4
    choose(app, "analysis_section", "Market Analysis")
    for dimension in ["Kelompok pemesan", "Cara memesan", "Jenis pelanggan", "Negara asal"]:
        choose(app,"market_dimension",dimension)
    choose(app,"ine_indicator","nights")
    for layer in ["Hari libur","Hujan"]:
        app.radio(key="context_layer").set_value(layer).run()
        check(app)
    app.multiselect(key="countries").set_value(["PRT"])
    app.multiselect(key="channels").set_value(["Direct"]).run()
    app.radio(key="page").set_value(PAGES[0]).run()
    check(app)
    expected = int((data.guest_country_code.eq("PRT") & data.distribution_channel_name.eq("Direct")).sum())
    assert any(number(expected) in x.proto.body for x in app.get("html"))
    app.button(key="reset_overview").click().run()
    app.radio(key="page").set_value(PAGES[1]).run()
    choose(app,"analysis_section","Business Actions")
    app.slider(key="days_left").set_value(7).run()
    check(app)
    app.radio(key="action").set_value("Prioritas konfirmasi").run()
    check(app)
    app.selectbox(key="risk_hotel").set_value("City Hotel").run()
    check(app)
    queue = next(table.value for table in app.dataframe if "priority" in table.value.columns)
    assert len(queue)==25 and queue.hotel_name.eq("City Hotel").all()
    assert queue.probability.is_monotonic_decreasing and queue.days_until_arrival.gt(0).all()
    assert queue.probability.ge(published["report"]["models"]["catboost"]["thresholds"]["validation_f1"]).all()
    app.selectbox(key="risk_queue_limit").set_value(10).run()
    check(app)
    reduced = next(table.value for table in app.dataframe if "priority" in table.value.columns)
    assert reduced.source_row_number.tolist()==queue.source_row_number.head(10).tolist()
    cases.extend(["market_filters","resale_window","catboost_queue_order_filters_limit"])
    app.radio(key="page").set_value(PAGES[2]).run()
    check(app)
    assert sum("outcome-matrix" in x.proto.body and "<table" in x.proto.body for x in app.get("html"))==4
    choose(app,"model_section","Model Interpretation")
    assert len(app.get("plotly_chart"))==4
    choose(app,"model_section","Prediksi Reservasi")
    for preset_key, expected_pred in (
        ("preset_stay_very_safe", "Cenderung Menginap"),
        ("preset_stay_safe", "Cenderung Menginap"),
        ("preset_stay_borderline", "Cenderung Menginap"),
        ("preset_cancel_mid", "Berisiko Batal"),
        ("preset_cancel_high", "Berisiko Batal"),
        ("preset_cancel_very_high", "Berisiko Batal"),
    ):
        app.button(key=preset_key).click().run()
        check(app)
        assert any("Hasil prediksi reservasi" == item.value for item in app.subheader)
        res = app.session_state["last_single_prediction"]
        assert res["prediction"] == expected_pred, (preset_key, res)
    next(b for b in app.button if b.label == "Prediksi risiko pembatalan").click().run()
    check(app)
    from dashboard.data import kaggle_replica_model_artifact
    from dashboard.predictor import load_catboost_model, predict_batch, sample_template_frame
    rep_pred, model_path = kaggle_replica_model_artifact()
    assert rep_pred and model_path
    batch_out, batch_missing, batch_unknown = predict_batch(
        sample_template_frame(),
        load_catboost_model(str(model_path)),
        rep_pred["results"]["without_final_status_date"]["features"],
        float(rep_pred.get("adr_log_mean", 4.53)),
    )
    assert len(batch_out) == 6 and not batch_missing and not batch_unknown
    assert int(batch_out["prediksi"].eq("Cenderung Menginap").sum()) == 3
    assert int(batch_out["prediksi"].eq("Berisiko Batal").sum()) == 3
    assert batch_out["probabilitas_batal"].between(0.0, 1.0).all()
    cases.append("catboost_23f_single_and_batch_prediction")
    menu_labels = ["Overview", *PAGES[1:]]
    assert all(label.endswith(page) for label, page in zip(app.radio(key="page").options, menu_labels, strict=True))
    app.radio(key="page").set_value(PAGES[3]).run()
    check(app)
    assert not app.get("plotly_chart")
    assert sum(item.label == "Interpretasi dan dampak" for item in app.expander) == 5
    choose(app,"insight_section","Pipeline Monitoring")
    assert any(item.value=="Riwayat pemuatan" for item in app.subheader)
    cases.extend(["model_comparison","model_interpretation","five_actionable_insights","country_filter","pipeline_monitoring"])
    with patch("dashboard.data.state", side_effect=RuntimeError("Simulated unavailable database")):
        failed = AppTest.from_file(str(Path(__file__).with_name("app.py").resolve()), default_timeout=90).run()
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
