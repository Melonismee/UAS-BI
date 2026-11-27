"""Publikasi atomik paket cuaca, kalender dan INE ke warehouse NHG."""

import argparse
import hashlib
import json
import logging
import time
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

from psycopg.types.json import Jsonb

from src.booking_pipeline import connect, copy_rows, mart_controls
from src.external_sources import (END, LOCATIONS, START, VERSION, api_sources,
<<<<<<< HEAD
                                  parse_ine, snapshot_sources, source_snapshot_id, validate_records)
from src.raw_storage import RawStorageError, read_raw, write_manifest, write_raw
=======
                                  parse_ine, snapshot_sources, validate_records)
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935

LOG = logging.getLogger("nhg.external")


def register_source(conn, manifest):
<<<<<<< HEAD
    identifier = source_snapshot_id(manifest)
    conn.execute("""
        INSERT INTO audit.source_snapshot(snapshot_id,source_name,sha256,byte_size,raw_path,parser_version)
        VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT (snapshot_id) DO UPDATE SET raw_path=excluded.raw_path
        WHERE excluded.raw_path LIKE 's3://%%' OR audit.source_snapshot.raw_path NOT LIKE 's3://%%'
=======
    identifier = manifest["source_name"] + "_" + manifest["sha256"]
    conn.execute("""
        INSERT INTO audit.source_snapshot(snapshot_id,source_name,sha256,byte_size,raw_path,parser_version)
        VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
    """, (identifier, manifest["source_name"], manifest["sha256"], manifest["byte_size"],
          manifest["raw_path"], VERSION))


def migrate_bundle_identity_files(conn):
    """Lengkapi identitas terhash untuk bundle yang dibuat saat migrasi awal."""
    rows = conn.execute("SELECT snapshot_id,sha256,raw_path FROM audit.source_snapshot WHERE source_name='external'").fetchall()
    for row in rows:
        old_path = Path(row["raw_path"])
        if old_path.name != "manifest.json":
            continue
        manifest = json.loads(old_path.read_text(encoding="utf-8"))
        identity = {key:manifest[key] for key in ["parser_version","mode","files"]}
        encoded = json.dumps(identity,sort_keys=True).encode()
        if hashlib.sha256(encoded).hexdigest() != row["sha256"]:
            raise ValueError("Identitas bundle lama gagal direkonsiliasi.")
        target = old_path.with_name("identity.json")
        target.write_bytes(encoded)
        conn.execute("UPDATE audit.source_snapshot SET raw_path=%s,byte_size=%s WHERE snapshot_id=%s",
                     (str(target),len(encoded),row["snapshot_id"]))


def bundle_manifest(conn, records, manifests, run_id, mode, fallback_error):
    identity = {"parser_version": VERSION, "mode": mode,
                "files": sorted((m["source_name"], m["sha256"]) for m in manifests)}
    encoded = json.dumps(identity, sort_keys=True).encode()
    checksum = hashlib.sha256(encoded).hexdigest()
    snapshot = "external_" + checksum
    manifest = {**identity, "snapshot_id": snapshot, "batch_id": str(run_id),
                "ingested_at": datetime.now(timezone.utc).isoformat(), "sources": manifests,
                "counts": {key: len(value) for key, value in records.items()},
                "calendar_coverage": ["2015-01-01", "2017-12-31"],
                "weather_model": "ERA5" if mode == "api" else "not supplied in user CSV",
                "weather_timezone": "Europe/Lisbon" if mode == "api" else "not supplied in user CSV",
                "fallback_error": fallback_error}
<<<<<<< HEAD
    prefix = f"external_bundles/{checksum}"
    identity_path = write_raw(f"{prefix}/identity.json", encoded)
    read_raw(identity_path, checksum, len(encoded))
    write_manifest(f"{prefix}/manifest.json", manifest)
=======
    path = Path("data/raw/external_bundles") / checksum
    path.mkdir(parents=True, exist_ok=True)
    target = path / "manifest.json"
    identity_path = path / "identity.json"
    identity_path.write_bytes(encoded)
    if not target.exists():
        target.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
    with conn.transaction():
        for source in manifests:
            register_source(conn, source)
        conn.execute("""
            INSERT INTO audit.source_snapshot(snapshot_id,source_name,sha256,byte_size,raw_path,parser_version)
            VALUES (%s,'external',%s,%s,%s,%s)
            ON CONFLICT(snapshot_id) DO UPDATE SET raw_path=excluded.raw_path,byte_size=excluded.byte_size
<<<<<<< HEAD
            WHERE excluded.raw_path LIKE 's3://%%' OR audit.source_snapshot.raw_path NOT LIKE 's3://%%'
        """, (snapshot, checksum, len(encoded), str(identity_path), VERSION))
        conn.execute("""
            INSERT INTO audit.external_bundle(snapshot_id,mode,manifest,calendar_start,calendar_end)
            VALUES (%s,%s,%s,'2015-01-01','2017-12-31') ON CONFLICT (snapshot_id) DO UPDATE SET manifest=excluded.manifest
            WHERE (SELECT raw_path FROM audit.source_snapshot WHERE snapshot_id=excluded.snapshot_id)=%s
        """, (snapshot, mode, Jsonb(manifest), identity_path))
=======
        """, (snapshot, checksum, len(encoded), str(identity_path), VERSION))
        conn.execute("""
            INSERT INTO audit.external_bundle(snapshot_id,mode,manifest,calendar_start,calendar_end)
            VALUES (%s,%s,%s,'2015-01-01','2017-12-31') ON CONFLICT DO NOTHING
        """, (snapshot, mode, Jsonb(manifest)))
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
        conn.execute("UPDATE audit.pipeline_run SET snapshot_id=%s WHERE run_id=%s", (snapshot,run_id))
    return snapshot, manifest


