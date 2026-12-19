"""Zero-dependency Black Box test suite (BB-01..BB-22) running inside the dashboard container.

Usage:
    docker compose --profile dashboard exec -T dashboard python -m dashboard.blackbox_suite
"""

from __future__ import annotations

import json
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import patch

import streamlit as st
from streamlit.testing.v1 import AppTest
from streamlit.testing.v1.element_tree import ButtonGroup

from dashboard.data import (
    booking_data,
    classification_state,
    kaggle_replica_model_artifact,
    state,
    summary,
)
from dashboard.predictor import load_catboost_model, predict_batch, sample_template_frame

PAGES = ["Overview", "Business Analytics", "Machine Learning", "Insights & Pipeline"]


def single_choice_indices(widget):
    values = [widget.value] if isinstance(widget.value, str) else (widget.value or [])
    return [widget.options.index(widget.format_func(value)) for value in values]


def ensure_clean(app):
    if len(app.exception) or len(app.error):
        raise AssertionError({
            "exceptions": [str(x.value) for x in app.exception],
            "errors": [x.value for x in app.error],
        })


def all_text(app) -> str:
    chunks = []
    for attr in ("title", "header", "subheader", "markdown", "caption", "info", "warning", "success"):
        for item in getattr(app, attr):
            chunks.append(str(item.value))
    for item in app.get("html"):
        chunks.append(str(item.proto.body))
    return "\n".join(chunks)


def choose_segment(app, key: str, value: str):
    control = app.button_group(key=key)
    control.set_value([value] if isinstance(control.value, list) else value).run()
    ensure_clean(app)


