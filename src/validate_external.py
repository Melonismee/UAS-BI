"""Uji integrasi yang mempertahankan hotel dan mengembalikan paket snapshot acuan."""

import contextlib
import io
import json
import logging
import shutil
import tempfile
import urllib.error
from unittest.mock import patch
from datetime import datetime, timezone
from pathlib import Path

<<<<<<< HEAD
from src.booking_pipeline import connect, mart_controls
from src.external_pipeline import controls, load
from src.external_sources import fetch_json
from src.raw_storage import read_raw
=======
from src.booking_pipeline import connect, file_hash, mart_controls
from src.external_pipeline import controls, load
from src.external_sources import fetch_json
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935


def quiet_load(*args, **kwargs):
    with contextlib.redirect_stdout(io.StringIO()):
        return load(*args, **kwargs)


def state():
    with connect() as conn:
        return {"booking":mart_controls(conn),"external":controls(conn),
                "active":conn.execute("SELECT snapshot_id FROM audit.active_snapshot WHERE source_name='external'").fetchone()["snapshot_id"]}


def assert_unchanged(before):
    if state() != before:
        raise AssertionError("Kegagalan atau rerun mengubah data aktif.")


def simulated_api_failure(*args, **kwargs):
    raise RuntimeError("SIMULATED API TIMEOUT for recovery test")