<<<<<<< HEAD
def stage_records(conn, snapshot, records):
    with conn.transaction():
        conn.execute("DELETE FROM staging.external_record WHERE snapshot_id=%s", (snapshot,))
        copy_rows(conn, "staging.external_record",
                  ["snapshot_id", "source_name", "source_row_number", "attributes", "raw_snapshot_id", "raw_record_number"],
                  ((snapshot, source, number, Jsonb(attributes), raw_snapshot, raw_number)
                   for source, rows in records.items()
                   for number, (raw_snapshot, raw_number, attributes) in enumerate(rows, 1)))


def staged_records(conn, snapshot):
    records = {"weather": [], "holidays": [], "tourism": []}
    for row in conn.execute("""
        SELECT source_name, attributes FROM staging.external_record
        WHERE snapshot_id=%s ORDER BY source_name, source_row_number
    """, (snapshot,)):
        records[row["source_name"]].append(row["attributes"])
    return records


def record_quality(conn, run_id, issues):
    with conn.transaction():
=======
def stage_records(conn, snapshot, run_id, records, issues):
    with conn.transaction():
        conn.execute("DELETE FROM staging.external_record WHERE snapshot_id=%s", (snapshot,))
        copy_rows(conn, "staging.external_record", ["snapshot_id","source_name","source_row_number","attributes"],
                  ((snapshot, source, i, Jsonb(row)) for source, rows in records.items() for i,row in enumerate(rows,1)))
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
        copy_rows(conn, "audit.quarantine_external", ["run_id","source_name","source_row_number","reason","attributes"],
                  ((run_id,source,number,reason,Jsonb(row)) for source,number,reason,row in issues))
        copy_rows(conn, "audit.quality_result", ["run_id","check_name","issue_count","severity"],
                  [(run_id,"external_validation_issues",len(issues),"error")])


def date_key(day):
    return int(str(day).replace("-", ""))


