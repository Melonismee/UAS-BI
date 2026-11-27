"""Ingestion raw dan parser sumber eksternal NHG."""

import csv
<<<<<<< HEAD
=======
import hashlib
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
import io
import json
import logging
import math
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
<<<<<<< HEAD
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from src.raw_storage import archive_raw, read_raw

=======
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
VERSION = "1.0.0"
START = date(2015, 7, 1)
END = date(2017, 8, 31)
LOCATIONS = {"Algarve": (37.0179, -7.9308), "Lisboa": (38.7223, -9.1393)}
WEATHER_COLUMNS = ["location_name", "weather_date", "temp_max_c", "temp_min_c", "precipitation_mm",
                   "wind_speed_max_kmh", "latitude", "longitude"]
HOLIDAY_COLUMNS = ["holiday_date", "country_code", "holiday_name", "local_name", "is_global",
                   "is_fixed", "holiday_types", "source_year"]
DAILY_FIELDS = {"temp_max_c": "temperature_2m_max", "temp_min_c": "temperature_2m_min",
                "precipitation_mm": "precipitation_sum", "wind_speed_max_kmh": "wind_speed_10m_max"}
<<<<<<< HEAD
CSV_SOURCES = (("weather", "open_meteo_weather.csv", WEATHER_COLUMNS),
               ("holidays", "nager_date_holidays_pt.csv", HOLIDAY_COLUMNS))
INE_SOURCES = ((2015, "ET2015_b.zip"), (2016, "ET_2016.zip"), (2017, "ET_2017.zip"))
=======
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
LOG = logging.getLogger("nhg.external")


def persist_raw(source_name, filename, content, run_id, provenance):
<<<<<<< HEAD
    return archive_raw(source_name, filename, content, {
        "batch_id": str(run_id), "parser_version": VERSION, **provenance,
    })


def archive_external(source, path, run_id, file_format):
    return persist_raw(source, path.name, path.read_bytes(), run_id,
                       {"mode": "snapshot", "original_path": str(path), "format": file_format})


def read_external(manifest):
    return read_raw(manifest["raw_path"], manifest["sha256"], manifest["byte_size"])


def source_snapshot_id(manifest):
    return f'{manifest["source_name"]}_{manifest["sha256"]}'


def extracted_record(manifest, number, attributes):
    return source_snapshot_id(manifest), number, attributes
=======
    checksum = hashlib.sha256(content).hexdigest()
    folder = Path("data/raw") / source_name / checksum
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / filename
    if not path.exists():
        temporary = folder / f"{run_id}.part"
        temporary.write_bytes(content)
        temporary.replace(path)
    if hashlib.sha256(path.read_bytes()).hexdigest() != checksum:
        raise ValueError(f"Checksum raw berubah: {path}")
    manifest = {"source_name": source_name, "sha256": checksum, "byte_size": len(content),
                "raw_path": str(path), "batch_id": str(run_id), "parser_version": VERSION,
                "ingested_at": datetime.now(timezone.utc).isoformat(), **provenance}
    manifest_path = folder / "manifest.json"
    if not manifest_path.exists():
        manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    # Per-run metadata is also stored in the bundle, including reuse of an existing raw object.
    return manifest
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935


def fetch_json(url, run_id, source_name, filename, params=None, timeout=20, attempts=3):
    full_url = url + ("?" + urllib.parse.urlencode(params) if params else "")
    request = urllib.request.Request(full_url, headers={"User-Agent": "NHG-University-BI/1.0", "Accept": "application/json"})
    for attempt in range(1, attempts + 1):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                content = response.read()
                manifest = persist_raw(source_name, filename, content, run_id, {
                    "mode": "api", "endpoint": url, "parameters": params or {},
                    "resolved_url": response.url, "http_status": response.status,
                    "attempt": attempt, "content_type": response.headers.get("Content-Type"),
                })
<<<<<<< HEAD
            payload = json.loads(read_external(manifest))
