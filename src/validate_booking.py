"""Pemeriksaan integrasi terhadap data aktif, tanpa mengganti sumber asli."""

import contextlib
import io
import json
import logging
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from src.booking_pipeline import connect, load, mart_controls, verify


def fingerprint():
    with connect() as conn:
        return conn.execute("""
            SELECT count(*) AS rows, sum(booking_key) AS key_sum,
                   sum(total_nights) AS nights, sum(adr) AS adr,
                   min(booking_key) AS first_key, max(booking_key) AS last_key
            FROM mart.booking_detail
        """).fetchone()


def quiet_load(*args, **kwargs):
    with contextlib.redirect_stdout(io.StringIO()):
        load(*args, **kwargs)


def main():
    Path("logs").mkdir(exist_ok=True)
    logging.basicConfig(level=logging.INFO, handlers=[logging.FileHandler("logs/booking_pipeline.log")])
    source = Path("data/input/hotel.csv")
    before = fingerprint()
    results = []
    with contextlib.redirect_stdout(io.StringIO()):
        verify(source)
    results.append({"check": "source_mart_and_canonical_controls", "status": "pass"})

    quiet_load(source)
    run = json.loads(Path("outputs/latest_run.json").read_text())
    if run["status"] != "no_op" or fingerprint() != before:
        raise AssertionError("Rerun mengganti data atau menambah fakta.")
    results.append({"check": "identical_snapshot_no_op", "status": "pass", "run_id": run["run_id"]})

    try:
        quiet_load(source, fail_before_publish=True)
    except RuntimeError as exc:
        if "Simulasi kegagalan" not in str(exc):
            raise
    else:
        raise AssertionError("Simulasi kegagalan tidak menghentikan publikasi.")
    failed = json.loads(Path("outputs/latest_run.json").read_text())
    if failed["status"] != "failed" or fingerprint() != before:
        raise AssertionError("Rollback gagal mempertahankan data dan kunci fakta aktif.")
    results.append({"check": "rollback_before_publication", "status": "pass", "run_id": failed["run_id"]})

    with tempfile.TemporaryDirectory() as folder:
        corrupt = Path(folder) / "bad_header.csv"
        corrupt.write_text("wrong_header\ninvalid\n", encoding="utf-8")
        try:
            quiet_load(corrupt)
        except ValueError as exc:
            if "header" not in str(exc):
                raise
        else:
            raise AssertionError("Header rusak diterima.")
    failed = json.loads(Path("outputs/latest_run.json").read_text())
    if fingerprint() != before:
        raise AssertionError("File rusak mengubah data aktif.")
    results.append({"check": "corrupt_header_preserves_active_snapshot", "status": "pass", "run_id": failed["run_id"]})

    with connect() as conn:
        counts = conn.execute("""
            SELECT count(*) FILTER (WHERE children IS NULL) AS missing_children,
                   count(*) FILTER (WHERE 'identical_source_row_preserved' = ANY(quality_flags)) AS identical_rows,
                   count(*) FILTER (WHERE guest_country_code = 'Unknown') AS unknown_guest_country
            FROM mart.booking_detail
        """).fetchone()
        if counts != {"missing_children": 4, "identical_rows": 31994, "unknown_guest_country": 488}:
            raise AssertionError(f"Penanganan NULL dan baris identik tidak cocok: {counts}")
        results.append({"check": "source_missing_values_and_duplicates", "status": "pass", "counts": counts})
        controls = mart_controls(conn)

    quiet_load(source)
    with contextlib.redirect_stdout(io.StringIO()):
        verify(source)
    report = {"verified_at": datetime.now(timezone.utc).isoformat(),
              "checks": results, "controls": controls, "fingerprint": before}
    Path("outputs/validation_booking.json").write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    print(json.dumps(report, indent=2, default=str))


if __name__ == "__main__":
    main()