def load_facts(conn, snapshot, clean):
    for table in ["fact_weather_daily", "calendar_holiday", "fact_tourism"]:
        conn.execute(f"DELETE FROM dwh.{table} WHERE snapshot_id=%s", (snapshot,))
    conn.execute("DELETE FROM curated.external_record WHERE snapshot_id=%s", (snapshot,))
    copy_rows(conn, "curated.external_record", ["snapshot_id","source_name","source_row_number","attributes"],
              ((snapshot,source,i,Jsonb(row)) for source,rows in clean.items() for i,row in enumerate(rows,1)))
    days = {row["weather_date"] for row in clean["weather"]} | {row["holiday_date"] for row in clean["holidays"]}
    with conn.cursor() as cur:
        cur.executemany("INSERT INTO dwh.dim_date VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                        [(date_key(day),day,int(day[:4]),int(day[5:7]),int(day[8:10])) for day in sorted(days)])
        cur.executemany("""INSERT INTO dwh.dim_location(location_name,representative_latitude,representative_longitude)
                        VALUES (%s,%s,%s) ON CONFLICT DO NOTHING""",
                        [(location,*coords) for location,coords in LOCATIONS.items()])
        periods = sorted({row["period_start"] for row in clean["tourism"]})
        cur.executemany("INSERT INTO dwh.dim_period VALUES (%s,%s,'month') ON CONFLICT DO NOTHING",
                        [(int(day[:4]+day[5:7]),day) for day in periods])
        cur.executemany("INSERT INTO dwh.dim_tourism_indicator(indicator_code,indicator_name) VALUES (%s,%s) ON CONFLICT DO NOTHING",
                        [("guests","Hóspedes"),("nights","Dormidas")])
    locations = {row["location_name"]: row["location_key"] for row in conn.execute("SELECT * FROM dwh.dim_location")}
    indicators = {row["indicator_code"]: row["indicator_key"] for row in conn.execute("SELECT * FROM dwh.dim_tourism_indicator")}
    copy_rows(conn,"dwh.fact_weather_daily",["snapshot_id","location_key","date_key","temp_max_c","temp_min_c","precipitation_mm","wind_speed_max_kmh"],
              ((snapshot,locations[r["location_name"]],date_key(r["weather_date"]),r["temp_max_c"],r["temp_min_c"],
                r["precipitation_mm"],r["wind_speed_max_kmh"]) for r in clean["weather"]))
    copy_rows(conn,"dwh.calendar_holiday",["snapshot_id","holiday_number","date_key","country_code","holiday_name","local_name",
               "is_global","is_fixed","holiday_types","subdivision_codes","source_year","quality_flags"],
              ((snapshot,i,date_key(r["holiday_date"]),r["country_code"],r["holiday_name"],r["local_name"],r["is_global"],
                r["is_fixed"],r["holiday_types"],r["subdivision_codes"],r["source_year"],r["quality_flags"]) for i,r in enumerate(clean["holidays"],1)))
    copy_rows(conn,"dwh.fact_tourism",["snapshot_id","period_key","indicator_key","region_code","accommodation_category",
              "source_value_thousands","observation_value","source_archive","source_table","source_section","source_row_number"],
              ((snapshot,int(r["period_start"][:4]+r["period_start"][5:7]),indicators[r["indicator"]],r["region_code"],r["category"],
                Decimal(r["value_thousands"]),Decimal(r["observation_value"]),r["source_archive"],r["source_table"],
                r["source_section"],r["source_row_number"]) for r in clean["tourism"]))


def controls(conn):
    result = conn.execute("""
        SELECT count(*) AS reservations,count(DISTINCT booking_key) AS unique_reservations,
               count(*) FILTER (WHERE arrival_weather_available) AS arrival_weather_matches,
               count(*) FILTER (WHERE arrival_calendar_covered) AS arrival_calendar_matches,
               count(*) FILTER (WHERE is_cancellation AND NOT cancellation_day_weather_available) AS cancellations_without_weather,
               count(*) FILTER (WHERE is_late_cancellation AND hotel_name='City Hotel'
                               AND extract(year from arrival_date)=2016) AS city_2016_late_cancellations,
               sum(total_nights) FILTER (WHERE is_late_cancellation AND hotel_name='City Hotel'
                               AND extract(year from arrival_date)=2016) AS city_2016_late_nights
        FROM mart.booking_context
    """).fetchone()
    result.update(conn.execute("""
        SELECT (SELECT count(*) FROM mart.external_weather_daily) AS weather_rows,
               (SELECT count(*) FROM mart.external_holidays) AS holiday_rows,
               (SELECT count(*) FROM mart.tourism_monthly) AS tourism_values,
               (SELECT count(*) FROM mart.hotel_market_monthly) AS hotel_months,
               (SELECT sum(reservations) FROM mart.hotel_market_monthly) AS monthly_reservations
    """).fetchone())
    return result


def reconcile(conn, clean, before):
    result = controls(conn)
    expected = {"reservations":before["reservations"],"unique_reservations":before["reservations"],
                "arrival_weather_matches":before["reservations"],"arrival_calendar_matches":before["reservations"],
                "weather_rows":len(clean["weather"]),"holiday_rows":len(clean["holidays"]),"tourism_values":52,
                "monthly_reservations":before["reservations"],
                "city_2016_late_cancellations":before["city_2016_late_cancellations"],
                "city_2016_late_nights":before["city_2016_late_nights"]}
    for key,value in expected.items():
        if result[key] != value:
            raise ValueError(f"Rekonsiliasi eksternal gagal: {key} {result[key]} != {value}")
    if mart_controls(conn) != before:
        raise ValueError("Angka kontrol reservasi berubah.")
    return result


def save_report(report):
    Path("outputs").mkdir(exist_ok=True)
    text = json.dumps(report, indent=2, ensure_ascii=False, default=str)
    Path(f"outputs/external_run_{report['run_id']}.json").write_text(text,encoding="utf-8")
    Path("outputs/latest_external_run.json").write_text(text,encoding="utf-8")
    print(text)


def load(folder, mode="snapshot", allow_snapshot_fallback=False, timeout=20, attempts=3,
<<<<<<< HEAD
         fail_before_publish=False, reprocess=False, fetcher=None, *, archived=None):
=======
         fail_before_publish=False, reprocess=False, fetcher=None):
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
    start = time.perf_counter()
    run_id = uuid.uuid4()
    report = {"run_id":str(run_id),"requested_mode":mode,"parser_version":VERSION}
    with connect() as conn:
        if not conn.execute("SELECT pg_try_advisory_lock(7492016) AS locked").fetchone()["locked"]:
            raise RuntimeError("Pipeline NHG lain sedang berjalan.")
        with conn.transaction():
            conn.execute(Path("sql/002_external.sql").read_text(encoding="utf-8"))
            migrate_bundle_identity_files(conn)
        conn.execute("INSERT INTO audit.pipeline_run(run_id,source_name,status) VALUES (%s,'external','running')",(run_id,))
        try:
            before = mart_controls(conn)
            if not before["reservations"]:
                raise ValueError("Muat snapshot hotel terlebih dahulu.")
            actual_mode, fallback_error = mode, None
            if mode == "api":
                try:
                    kwargs = {"timeout":timeout,"attempts":attempts}
                    if fetcher is not None:
                        kwargs["fetcher"] = fetcher
                    records, manifests = api_sources(run_id,**kwargs)
