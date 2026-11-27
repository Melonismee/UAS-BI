"""Pipeline snapshot reservasi NHG. Nomor baris dimulai dari 1 setelah header."""

import argparse
import hashlib
<<<<<<< HEAD
import io
import json
import logging
import math
=======
import json
import logging
import math
import shutil
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

<<<<<<< HEAD
from src.raw_storage import archive_raw, read_raw

=======
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
PARSER_VERSION = "1.0.0"
CANONICAL_SHA256 = "7c2ae42a7353905ea136e5c2287f17c92c5435826598bfbb8491c6f0c7b1fc06"
CANONICAL_COUNTS = {
    "reservations": 119390, "cancellations": 43017, "no_shows": 1207,
    "check_outs": 75166, "arrival_months": 26,
    "city_2016_late_cancellations": 2106, "city_2016_late_nights": 5884,
    "city_2016_online_ta_late_nights": 3969,
}
EXPECTED_COLUMNS = """hotel is_canceled lead_time arrival_date_year arrival_date_month
arrival_date_week_number arrival_date_day_of_month stays_in_weekend_nights
stays_in_week_nights adults children babies meal country market_segment
distribution_channel is_repeated_guest previous_cancellations
previous_bookings_not_canceled reserved_room_type assigned_room_type booking_changes
deposit_type agent company days_in_waiting_list customer_type adr
required_car_parking_spaces total_of_special_requests reservation_status
reservation_status_date""".split()
COUNT_COLUMNS = """is_canceled lead_time arrival_date_year arrival_date_week_number
arrival_date_day_of_month stays_in_weekend_nights stays_in_week_nights adults
children babies is_repeated_guest previous_cancellations previous_bookings_not_canceled
booking_changes days_in_waiting_list required_car_parking_spaces total_of_special_requests""".split()
MONTHS = {name: i for i, name in enumerate(
    "January February March April May June July August September October November December".split(), 1
)}
LOG = logging.getLogger("nhg.booking")


def connect():
    return psycopg.connect(autocommit=True, row_factory=psycopg.rows.dict_row)