def main():
    Path("logs").mkdir(exist_ok=True)
    logging.basicConfig(level=logging.INFO,handlers=[logging.FileHandler("logs/external_pipeline.log")])
    folder = Path("data/input/external")
    results = []
    with patch('src.external_sources.urllib.request.urlopen',side_effect=urllib.error.URLError('SIMULATED timeout')) as request_mock:
        with patch('src.external_sources.time.sleep'):
            try:
                fetch_json('https://example.invalid/nhg-test','retry-test','test','unused.json',timeout=1,attempts=3)
            except RuntimeError:
                pass
            else:
                raise AssertionError('Retry harus berakhir dengan kegagalan eksplisit.')
        if request_mock.call_count != 3:
            raise AssertionError('Batas retry tidak diterapkan.')
    results.append({'check':'bounded_http_retry_with_simulated_network_error','status':'pass','attempts':3})
    first = quiet_load(folder,reprocess=True)
    before = state()
    expected = {"weather_rows":1586,"holiday_rows":51,"tourism_values":52,"hotel_months":52,
                "reservations":119390,"unique_reservations":119390,"arrival_weather_matches":119390,
                "arrival_calendar_matches":119390}
    for key,value in expected.items():
        if before["external"][key] != value:
            raise AssertionError(f"Kontrol eksternal tidak cocok: {key}")
    results.append({"check":"canonical_counts_and_no_join_fanout","status":"pass"})
    rerun = quiet_load(folder)
    assert_unchanged(before)
    if rerun["status"] != "no_op":
        raise AssertionError("Snapshot identik tidak menjadi no-op.")
    results.append({"check":"identical_snapshot_no_op","status":"pass","run_id":rerun["run_id"]})

    with connect() as conn:
        scope = conn.execute("""
            SELECT count(*) FILTER (WHERE holiday_date BETWEEN '2015-07-01' AND '2017-08-31') AS events_in_period,
                   count(*) FILTER (WHERE holiday_date BETWEEN '2015-07-01' AND '2017-08-31' AND NOT is_global) AS regional_events
            FROM mart.external_holidays
        """).fetchone()
        if scope != {"events_in_period":36,"regional_events":7}:
            raise AssertionError(f"Cakupan kalender berbeda: {scope}")
        carnival = conn.execute("""
            SELECT bool_and(NOT arrival_is_national_public_holiday AND arrival_is_national_optional_holiday) AS correct
            FROM mart.booking_context WHERE arrival_date='2016-02-09'
        """).fetchone()["correct"]
        if carnival is not True:
            raise AssertionError("Optional holiday tercampur dengan national Public.")
        checks = conn.execute("""
            SELECT observation_value FROM mart.tourism_monthly WHERE indicator_code='guests'
            AND market_month IN ('2017-01-01','2017-08-01') ORDER BY market_month
        """).fetchall()
        if [int(r["observation_value"]) for r in checks] != [932000,2350000]:
            raise AssertionError("Kategori atau pengali INE salah.")
        missing = conn.execute("""
            SELECT count(*) AS n FROM mart.booking_context
            WHERE is_cancellation AND NOT cancellation_day_weather_available
              AND (status_date >= '2015-07-01' AND status_date <= '2017-08-31')
        """).fetchone()["n"]
        if missing:
            raise AssertionError("Cuaca hilang di dalam cakupan tanggal sumber.")
    results.append({"check":"holiday_scope_optional_and_ine_units","status":"pass","scope":scope})

    try:
        quiet_load(folder,fail_before_publish=True)
    except RuntimeError as exc:
        if "Simulasi kegagalan eksternal" not in str(exc):
            raise
    else:
        raise AssertionError("Simulasi kegagalan tidak berjalan.")
    assert_unchanged(before)
    results.append({"check":"atomic_rollback_all_external_sources","status":"pass"})

    with tempfile.TemporaryDirectory() as temporary:
        bad = Path(temporary)
        for path in folder.iterdir():
            if path.is_file():
                shutil.copyfile(path,bad/path.name)
        weather = bad/"open_meteo_weather.csv"
        lines = weather.read_text(encoding="utf-8").splitlines()
        weather.write_text("\n".join(lines+[lines[1]])+"\n",encoding="utf-8")
        try:
            quiet_load(bad)
        except ValueError as exc:
            if "Quality gate eksternal" not in str(exc):
                raise
        else:
            raise AssertionError("Kunci cuaca duplikat lolos publikasi.")
    assert_unchanged(before)
    results.append({"check":"duplicate_weather_quarantined_and_publication_blocked","status":"pass"})

    try:
        quiet_load(folder,mode="api",fetcher=simulated_api_failure)
    except RuntimeError as exc:
        if "SIMULATED API TIMEOUT" not in str(exc):
            raise
    else:
        raise AssertionError("API gagal tanpa fallback harus mempertahankan paket aktif.")
    assert_unchanged(before)
    results.append({"check":"simulated_api_failure_preserves_active_snapshot","status":"pass"})
    fallback = quiet_load(folder,mode="api",allow_snapshot_fallback=True,fetcher=simulated_api_failure)
    if fallback["mode"] != "snapshot_fallback" or not fallback["fallback_error"]:
        raise AssertionError("Fallback tidak diberi label eksplisit.")
    results.append({"check":"explicit_snapshot_fallback_after_simulated_timeout","status":"pass"})
    restored = quiet_load(folder)
    assert_unchanged(before)
    results.append({"check":"reference_snapshot_restored","status":"pass","run_id":restored["run_id"]})

    with connect() as conn:
        active = conn.execute("SELECT raw_path,sha256,byte_size FROM audit.source_snapshot WHERE snapshot_id=%s",(before["active"],)).fetchone()
<<<<<<< HEAD
        read_raw(active["raw_path"], active["sha256"], active["byte_size"])
=======
        if file_hash(Path(active["raw_path"])) != active["sha256"] or Path(active["raw_path"]).stat().st_size != active["byte_size"]:
            raise AssertionError("Identitas raw bundle tidak cocok.")
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
    results.append({"check":"active_bundle_checksum_and_size","status":"pass"})
    report = {"verified_at":datetime.now(timezone.utc).isoformat(),"checks":results,"final_state":state()}
    Path("outputs/validation_external.json").write_text(json.dumps(report,indent=2,default=str),encoding="utf-8")
    print(json.dumps(report,indent=2,default=str))


if __name__ == "__main__":
    main()