<<<<<<< HEAD
                except RawStorageError:
                    raise
=======
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
                except Exception as exc:
                    if not allow_snapshot_fallback:
                        raise
                    fallback_error = str(exc)
                    actual_mode = "snapshot_fallback"
                    LOG.warning("run=%s explicit snapshot fallback: %s",run_id,exc)
<<<<<<< HEAD
                    records, manifests = snapshot_sources(folder,run_id,archived)
            else:
                records, manifests = snapshot_sources(folder,run_id,archived)
            records["tourism"], ine_manifests = parse_ine(folder,run_id,archived)
=======
                    records, manifests = snapshot_sources(folder,run_id)
            else:
                records, manifests = snapshot_sources(folder,run_id)
            records["tourism"], ine_manifests = parse_ine(folder,run_id)
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
            manifests.extend(ine_manifests)
            snapshot, manifest = bundle_manifest(conn,records,manifests,run_id,actual_mode,fallback_error)
            report.update(snapshot_id=snapshot,mode=actual_mode,fallback_error=fallback_error,
                          source_counts=manifest["counts"],source_manifests=manifests)
<<<<<<< HEAD
            stage_records(conn, snapshot, records)
            staged = staged_records(conn, snapshot)
            staging_counts = {source: len(rows) for source, rows in staged.items()}
            if staging_counts != manifest["counts"]:
                raise ValueError("Jumlah catatan staging berbeda dari arsip raw eksternal.")
            report["staging_rows"] = staging_counts
            clean, issues = validate_records(staged)
            record_quality(conn, run_id, issues)