def file_hash(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


<<<<<<< HEAD
def archive(source, run_id=None):
    return archive_raw("hotel", "hotel.csv", source.read_bytes(), {
        "source_path": str(source),
        "batch_id": str(run_id) if run_id is not None else None,
        "parser_version": PARSER_VERSION,
        "source_row_number": "1-based data record, excluding header",
    })


def archived_booking(manifest):
    return io.BytesIO(read_raw(manifest["raw_path"], manifest["sha256"], manifest["byte_size"]))


def read_booking(path):
    raw = pd.read_csv(path, dtype=str, keep_default_na=False)
    if list(raw.columns) != EXPECTED_COLUMNS or not isinstance(raw.index, pd.RangeIndex):
        raise ValueError("Struktur hotel.csv berubah: header harus tepat 32 kolom sesuai kontrak.")
    if raw.empty:
        raise ValueError("Sumber tidak memiliki reservasi.")
    return raw


def transform(raw):
=======
def archive(source):
    checksum = file_hash(source)
    folder = Path("data/raw/hotel") / checksum
    folder.mkdir(parents=True, exist_ok=True)
    raw_path = folder / "hotel.csv"
    if not raw_path.exists():
        temporary = folder / f"{uuid.uuid4()}.part"
        try:
            shutil.copyfile(source, temporary)
            if file_hash(temporary) != checksum:
                raise ValueError("Sumber berubah ketika disalin. Ulangi ingestion.")
            temporary.replace(raw_path)
        finally:
            temporary.unlink(missing_ok=True)
    if file_hash(raw_path) != checksum:
        raise ValueError("Checksum raw tidak cocok. Arsip perlu diperiksa.")
    manifest = {
        "source_name": "hotel", "source_path": str(source), "sha256": checksum,
        "byte_size": raw_path.stat().st_size, "raw_path": str(raw_path),
        "ingested_at": datetime.now(timezone.utc).isoformat(),
        "parser_version": PARSER_VERSION,
        "source_row_number": "1-based data record, excluding header",
    }
    manifest_path = folder / "manifest.json"
    if not manifest_path.exists():
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return raw_path, manifest


def transform(path):
    raw = pd.read_csv(path, dtype=str, keep_default_na=False)
    if list(raw.columns) != EXPECTED_COLUMNS:
        raise ValueError("Struktur hotel.csv berubah: header harus tepat 32 kolom sesuai kontrak.")
    if raw.empty:
        raise ValueError("Sumber tidak memiliki reservasi.")
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
    data = raw.replace({"": None, "NULL": None, "NA": None}).copy()
    errors = [[] for _ in range(len(data))]
    flags = [[] for _ in range(len(data))]

    def mark(mask, destination, reason):
        for index in data.index[mask.fillna(False)]:
            destination[index].append(reason)

    for column in COUNT_COLUMNS:
        converted = pd.to_numeric(data[column], errors="coerce")
        finite = converted.map(lambda value: pd.notna(value) and math.isfinite(value))
        invalid = ~finite | (converted < 0) | (converted % 1 != 0)
        if column == "children":
            invalid &= data[column].notna()
        mark(invalid, errors, f"invalid_{column}")
        data[column] = converted
    data["adr"] = pd.to_numeric(data.adr, errors="coerce")
    mark(~data.adr.map(lambda v: pd.notna(v) and math.isfinite(v)), errors, "invalid_adr")
    for column in ["hotel", "market_segment", "distribution_channel", "reserved_room_type", "assigned_room_type"]:
        mark(data[column].isna(), errors, f"missing_{column}")
    mark(~data.hotel.isin(["City Hotel", "Resort Hotel"]), errors, "unknown_hotel")
    mark(~data.reservation_status.isin(["Canceled", "No-Show", "Check-Out"]), errors, "invalid_status")
    mark(~data.is_canceled.isin([0, 1]), errors, "invalid_is_canceled")
    mark(~data.is_repeated_guest.isin([0, 1]), errors, "invalid_is_repeated_guest")
    expected_cancel = data.reservation_status.isin(["Canceled", "No-Show"]).astype(int)
    mark(data.is_canceled != expected_cancel, errors, "status_flag_mismatch")
    data["arrival_date"] = pd.to_datetime(pd.DataFrame({
        "year": data.arrival_date_year,
        "month": data.arrival_date_month.map(MONTHS),
        "day": data.arrival_date_day_of_month,
    }), errors="coerce")
    data["status_date"] = pd.to_datetime(data.reservation_status_date, format="%Y-%m-%d", errors="coerce")
    data["booking_date_estimated"] = data.arrival_date - pd.to_timedelta(data.lead_time.where(data.lead_time.between(0, 36500)), unit="D")
    for column in ["arrival_date", "status_date", "booking_date_estimated"]:
        mark(data[column].isna(), errors, f"invalid_{column}")
    data["total_nights"] = data.stays_in_week_nights + data.stays_in_weekend_nights
    data["cancellation_days_before_arrival"] = (data.arrival_date - data.status_date).dt.days.where(data.reservation_status == "Canceled")
    mark(data.children.isna(), flags, "children_missing")
    mark(data.country.isna(), flags, "guest_country_missing")
    mark(data.agent.isna(), flags, "agent_missing")
    mark(data.company.isna(), flags, "company_missing")
    mark(data.adr < 0, flags, "negative_adr")
    mark(data.adr > 1000, flags, "adr_above_review_threshold_1000")
    mark(data.total_nights == 0, flags, "zero_nights")
    mark((data.adults + data.children + data.babies) == 0, flags, "zero_guests")
    duplicates = raw.duplicated(keep="first")
    mark(duplicates, flags, "identical_source_row_preserved")
    mark(data.cancellation_days_before_arrival < 0, flags, "cancellation_after_arrival")
    data["errors"] = errors
    data["quality_flags"] = flags
    data["source_row_number"] = data.index + 1
    data["attributes"] = raw.to_dict(orient="records")
    good = data[data.errors.map(len) == 0].copy()
    bad = data[data.errors.map(len) != 0].copy()
    checks = [
        ("identical_source_rows_preserved", int(duplicates.sum()), "info"),
        ("quarantined_rows", len(bad), "error"),
    ]
    for name in sorted({flag for values in flags for flag in values}):
        checks.append((name, sum(name in values for values in flags), "warning"))
    return data, good, bad, checks


def copy_rows(conn, table, columns, records):
    statement = sql.SQL("COPY {} ({}) FROM STDIN").format(
        sql.Identifier(*table.split(".")), sql.SQL(", ").join(map(sql.Identifier, columns))
    )
    with conn.cursor().copy(statement) as stream:
        for record in records:
            stream.write_row(record)


<<<<<<< HEAD
def stage_booking(conn, snapshot, raw):
    with conn.transaction():
        conn.execute("DELETE FROM staging.booking WHERE snapshot_id = %s", (snapshot,))
        copy_rows(conn, "staging.booking", ["snapshot_id", "source_row_number", "attributes"],
                  ((snapshot, number, Jsonb(dict(zip(EXPECTED_COLUMNS, row))))
                   for number, row in enumerate(raw.itertuples(index=False, name=None), 1)))


def staged_booking(conn, snapshot):
    rows = conn.execute("""
        SELECT attributes FROM staging.booking WHERE snapshot_id=%s ORDER BY source_row_number
    """, (snapshot,))
    return pd.DataFrame.from_records((row["attributes"] for row in rows), columns=EXPECTED_COLUMNS)


def record_quality(conn, snapshot, run_id, bad, checks):
    with conn.transaction():
=======
def stage(conn, snapshot, run_id, all_rows, bad, checks):
    with conn.transaction():
        conn.execute("DELETE FROM staging.booking WHERE snapshot_id = %s", (snapshot,))
        copy_rows(conn, "staging.booking", ["snapshot_id", "source_row_number", "attributes"],
                  ((snapshot, int(r.source_row_number), Jsonb(r.attributes)) for r in all_rows.itertuples()))
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
        copy_rows(conn, "audit.quarantine_booking", ["run_id", "snapshot_id", "source_row_number", "reasons", "attributes"],
                  ((run_id, snapshot, int(r.source_row_number), r.errors, Jsonb(r.attributes)) for r in bad.itertuples()))
        copy_rows(conn, "audit.quality_result", ["run_id", "check_name", "issue_count", "severity"],
                  ((run_id, name, count, severity) for name, count, severity in checks))


def load_warehouse(conn, snapshot, good, fail_before_publish):
    with conn.transaction():
        conn.execute("DELETE FROM dwh.fact_booking WHERE snapshot_id = %s", (snapshot,))
        conn.execute("DELETE FROM curated.booking WHERE snapshot_id = %s", (snapshot,))
        copy_rows(conn, "curated.booking", [
            "snapshot_id", "source_row_number", "arrival_date", "booking_date_estimated", "status_date",
            "total_nights", "cancellation_days_before_arrival", "quality_flags", "attributes"
        ], ((snapshot, int(r.source_row_number), r.arrival_date.date(), r.booking_date_estimated.date(),
             r.status_date.date(), int(r.total_nights),
             None if pd.isna(r.cancellation_days_before_arrival) else int(r.cancellation_days_before_arrival),
             r.quality_flags, Jsonb(r.attributes)) for r in good.itertuples()))
        conn.execute("""
            INSERT INTO dwh.dim_date
            SELECT DISTINCT to_char(day, 'YYYYMMDD')::int, day::date,
                   extract(year from day)::int, extract(month from day)::int, extract(day from day)::int
            FROM curated.booking c CROSS JOIN LATERAL
                (VALUES (arrival_date), (booking_date_estimated), (status_date)) dates(day)
            WHERE snapshot_id = %s ON CONFLICT DO NOTHING
        """, (snapshot,))
        conn.execute("""
            INSERT INTO dwh.dim_hotel (hotel_name, representative_location)
            VALUES ('City Hotel', 'Lisboa'), ('Resort Hotel', 'Algarve/Faro')
            ON CONFLICT DO NOTHING
        """)
        for table, key, attribute in [
            ("dim_market_segment", "market_segment_name", "market_segment"),
            ("dim_distribution_channel", "distribution_channel_name", "distribution_channel"),
            ("dim_country", "guest_country_code", "country"),
        ]:
            conn.execute(sql.SQL("""
                INSERT INTO dwh.{} ({})
                SELECT DISTINCT coalesce(nullif(nullif(attributes ->> %s, ''), 'NULL'), 'Unknown')
                FROM curated.booking WHERE snapshot_id = %s ON CONFLICT DO NOTHING
            """).format(sql.Identifier(table), sql.Identifier(key)), (attribute, snapshot))
        conn.execute("""
            INSERT INTO dwh.dim_room_type (room_type_code)
            SELECT DISTINCT room FROM curated.booking c CROSS JOIN LATERAL
                (VALUES (attributes->>'reserved_room_type'), (attributes->>'assigned_room_type')) rooms(room)
            WHERE snapshot_id = %s ON CONFLICT DO NOTHING
        """, (snapshot,))
        conn.execute("""
            INSERT INTO dwh.fact_booking (
                snapshot_id, source_row_number, hotel_key, market_segment_key,
                distribution_channel_key, guest_country_key, reserved_room_type_key,
                assigned_room_type_key, arrival_date_key, booking_date_key, status_date_key,
                reservation_status, is_canceled_source, lead_time, total_nights, adults, children,
                babies, adr, cancellation_days_before_arrival, quality_flags, source_attributes
            )
            SELECT c.snapshot_id, c.source_row_number, h.hotel_key, s.market_segment_key,
                   ch.distribution_channel_key, co.country_key, r.room_type_key, ar.room_type_key,
                   to_char(c.arrival_date,'YYYYMMDD')::int,
                   to_char(c.booking_date_estimated,'YYYYMMDD')::int,
                   to_char(c.status_date,'YYYYMMDD')::int,
                   c.attributes->>'reservation_status', (c.attributes->>'is_canceled')::int = 1,
                   (c.attributes->>'lead_time')::int, c.total_nights,
                   (c.attributes->>'adults')::int,
                   nullif(nullif(nullif(c.attributes->>'children','NULL'),'NA'),'')::numeric::int,
                   (c.attributes->>'babies')::int, (c.attributes->>'adr')::numeric,
                   c.cancellation_days_before_arrival, c.quality_flags, c.attributes
            FROM curated.booking c
            JOIN dwh.dim_hotel h ON h.hotel_name = c.attributes->>'hotel'
            JOIN dwh.dim_market_segment s ON s.market_segment_name = c.attributes->>'market_segment'
            JOIN dwh.dim_distribution_channel ch ON ch.distribution_channel_name = c.attributes->>'distribution_channel'
            JOIN dwh.dim_country co ON co.guest_country_code = coalesce(nullif(nullif(c.attributes->>'country','NULL'),''),'Unknown')
            JOIN dwh.dim_room_type r ON r.room_type_code = c.attributes->>'reserved_room_type'
            JOIN dwh.dim_room_type ar ON ar.room_type_code = c.attributes->>'assigned_room_type'
            WHERE c.snapshot_id = %s
        """, (snapshot,))
        loaded = conn.execute("SELECT count(*) AS n FROM dwh.fact_booking WHERE snapshot_id = %s", (snapshot,)).fetchone()["n"]
        if loaded != len(good):
            raise ValueError(f"Rekonsiliasi load gagal: {loaded} != {len(good)}")
        if fail_before_publish:
            raise RuntimeError("Simulasi kegagalan sebelum publikasi. Transaksi di-rollback.")
        conn.execute("""
            INSERT INTO audit.active_snapshot (source_name, snapshot_id) VALUES ('hotel', %s)
            ON CONFLICT (source_name) DO UPDATE
            SET snapshot_id = excluded.snapshot_id, published_at = now()
        """, (snapshot,))


def mart_controls(conn):
    return conn.execute("""
        SELECT count(*) AS reservations,
               count(*) FILTER (WHERE is_cancellation) AS cancellations,
               count(*) FILTER (WHERE is_no_show) AS no_shows,
               count(*) FILTER (WHERE reservation_status = 'Check-Out') AS check_outs,
               min(arrival_date) AS arrival_min, max(arrival_date) AS arrival_max,
               count(DISTINCT date_trunc('month',arrival_date)) AS arrival_months,
               count(*) FILTER (WHERE hotel_name = 'City Hotel' AND extract(year FROM arrival_date)=2016
                               AND is_late_cancellation) AS city_2016_late_cancellations,
               coalesce(sum(total_nights) FILTER (WHERE hotel_name = 'City Hotel'
                        AND extract(year FROM arrival_date)=2016 AND is_late_cancellation),0) AS city_2016_late_nights,
               coalesce(sum(total_nights) FILTER (WHERE hotel_name = 'City Hotel'
                        AND extract(year FROM arrival_date)=2016 AND is_late_cancellation
                        AND market_segment_name = 'Online TA'),0) AS city_2016_online_ta_late_nights
        FROM mart.booking_detail
    """).fetchone()


def source_controls(good):
    canceled = good.reservation_status == "Canceled"
    late = canceled & good.cancellation_days_before_arrival.between(0, 7)
    city = (good.hotel == "City Hotel") & (good.arrival_date.dt.year == 2016)
    return {
        "reservations": len(good), "cancellations": int(canceled.sum()),
        "no_shows": int((good.reservation_status == "No-Show").sum()),
        "check_outs": int((good.reservation_status == "Check-Out").sum()),
        "arrival_min": good.arrival_date.min().date(), "arrival_max": good.arrival_date.max().date(),
        "arrival_months": int(good.arrival_date.dt.to_period("M").nunique()),
        "city_2016_late_cancellations": int((city & late).sum()),
        "city_2016_late_nights": int(good.loc[city & late, "total_nights"].sum()),
        "city_2016_online_ta_late_nights": int(good.loc[city & late & (good.market_segment == "Online TA"), "total_nights"].sum()),
    }


def write_report(report):
    Path("outputs").mkdir(exist_ok=True)
    serialized = json.dumps(report, indent=2, default=str)
    Path(f"outputs/run_{report['run_id']}.json").write_text(serialized, encoding="utf-8")
    Path("outputs/latest_run.json").write_text(serialized, encoding="utf-8")
    print(serialized)


<<<<<<< HEAD
def load(source, fail_before_publish=False, reprocess=False, *, archived=None):
=======
def load(source, fail_before_publish=False, reprocess=False):
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
    started = time.perf_counter()
    run_id = uuid.uuid4()
    report = {"run_id": str(run_id), "source": str(source), "parser_version": PARSER_VERSION}
    with connect() as conn:
        if not conn.execute("SELECT pg_try_advisory_lock(7492016) AS locked").fetchone()["locked"]:
            raise RuntimeError("Run hotel lain sedang berjalan. Coba kembali setelah selesai.")
        conn.execute("INSERT INTO audit.pipeline_run (run_id, source_name, status) VALUES (%s,'hotel','running')", (run_id,))
        try:
<<<<<<< HEAD
            manifest = archived if archived is not None else archive(source, run_id)
            snapshot = "hotel_" + manifest["sha256"]
            report["snapshot_id"] = snapshot
            report["raw_path"] = manifest["raw_path"]
            conn.execute("""
                INSERT INTO audit.source_snapshot (snapshot_id,source_name,sha256,byte_size,raw_path,parser_version)
                VALUES (%s,'hotel',%s,%s,%s,%s) ON CONFLICT (snapshot_id) DO UPDATE SET raw_path=excluded.raw_path
                WHERE excluded.raw_path LIKE 's3://%%' OR audit.source_snapshot.raw_path NOT LIKE 's3://%%'
            """, (snapshot, manifest["sha256"], manifest["byte_size"], manifest["raw_path"], PARSER_VERSION))
            conn.execute("UPDATE audit.pipeline_run SET snapshot_id=%s WHERE run_id=%s", (snapshot, run_id))
            active = conn.execute("SELECT snapshot_id FROM audit.active_snapshot WHERE source_name='hotel'").fetchone()
            if active and active["snapshot_id"] == snapshot and not fail_before_publish and not reprocess:
                controls = mart_controls(conn)
                staged_rows = conn.execute("SELECT count(*) AS n FROM staging.booking WHERE snapshot_id=%s",
                                           (snapshot,)).fetchone()["n"]
                row_count = controls["reservations"]
                if staged_rows < row_count:
                    raw = read_booking(archived_booking(manifest))
                    staged_rows = len(raw)
                    if staged_rows < row_count:
                        raise ValueError("Arsip raw berisi lebih sedikit reservasi daripada warehouse aktif.")
                    stage_booking(conn, snapshot, raw)
                report.update(status="no_op", controls=controls, staging_rows=staged_rows)
                conn.execute("""
                    UPDATE audit.pipeline_run SET input_rows=%s, accepted_rows=%s, quarantined_rows=%s WHERE run_id=%s
                """, (staged_rows, row_count, staged_rows - row_count, run_id))
            else:
                raw = read_booking(archived_booking(manifest))
                stage_booking(conn, snapshot, raw)
                staged = staged_booking(conn, snapshot)
                if len(staged) != len(raw):
                    raise ValueError("Jumlah reservasi staging berbeda dari arsip raw.")
                report["staging_rows"] = len(staged)
                del raw
                all_rows, good, bad, checks = transform(staged)
                record_quality(conn, snapshot, run_id, bad, checks)
=======
            raw_path, manifest = archive(source)
            snapshot = "hotel_" + manifest["sha256"]
            report["snapshot_id"] = snapshot
            conn.execute("""
                INSERT INTO audit.source_snapshot (snapshot_id,source_name,sha256,byte_size,raw_path,parser_version)
                VALUES (%s,'hotel',%s,%s,%s,%s) ON CONFLICT DO NOTHING
            """, (snapshot, manifest["sha256"], manifest["byte_size"], str(raw_path), PARSER_VERSION))
            conn.execute("UPDATE audit.pipeline_run SET snapshot_id=%s WHERE run_id=%s", (snapshot, run_id))
            active = conn.execute("SELECT snapshot_id FROM audit.active_snapshot WHERE source_name='hotel'").fetchone()
            if active and active["snapshot_id"] == snapshot and not fail_before_publish and not reprocess:
                report.update(status="no_op", controls=mart_controls(conn))
                row_count = report["controls"]["reservations"]
                conn.execute("""
                    UPDATE audit.pipeline_run SET input_rows=(SELECT count(*) FROM staging.booking WHERE snapshot_id=%s),
                    accepted_rows=%s, quarantined_rows=(SELECT count(*) FROM staging.booking WHERE snapshot_id=%s)-%s
                    WHERE run_id=%s
                """, (snapshot, row_count, snapshot, row_count, run_id))
            else:
                all_rows, good, bad, checks = transform(raw_path)
                stage(conn, snapshot, run_id, all_rows, bad, checks)
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
                conn.execute("UPDATE audit.pipeline_run SET input_rows=%s,accepted_rows=%s,quarantined_rows=%s WHERE run_id=%s",
                             (len(all_rows), len(good), len(bad), run_id))
                if len(good) == 0:
                    raise ValueError("Quality gate menolak publikasi: tidak ada baris valid.")
                # Reconcile inside the publishing transaction; any mismatch rolls back activation.
                with conn.transaction():
                    load_warehouse(conn, snapshot, good, fail_before_publish)
                    controls = mart_controls(conn)
                    expected = source_controls(good)
                    if controls != expected:
                        raise ValueError(f"Kontrol source/mart berbeda: {controls} != {expected}")
                    if manifest["sha256"] == CANONICAL_SHA256:
                        if any(controls[key] != value for key, value in CANONICAL_COUNTS.items()):
                            raise ValueError("Angka kontrol tetap sumber hotel asli tidak cocok.")
                    conn.execute("UPDATE audit.pipeline_run SET status='published',finished_at=now() WHERE run_id=%s", (run_id,))
                report.update(status="published", input_rows=len(all_rows), accepted_rows=len(good),
                              quarantined_rows=len(bad), controls=controls, quality_checks=checks)
            report["duration_seconds"] = round(time.perf_counter() - started, 3)
            conn.execute("UPDATE audit.pipeline_run SET status=%s,finished_at=now(),details=%s WHERE run_id=%s",
                         (report["status"], Jsonb(json.loads(json.dumps(report, default=str))), run_id))
            LOG.info("run=%s status=%s duration=%s", run_id, report["status"], report["duration_seconds"])
            write_report(report)
            return report
        except Exception as exc:
            report.update(status="failed", error=str(exc), duration_seconds=round(time.perf_counter()-started, 3))
            conn.execute("UPDATE audit.pipeline_run SET status='failed',finished_at=now(),details=%s WHERE run_id=%s",
                         (Jsonb(json.loads(json.dumps(report, default=str))), run_id))
            LOG.exception("run=%s gagal", run_id)
            write_report(report)
            raise


<<<<<<< HEAD
def verify(source, *, archived=None):
    _, good, bad, _ = transform(read_booking(archived_booking(archived) if archived is not None else source))
    checksum = archived["sha256"] if archived is not None else file_hash(source)
=======
def verify(source):
    _, good, bad, _ = transform(source)
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
    with connect() as conn:
        controls = mart_controls(conn)
        expected = source_controls(good)
        monthly = conn.execute("SELECT sum(reservations) AS n FROM mart.booking_monthly").fetchone()["n"]
        active = conn.execute("SELECT snapshot_id FROM audit.active_snapshot WHERE source_name='hotel'").fetchone()
<<<<<<< HEAD
        correct_snapshot = active and active["snapshot_id"] == "hotel_" + checksum
        if controls != expected or monthly != len(good) or not correct_snapshot:
            raise ValueError("Verifikasi source, mart, agregasi bulanan atau snapshot gagal.")
        if checksum == CANONICAL_SHA256:
=======
        correct_snapshot = active and active["snapshot_id"] == "hotel_" + file_hash(source)
        if controls != expected or monthly != len(good) or not correct_snapshot:
            raise ValueError("Verifikasi source, mart, agregasi bulanan atau snapshot gagal.")
        if file_hash(source) == CANONICAL_SHA256:
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
            if any(controls[key] != value for key, value in CANONICAL_COUNTS.items()):
                raise ValueError("Angka kontrol tetap sumber hotel asli tidak cocok.")
        print(json.dumps({"status": "verified", "controls": controls, "quarantined_rows": len(bad),
                          "monthly_total": monthly, "source_matches_active_snapshot": True}, indent=2, default=str))


def main():
    Path("logs").mkdir(exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.StreamHandler(), logging.FileHandler("logs/booking_pipeline.log")])
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["load", "verify"])
    parser.add_argument("--source", type=Path, default=Path("data/input/hotel.csv"))
    parser.add_argument("--fail-before-publish", action="store_true")
    parser.add_argument("--reprocess", action="store_true", help="Bangun ulang snapshot yang sama dengan parser saat ini.")
    args = parser.parse_args()
    if args.command == "load":
        load(args.source, args.fail_before_publish, args.reprocess)
    else:
        verify(args.source)


if __name__ == "__main__":
    main()