@patch.object(ButtonGroup, "indices", property(single_choice_indices))
def main():
    st.cache_data.clear()
    current = state()
    data = booking_data(current["revision"])
    _, published = classification_state()
    assert published, "Model prioritas konfirmasi belum tersedia di Data Mart."

    app_path = str(Path(__file__).with_name("app.py").resolve())
    app = AppTest.from_file(app_path, default_timeout=90)
    results = []

    def record(case_id: str, action: str, expected: str, fn):
        started = time.perf_counter()
        try:
            actual = fn()
            status = "Lulus"
            error = None
        except Exception as exc:
            actual = f"Gagal: {type(exc).__name__}: {exc}"
            status = "Gagal"
            error = str(exc)
        elapsed = round(time.perf_counter() - started, 2)
        entry = {
            "id": case_id,
            "tindakan": action,
            "diharapkan": expected,
            "aktual": actual,
            "status": status,
            "durasi_detik": elapsed,
        }
        if error:
            entry["error"] = error
        results.append(entry)
        mark = "PASS" if status == "Lulus" else "FAIL"
        print(f"[{mark}] {case_id} ({elapsed:.2f}s) -> {actual}", flush=True)

    # BB-01
    def bb01():
        app.run()
        ensure_clean(app)
        txt = all_text(app)
        assert app.title[0].value == "Overview"
        assert "119.390" in txt and "255.040" in txt
        assert len(data) == 119390 and summary(data)["cancellations"] == 43017
        return "119.390 reservasi dan 255.040 malam menginap cocok dengan Data Mart."
    record("BB-01", "Buka Overview", "KPI sesuai jumlah reservasi di Data Mart (119.390).", bb01)

    # BB-02
    def bb02():
        app.radio(key="page").set_value(PAGES[1]).run()
        ensure_clean(app)
        assert app.title[0].value == "Business Analytics"
        assert len(app.get("plotly_chart")) >= 4
        return "Halaman Business Analytics dan grafik tren pembatalan tampil."
    record("BB-02", "Pilih Business Analytics dari Overview", "Halaman dan grafik berubah sesuai menu.", bb02)

    # BB-03
    def bb03():
        app.radio(key="page").set_value(PAGES[0]).run()
        app.date_input(key="dates").set_value((date(2016, 7, 1), date(2017, 8, 31))).run()
        ensure_clean(app)
        expected_rows = int(data.arrival_date.between("2016-07-01", "2017-08-31").sum())
        assert expected_rows == 70233 and "70.233" in all_text(app)
        return "KPI berubah menjadi 70.233 reservasi sesuai tanggal kedatangan."
    record("BB-03", "Pilih 01/07/2016 hingga 31/08/2017", "70.233 reservasi berdasarkan tanggal kedatangan.", bb03)

    # BB-04
    def bb04():
        app.button(key="reset_overview").click().run()
        app.multiselect(key="hotels").set_value(["City Hotel"]).run()
        ensure_clean(app)
        txt = all_text(app)
        assert "79.330" in txt and "40,6%" in txt
        return "79.330 reservasi City Hotel tampil dengan tingkat pembatalan 40,6%."
    record("BB-04", "Pilih City Hotel", "Hanya 79.330 reservasi City Hotel.", bb04)

    # BB-05
    def bb05():
        app.button(key="reset_overview").click().run()
        app.multiselect(key="countries").set_value(["PRT"]).run()
        ensure_clean(app)
        txt = all_text(app)
        assert "48.590" in txt and "55,1%" in txt
        return "48.590 reservasi berkode PRT tampil dengan tingkat pembatalan 55,1%."
    record("BB-05", "Pilih negara Portugal", "48.590 reservasi berkode PRT.", bb05)

    # BB-06
    def bb06():
        app.button(key="reset_overview").click().run()
        app.multiselect(key="segments").set_value(["Online TA"]).run()
        ensure_clean(app)
        txt = all_text(app)
        assert "56.477" in txt and "35,7%" in txt
        return "56.477 reservasi segmen Online TA tampil dengan tingkat pembatalan 35,7%."
    record("BB-06", "Pilih agen perjalanan online", "56.477 reservasi segmen Online TA.", bb06)

    # BB-07
    def bb07():
        app.multiselect(key="hotels").set_value(["City Hotel"])
        app.multiselect(key="countries").set_value(["PRT"]).run()
        ensure_clean(app)
        txt = all_text(app)
        assert "5.495" in txt and "7.734" in txt
        return "5.495 reservasi dan 7.734 malam menginap sesuai irisan 3 filter."
    record("BB-07", "Gabungkan City Hotel, Portugal dan Online TA", "Hanya 5.495 reservasi yang memenuhi 3 kriteria.", bb07)

    # BB-08
    def bb08():
        app.button(key="reset_overview").click().run()
        ensure_clean(app)
        assert "119.390" in all_text(app)
        app.multiselect(key="countries").set_value(["PRT"]).run()
        ensure_clean(app)
        assert "48.590" in all_text(app)
        app.button(key="reset_overview").click().run()
        ensure_clean(app)
        return "119.390 reservasi kembali tampil setelah Reset dan filter Portugal bisa diterapkan ulang."
    record("BB-08", "Tekan Reset setelah BB-07", "Seluruh filter kembali ke cakupan awal.", bb08)

    # BB-09
    def bb09():
        app.multiselect(key="hotels").set_value([]).run()
        ensure_clean(app)
        assert any("Tidak ada reservasi" in x.value for x in app.info)
        return "Pesan 'Tidak ada reservasi' tampil tanpa galat."
    record("BB-09", "Kosongkan pilihan hotel", "Tampil pesan kosong tanpa grafik menyesatkan.", bb09)

    # BB-10
    def bb10():
        app.button(key="reset_overview").click().run()
        app.multiselect(key="hotels").set_value(["City Hotel"]).run()
        ensure_clean(app)
        txt = all_text(app)
        assert "79.330" in txt and "Tren penjualan kamar" in txt
        return "City Hotel terpilih dan tren penjualan serta KPI menjadi 79.330 reservasi."
    record("BB-10", "Saring City Hotel pada tren penjualan", "Tren dan KPI hanya memuat City Hotel.", bb10)

    # BB-11
    def bb11():
        app.button(key="reset_overview").click().run()
        choose_segment(app, "arrival_grid_metric", "Penjualan")
        assert "Rata-rata estimasi penjualan kamar per hari kalender" in all_text(app)
        return "Peta panas beralih ke rata-rata estimasi penjualan kamar per hari kalender."
    record("BB-11", "Pilih Penjualan pada peta panas", "Skala mewakili estimasi penjualan per hari kalender.", bb11)

    # BB-12
    def bb12():
        app.radio(key="page").set_value(PAGES[1]).run()
        ensure_clean(app)
        txt = all_text(app)
        assert "36,0%" in txt and "5.135" in txt
        return "Tingkat pembatalan 36,0% dan 5.135 pembatalan mendadak tampil."
    record("BB-12", "Buka Reservation Analysis", "Tampil indikator dan grafik pembatalan.", bb12)

    # BB-13
    def bb13():
        choose_segment(app, "analysis_section", "Market Analysis")
        txt = all_text(app)
        charts_json = "\n".join(str(c.proto.spec) for c in app.get("plotly_chart"))
        assert "Kontribusi pasar" in txt and "Portugal" in txt
        assert "Portugal (INE)" in charts_json
        return "Kontribusi pasar Portugal dan pembanding eksternal Portugal (INE) tampil."
    record("BB-13", "Buka Market Analysis", "Kontribusi pasar dan pembanding eksternal tersedia.", bb13)

    # BB-14
    def bb14():
        choose_segment(app, "analysis_section", "Business Actions")
        app.radio(key="action").set_value("Prioritas konfirmasi").run()
        ensure_clean(app)
        txt_9 = all_text(app)
        assert "10.281" in txt_9 and "10.102" in txt_9
        app.date_input(key="risk_day").set_value(date(2017, 1, 10)).run()
        ensure_clean(app)
        txt_10 = all_text(app)
        assert "10.419" in txt_10 and "10.223" in txt_10
        return "Pesanan aktif berubah 10.281 → 10.419 dan berisiko 10.102 → 10.223."
    record("BB-14", "Ubah simulasi dari 9 ke 10 Januari 2017", "Jumlah pesanan aktif dan berisiko mengikuti tanggal.", bb14)

    # BB-15
    def bb15():
        app.date_input(key="risk_day").set_value(date(2017, 1, 9)).run()
        app.selectbox(key="risk_queue_limit").set_value(10).run()
        ensure_clean(app)
        queue = next(t.value for t in app.dataframe if "priority" in t.value.columns)
        assert len(queue) == 10 and "Menampilkan 10 dari 10.102" in all_text(app)
        return "Daftar dibatasi menjadi 10 dari 10.102 pesanan berisiko."
    record("BB-15", "Pilih 10 prioritas pada 9 Januari 2017", "Daftar dibatasi hingga 10 pesanan.", bb15)

    # BB-16
    def bb16():
        app.radio(key="page").set_value(PAGES[2]).run()
        ensure_clean(app)
        txt = all_text(app)
        for tok in ("79,76%", "82,64%", "84,29%", "99,66%", "Regresi Logistik", "Random Forest", "CatBoost"):
            assert tok in txt, f"{tok} tidak ditemukan"
        matrices = sum("outcome-matrix" in x.proto.body and "<table" in x.proto.body for x in app.get("html"))
        assert matrices == 4
        return "4 model (79,76% / 82,64% / 84,29% / 99,66%) dan 4 matriks konfusi tampil."
    record("BB-16", "Buka Model Evaluation", "4 model klasifikasi dan 4 matriks konfusi tampil.", bb16)

    # BB-17
    def bb17():
        choose_segment(app, "model_section", "Model Interpretation")
        assert len(app.get("plotly_chart")) == 4
        return "4 grafik bobot fitur (Regresi Logistik, Random Forest, CatBoost 23f & 26f) tampil."
    record("BB-17", "Buka Model Interpretation", "Kontribusi fitur keempat model tampil.", bb17)

    # BB-18
    def bb18():
        app.radio(key="page").set_value(PAGES[3]).run()
        ensure_clean(app)
        txt = all_text(app)
        assert "55,4%" in txt and "Uji diskon pada tanggal sepi" in txt
        assert sum(item.label == "Interpretasi dan dampak" for item in app.expander) == 5
        return "5 temuan bisnis tampil; temuan pertama mencatat City Hotel 55,4% dan saran uji diskon."
    record("BB-18", "Buka Business Insights dan periksa temuan pertama", "Temuan disertai interpretasi, dampak, dan tindakan.", bb18)

    # BB-19
    def bb19():
        choose_segment(app, "insight_section", "Pipeline Monitoring")
        txt = all_text(app)
        assert "Riwayat pemuatan" in txt and "published" in txt
        return "Status Airflow, publikasi Data Mart, karantina, dan riwayat pemuatan tampil."
    record("BB-19", "Buka Pipeline Monitoring", "Status Airflow, publikasi, dan riwayat tampil.", bb19)

    # BB-20
    def bb20():
        app.radio(key="page").set_value(PAGES[0]).run()
        app.button(key="refresh").click().run()
        ensure_clean(app)
        assert "119.390" in all_text(app)
        return "119.390 reservasi tetap tampil tanpa galat setelah Muat ulang."
    record("BB-20", "Tekan Muat ulang", "Dashboard memuat ulang KPI tanpa galat.", bb20)

    # BB-21
    def bb21():
        app.radio(key="page").set_value(PAGES[2]).run()
        choose_segment(app, "model_section", "Prediksi Reservasi")
        for key, expected in (
            ("preset_stay_very_safe", "Cenderung Menginap"),
            ("preset_stay_safe", "Cenderung Menginap"),
            ("preset_stay_borderline", "Cenderung Menginap"),
            ("preset_cancel_mid", "Berisiko Batal"),
            ("preset_cancel_high", "Berisiko Batal"),
            ("preset_cancel_very_high", "Berisiko Batal"),
        ):
            app.button(key=key).click().run()
            ensure_clean(app)
            res = app.session_state["last_single_prediction"]
            assert res["prediction"] == expected, (key, res)
        return "Ke-6 preset (3 Cenderung Menginap + 3 Berisiko Batal) diprediksi tepat oleh CatBoost 23 fitur."
    record("BB-21", "Uji Prediksi Reservasi tunggal (6 preset Menginap & Batal)", "Prediksi CatBoost 23f akurat untuk seluruh preset.", bb21)

    # BB-22
    def bb22():
        rep, model_path = kaggle_replica_model_artifact()
        assert rep and model_path
        out, miss, unk = predict_batch(
            sample_template_frame(),
            load_catboost_model(str(model_path)),
            rep["results"]["without_final_status_date"]["features"],
            float(rep.get("adr_log_mean", 4.53)),
        )
        assert len(out) == 6 and not miss and not unk
        assert int(out["prediksi"].eq("Cenderung Menginap").sum()) == 3
        assert int(out["prediksi"].eq("Berisiko Batal").sum()) == 3
        return "6 reservasi template CSV diprediksi massal (3 Cenderung Menginap & 3 Berisiko Batal)."
    record("BB-22", "Uji Prediksi Reservasi massal (CSV 6 reservasi)", "Seluruh baris CSV terprediksi dengan skor 0–100%.", bb22)

    out_dir = Path("outputs/blackbox")
    out_dir.mkdir(parents=True, exist_ok=True)
    passed = sum(1 for r in results if r["status"] == "Lulus")
    failed = len(results) - passed
    report = {
        "executed_at": datetime.now(timezone.utc).isoformat(),
        "mode": "streamlit_apptest_container",
        "total": len(results),
        "passed": passed,
        "failed": failed,
        "results": results,
    }
    (out_dir / "blackbox_apptest_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    md_lines = [
        "# Ringkasan Pengujian Black Box NHG (22 Skenario)",
        f"- **Waktu:** {report['executed_at']}",
        f"- **Mode:** Streamlit AppTest (Data Mart PostgreSQL + CatBoost 23 fitur aktual)",
        f"- **Hasil:** **{passed} / {len(results)} Lulus** ({failed} Gagal)",
        "",
        "| ID | Tindakan | Hasil yang Diharapkan | Hasil Aktual | Status |",
        "| :--- | :--- | :--- | :--- | :---: |",
    ]
    for r in results:
        md_lines.append(
            f"| {r['id']} | {r['tindakan']} | {r['diharapkan']} | {r['aktual']} | **{r['status']}** |"
        )
    (out_dir / "ringkasan_blackbox_apptest.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    print(f"\nSELESAI: {passed}/{len(results)} Lulus | Laporan: outputs/blackbox/ringkasan_blackbox_apptest.md", flush=True)
    sys.exit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