=======
            payload = json.loads(content)
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
            if isinstance(payload, dict) and payload.get("error"):
                raise ValueError(f"API mengembalikan error: {payload}")
            return payload, manifest
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            LOG.warning("source=%s attempt=%s/%s error=%s", source_name, attempt, attempts, exc)
            if attempt == attempts:
                raise RuntimeError(f"API {source_name} gagal setelah {attempts} percobaan: {exc}") from exc
            time.sleep(min(2 ** (attempt - 1), 4))


<<<<<<< HEAD
def csv_records(manifest, expected):
    with io.StringIO(read_external(manifest).decode("utf-8-sig"), newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != expected:
            raise ValueError(f"Header {manifest['raw_path']} berbeda dari kontrak.")
        return [extracted_record(manifest, number, row) for number, row in enumerate(reader, 1)]


def snapshot_sources(folder, run_id, archived=None):
    manifests = []
    records = {}
    for source, filename, columns in CSV_SOURCES:
        manifest = archived[source] if archived is not None else archive_external(
            source, folder / filename, run_id, "CSV extracted by user")
        manifests.append(manifest)
        records[source] = csv_records(manifest, columns)
=======
def csv_records(path, expected):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != expected:
            raise ValueError(f"Header {path.name} berbeda dari kontrak.")
        return list(reader)


def snapshot_sources(folder, run_id):
    manifests = []
    records = {}
    for source, filename, columns in [
        ("weather", "open_meteo_weather.csv", WEATHER_COLUMNS),
        ("holidays", "nager_date_holidays_pt.csv", HOLIDAY_COLUMNS),
    ]:
        path = folder / filename
        manifest = persist_raw(source, filename, path.read_bytes(), run_id,
                               {"mode": "snapshot", "original_path": str(path), "format": "CSV extracted by user"})
        manifests.append(manifest)
        records[source] = csv_records(Path(manifest["raw_path"]), columns)
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
    return records, manifests


def api_sources(run_id, timeout=20, attempts=3, fetcher=fetch_json):
    records = {"weather": [], "holidays": []}
    manifests = []
    for location, (latitude, longitude) in LOCATIONS.items():
        params = {"latitude": latitude, "longitude": longitude, "start_date": str(START), "end_date": str(END),
                  "daily": ",".join(DAILY_FIELDS.values()), "timezone": "Europe/Lisbon", "models": "era5",
                  "temperature_unit": "celsius", "wind_speed_unit": "kmh", "precipitation_unit": "mm"}
        payload, manifest = fetcher("https://archive-api.open-meteo.com/v1/archive", run_id,
                                   "weather_api", f"{location}.json", params, timeout, attempts)
        manifests.append(manifest)
        daily = payload["daily"]
        units = payload["daily_units"]
        for field, expected_unit in [("temperature_2m_max", "°C"), ("temperature_2m_min", "°C"),
                                     ("precipitation_sum", "mm"), ("wind_speed_10m_max", "km/h")]:
            if units.get(field) != expected_unit:
                raise ValueError(f"Satuan API {field} tidak cocok: {units.get(field)}")
            if len(daily[field]) != len(daily["time"]):
                raise ValueError(f"Panjang seri cuaca berbeda: {field}")
        for i, day in enumerate(daily["time"]):
<<<<<<< HEAD
            records["weather"].append(extracted_record(manifest, i + 1, {"location_name": location, "weather_date": day,
                "latitude": latitude, "longitude": longitude,
                **{field: daily[api_field][i] for field, api_field in DAILY_FIELDS.items()}}))
=======
            records["weather"].append({"location_name": location, "weather_date": day,
                "latitude": latitude, "longitude": longitude,
                **{field: daily[api_field][i] for field, api_field in DAILY_FIELDS.items()}})
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
    for year in [2015, 2016, 2017]:
        payload, manifest = fetcher(f"https://date.nager.at/api/v3/PublicHolidays/{year}/PT", run_id,
                                   "holidays_api", f"PT_{year}.json", None, timeout, attempts)
        manifests.append(manifest)
        if not isinstance(payload, list) or not payload:
            raise ValueError(f"Kalender API {year} kosong atau format tidak sesuai.")
<<<<<<< HEAD
        for number, item in enumerate(payload, 1):
            records["holidays"].append(extracted_record(manifest, number, {"holiday_date": item["date"], "country_code": item["countryCode"],
                "holiday_name": item["name"], "local_name": item["localName"], "is_global": item["global"],
                "is_fixed": item.get("fixed"), "holiday_types": item["types"], "source_year": year,
                "subdivision_codes": item.get("counties")}))
    return records, manifests


def parse_ine(folder, run_id, archived=None):
    records, manifests = [], []
    for year, filename in INE_SOURCES:
        source = f"ine_{year}"
        manifest = archived[source] if archived is not None else archive_external(
            source, folder / filename, run_id, "INE ZIP/CSV")
        manifests.append(manifest)
        with zipfile.ZipFile(io.BytesIO(read_external(manifest))) as archive:
=======
        for item in payload:
            records["holidays"].append({"holiday_date": item["date"], "country_code": item["countryCode"],
                "holiday_name": item["name"], "local_name": item["localName"], "is_global": item["global"],
                "is_fixed": item.get("fixed"), "holiday_types": item["types"], "source_year": year,
                "subdivision_codes": item.get("counties")})
    return records, manifests


def parse_ine(folder, run_id):
    records, manifests = [], []
    for year, filename in [(2015, "ET2015_b.zip"), (2016, "ET_2016.zip"), (2017, "ET_2017.zip")]:
        path = folder / filename
        manifest = persist_raw(f"ine_{year}", filename, path.read_bytes(), run_id,
                               {"mode": "snapshot", "original_path": str(path), "format": "INE ZIP/CSV"})
        manifests.append(manifest)
        with zipfile.ZipFile(manifest["raw_path"]) as archive:
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
            if archive.testzip():
                raise ValueError(f"CRC arsip INE gagal: {filename}")
            targets = {"q31_5.csv": "guests", "q33_5.csv": "nights"} if year == 2015 else {
                "621.csv" if year == 2016 else "2.1.csv": None}
            found = set()
            for name in archive.namelist():
                basename = Path(name).name.lower()
                if basename not in targets:
                    continue
                found.add(basename)
                content = archive.read(name)
                try:
                    text = content.decode("utf-8-sig")
                except UnicodeDecodeError:
                    text = content.decode("cp1252")
                if "Unidade: 103" not in text and "Unidade: 10³" not in text:
                    raise ValueError(f"Satuan ribuan INE tidak ditemukan: {name}")
                rows = list(csv.reader(io.StringIO(text)))
                indicator = None
                in_hotelaria = False
                seen = set()
                for line, row in enumerate(rows, 1):
                    if not row:
                        continue
                    label = row[0].strip()
                    if year == 2015:
                        if label == "HOTELARIA":
                            in_hotelaria = True
                        if not (in_hotelaria and label == "TOTAL"):
                            continue
                        indicator = targets[basename]
                    else:
                        if label in ("Hóspedes", "Dormidas"):
                            indicator = {"Hóspedes": "guests", "Dormidas": "nights"}[label]
                            continue
                        if label != "Total da hotelaria" or indicator is None:
                            continue
                    if indicator in seen:
                        raise ValueError(f"Bagian INE ambigu: {name} {indicator}")
                    seen.add(indicator)
                    for month in range(7 if year == 2015 else 1, 9 if year == 2017 else 13):
                        value = Decimal("".join(row[month + 1].split()))
<<<<<<< HEAD
                        records.append(extracted_record(manifest, line, {"period_start": f"{year}-{month:02d}-01", "indicator": indicator,
=======
                        records.append({"period_start": f"{year}-{month:02d}-01", "indicator": indicator,
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
                            "value_thousands": str(value), "observation_value": str(value * 1000),
                            "region_code": "PT", "category": "Total da hotelaria", "source_archive": filename,
                            "source_table": name, "source_section": "HOTELARIA / TOTAL" if year == 2015 else
                                ("Hóspedes" if indicator == "guests" else "Dormidas") + " / " + label,
<<<<<<< HEAD
                            "source_row_number": line}))
=======
                            "source_row_number": line})
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
                    indicator = None
                    if year == 2015:
                        break
                expected_sections = {targets[basename]} if year == 2015 else {"guests", "nights"}
                if seen != expected_sections:
                    raise ValueError(f"Indikator INE kurang: {name} {seen}")
            if found != set(targets):
                raise ValueError(f"Tabel INE tidak lengkap: {filename}")
    return records, manifests


def boolean(value, nullable=False):
    if nullable and value is None:
        return None
    if value in (True, "True", "true"):
        return True
    if value in (False, "False", "false"):
        return False
    raise ValueError(f"Boolean tidak valid: {value}")


def validate_records(records):
    clean = {"weather": [], "holidays": [], "tourism": []}
    issues = []
    for source, rows in records.items():
        seen = set()
        for number, row in enumerate(rows, 1):
            try:
                item = dict(row)
                if source == "weather":
                    day = date.fromisoformat(str(item["weather_date"]))
                    location = item["location_name"]
                    expected_coords = LOCATIONS[location]
                    if not START <= day <= END:
                        raise ValueError("Cuaca di luar periode proyek")
                    for field in [*DAILY_FIELDS, "latitude", "longitude"]:
                        item[field] = float(item[field])
                        if not math.isfinite(item[field]):
                            raise ValueError(f"Angka tidak finite: {field}")
                    if item["temp_min_c"] > item["temp_max_c"] or item["precipitation_mm"] < 0 or item["wind_speed_max_kmh"] < 0:
                        raise ValueError("Rentang cuaca tidak valid")
                    if (item["latitude"], item["longitude"]) != expected_coords:
                        raise ValueError("Koordinat perwakilan berbeda dari kontrak")
                    key = (location, day)
                elif source == "holidays":
                    day = date.fromisoformat(str(item["holiday_date"]))
                    item["source_year"] = int(item["source_year"])
                    if item["country_code"] != "PT" or day.year != item["source_year"] or day.year not in [2015, 2016, 2017]:
                        raise ValueError("Negara atau tahun kalender tidak sesuai")
                    if not item["holiday_name"] or not item["local_name"]:
                        raise ValueError("Nama hari libur kosong")
                    item["is_global"] = boolean(item["is_global"])
                    item["is_fixed"] = boolean(item.get("is_fixed"), nullable=True)
                    types = item["holiday_types"]
                    item["holiday_types"] = types.split("|") if isinstance(types, str) else types
                    if not item["holiday_types"] or not set(item["holiday_types"]) <= {"Public","Bank","School","Authorities","Optional","Observance"}:
                        raise ValueError("Jenis libur tidak dikenali")
                    item["subdivision_codes"] = item.get("subdivision_codes")
                    item["quality_flags"] = ["replacement_character_in_name"] if "\ufffd" in (item["local_name"] + item["holiday_name"]) else []
                    key = (day, item["holiday_name"], item["is_global"], tuple(item["holiday_types"]),
                           tuple(item["subdivision_codes"] or []))
                else:
                    period = date.fromisoformat(item["period_start"])
                    if period.day != 1 or not START.replace(day=1) <= period <= END.replace(day=1):
                        raise ValueError("Periode INE di luar kontrak")
                    if item["indicator"] not in ("guests", "nights"):
                        raise ValueError("Indikator INE tidak valid")
                    value = Decimal(item["value_thousands"])
                    if not value.is_finite() or value < 0 or Decimal(item["observation_value"]) != value * 1000:
                        raise ValueError("Nilai atau pengali INE tidak sesuai")
                    key = (period, item["indicator"])
                if key in seen:
                    raise ValueError("Kunci observasi eksternal duplikat")
                seen.add(key)
                clean[source].append(item)
            except (ValueError, TypeError, KeyError, ArithmeticError) as exc:
                issues.append((source, number, str(exc), row))
        if source == "weather":
            expected = {(location, START + timedelta(days=i)) for location in LOCATIONS
                        for i in range((END - START).days + 1)}
            if seen != expected:
                issues.append((source, 0, f"Cakupan lokasi-tanggal tidak lengkap: {len(seen)}/{len(expected)}", {}))
        if source == "holidays" and {r["source_year"] for r in clean[source]} != {2015, 2016, 2017}:
            issues.append((source, 0, "Kalender 2015-2017 tidak lengkap", {}))
        if source == "tourism" and len(seen) != 52:
            issues.append((source, 0, f"Seri INE tidak lengkap: {len(seen)}/52", {}))
    return clean, issues