=======
            clean, issues = validate_records(records)
            stage_records(conn,snapshot,run_id,records,issues)
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
            text_warnings = sum(bool(row["quality_flags"]) for row in clean["holidays"])
            conn.execute("INSERT INTO audit.quality_result VALUES (%s,'holiday_name_encoding_warnings',%s,'warning')",
                         (run_id,text_warnings))
            report["holiday_name_encoding_warnings"] = text_warnings
            total = sum(map(len,records.values()))
            conn.execute("UPDATE audit.pipeline_run SET input_rows=%s,accepted_rows=%s,quarantined_rows=%s WHERE run_id=%s",
                         (total,sum(map(len,clean.values())),sum(number>0 for _,number,_,_ in issues),run_id))
            if issues:
                raise ValueError(f"Quality gate eksternal menahan publikasi: {len(issues)} masalah. Lihat audit.quarantine_external.")
            active = conn.execute("SELECT snapshot_id FROM audit.active_snapshot WHERE source_name='external'").fetchone()
            if active and active["snapshot_id"] == snapshot and not reprocess and not fail_before_publish:
                result = reconcile(conn,clean,before)
                report.update(status="no_op",controls=result)
            else:
                with conn.transaction():
                    load_facts(conn,snapshot,clean)
                    if fail_before_publish:
                        raise RuntimeError("Simulasi kegagalan eksternal sebelum publikasi.")
                    conn.execute("""
                        INSERT INTO audit.active_snapshot(source_name,snapshot_id) VALUES ('external',%s)
                        ON CONFLICT(source_name) DO UPDATE SET snapshot_id=excluded.snapshot_id,published_at=now()
                    """,(snapshot,))
                    result = reconcile(conn,clean,before)
                    conn.execute("UPDATE audit.pipeline_run SET status='published',finished_at=now() WHERE run_id=%s",(run_id,))
                report.update(status="published",controls=result)
            report["duration_seconds"] = round(time.perf_counter()-start,3)
            conn.execute("UPDATE audit.pipeline_run SET status=%s,finished_at=now(),details=%s WHERE run_id=%s",
                         (report["status"],Jsonb(json.loads(json.dumps(report,default=str))),run_id))
            LOG.info("run=%s mode=%s status=%s",run_id,actual_mode,report["status"])
            save_report(report)
            return report
        except Exception as exc:
            report.update(status="failed",error=str(exc),duration_seconds=round(time.perf_counter()-start,3))
            conn.execute("UPDATE audit.pipeline_run SET status='failed',finished_at=now(),details=%s WHERE run_id=%s",
                         (Jsonb(json.loads(json.dumps(report,default=str))),run_id))
            LOG.exception("run=%s gagal",run_id)
            save_report(report)
            raise


def main():
    Path("logs").mkdir(exist_ok=True)
    logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.StreamHandler(),logging.FileHandler("logs/external_pipeline.log")])
    parser = argparse.ArgumentParser()
<<<<<<< HEAD
    parser.add_argument("--mode",choices=["snapshot","api"],default="api")
=======
    parser.add_argument("--mode",choices=["snapshot","api"],default="snapshot")
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
    parser.add_argument("--input",type=Path,default=Path("data/input/external"))
    parser.add_argument("--allow-snapshot-fallback",action="store_true")
    parser.add_argument("--timeout",type=int,default=20)
    parser.add_argument("--attempts",type=int,default=3)
    parser.add_argument("--fail-before-publish",action="store_true")
    parser.add_argument("--reprocess",action="store_true")
    args = parser.parse_args()
    if args.timeout < 1 or args.attempts not in range(1,6):
        parser.error("timeout minimal 1 detik; attempts antara 1 dan 5")
    load(args.input,args.mode,args.allow_snapshot_fallback,args.timeout,args.attempts,args.fail_before_publish,args.reprocess)


if __name__ == "__main__":
    main()
