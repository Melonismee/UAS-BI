"""Back up NHG and verify a restore in disposable, network-isolated containers."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import time


PROJECT = Path(__file__).resolve().parents[1]
BUCKET = "nhg-raw"
ACTIVE_RAW = """
SELECT coalesce(json_agg(s ORDER BY s.source_name), '[]'::json)
FROM (
    SELECT a.source_name, a.snapshot_id, b.raw_path, b.sha256, b.byte_size
    FROM audit.active_snapshot a JOIN audit.source_snapshot b USING (snapshot_id)
) s
"""


def docker(*args, capture=False, check=True, env=None):
    result = subprocess.run(["docker", *map(str, args)], cwd=PROJECT, check=check,
                            stdout=subprocess.PIPE if capture else None,
                            text=capture, encoding="utf-8" if capture else None, env=env)
    return result.stdout.strip() if capture else result.returncode


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def inventory(root):
    return {p.relative_to(root).as_posix(): digest(p) for p in sorted(root.rglob("*")) if p.is_file()}


def write_json(path, data):
    temporary = path.with_name(f".{path.name}.{secrets.token_hex(4)}.tmp")
    try:
        temporary.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def publish_backup_status(folder, manifest):
    output = PROJECT / "outputs"
    output.mkdir(exist_ok=True)
    write_json(output / "latest_disaster_backup.json", {
        "backup": folder.name,
        "created_at": manifest["created_at"],
        "raw_objects": len(manifest["objects_sha256"]),
    })


def make_backup(root):
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    token = secrets.token_hex(4)
    folder = root / f"nhg-{stamp}-{token}"
    pending = folder.with_suffix(".partial")
    pending.mkdir(parents=True)
    dump = f"/tmp/nhg-backup-{token}.dump"
    work = f"/tmp/nhg-backup-{token}"
    try:
        docker("compose", "exec", "-T", "postgres", "pg_dump", "-U", "nhg_admin",
               "-d", "nhg", "-Fc", "-f", dump)
        docker("compose", "cp", f"postgres:{dump}", pending / "nhg.dump")
        docker("compose", "exec", "-T", "minio", "sh", "-ec", """
            export MC_CONFIG_DIR="$1/config"
            mkdir -p "$1/raw"
            mc alias set local http://127.0.0.1:9000 "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" >/dev/null
            mc --quiet mirror local/nhg-raw "$1/raw"
        """, "backup", work)
        docker("compose", "cp", f"minio:{work}/raw", pending / "raw")
        objects = inventory(pending / "raw")
        if not objects:
            raise ValueError("Cadangan MinIO kosong.")
        manifest = {
            "created_at": datetime.now(timezone.utc).isoformat(), "database": "nhg", "bucket": BUCKET,
            "database_sha256": digest(pending / "nhg.dump"), "objects_sha256": objects,
        }
        write_json(pending / "manifest.json", manifest)
        pending.rename(folder)
        publish_backup_status(folder, manifest)
        return folder
    finally:
        docker("compose", "exec", "-T", "postgres", "rm", "-f", dump, check=False)
        docker("compose", "exec", "-T", "minio", "rm", "-rf", work, check=False)


def image_for(service):
    container = docker("compose", "ps", "-aq", service, capture=True)
    return docker("inspect", "--format", "{{.Config.Image}}", container, capture=True)


def wait_ready(*probe):
    for _ in range(40):
        if docker(*probe, check=False) == 0:
            return
        time.sleep(2)
    raise RuntimeError("Layanan uji belum siap.")


def verify_backup(folder):
    started = time.monotonic()
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    if digest(folder / "nhg.dump") != manifest["database_sha256"]:
        raise ValueError("Checksum cadangan PostgreSQL berbeda.")
    if inventory(folder / "raw") != manifest["objects_sha256"]:
        raise ValueError("Checksum atau daftar objek cadangan MinIO berbeda.")

    token = secrets.token_hex(5)
    db = f"nhg-dr-postgres-{token}"
    raw = f"nhg-dr-minio-{token}"
    containers = []
    try:
        pg_image, minio_image = image_for("postgres"), image_for("minio")
        docker("run", "--pull=never", "-d", "--network", "none", "--name", db,
               "-e", "POSTGRES_HOST_AUTH_METHOD=trust", "-e", "POSTGRES_USER=nhg_admin",
               "-e", "POSTGRES_DB=nhg", pg_image)
        containers.append(db)
        wait_ready("exec", db, "pg_isready", "-h", "127.0.0.1", "-q", "-U", "nhg_admin", "-d", "nhg")
        psql = ("exec", db, "psql", "-X", "-v", "ON_ERROR_STOP=1", "-U", "nhg_admin", "-d", "nhg", "-Atc")
        docker(*psql, "CREATE ROLE nhg_pipeline; CREATE ROLE nhg_reader;")
        docker("cp", folder / "nhg.dump", f"{db}:/tmp/nhg.dump")
        docker("exec", db, "pg_restore", "--single-transaction", "--exit-on-error",
               "-U", "nhg_admin", "-d", "nhg", "/tmp/nhg.dump")
        snapshots = json.loads(docker(*psql, ACTIVE_RAW, capture=True))
        count = int(docker(*psql, "SET ROLE nhg_reader; SELECT count(*) FROM mart.dashboard_booking;",
                           capture=True).splitlines()[-1])
        if count < 1 or {entry["source_name"] for entry in snapshots} != {"hotel", "external"}:
            raise ValueError("Mart kosong atau snapshot aktif tidak lengkap setelah restore.")

        docker("run", "--pull=never", "-d", "--network", "none", "--name", raw,
               "-e", "MINIO_ROOT_USER=nhg-restore", "-e", "MINIO_ROOT_PASSWORD",
               minio_image, "minio", "server", "/tmp/storage",
               env={**os.environ, "MINIO_ROOT_PASSWORD": secrets.token_hex(16)})
        containers.append(raw)
        wait_ready("exec", raw, "sh", "-ec", """
            mc alias set restored http://127.0.0.1:9000 "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" >/dev/null &&
            mc ls restored >/dev/null
        """)
        docker("cp", folder / "raw", f"{raw}:/tmp/raw")
        restored_inventory = docker("exec", raw, "sh", "-ec", """
            mc mb restored/nhg-raw >/dev/null
            mc --quiet mirror /tmp/raw restored/nhg-raw >&2
            mc --quiet mirror restored/nhg-raw /tmp/verified >&2
            cd /tmp/verified
            find . -type f -exec sha256sum {} +
        """, capture=True)
        objects = {line[66:].removeprefix("./"): line[:64] for line in restored_inventory.splitlines()}
        if objects != manifest["objects_sha256"]:
            raise ValueError("Isi bucket hasil restore berbeda dari cadangan.")
        for entry in snapshots:
            prefix = f"s3://{BUCKET}/"
            key = entry["raw_path"].removeprefix(prefix)
            if not entry["raw_path"].startswith(prefix) or objects.get(key) != entry["sha256"]:
                raise ValueError(f"Referensi snapshot aktif tidak cocok: {entry['source_name']}")
            if ((folder / "raw" / key).stat().st_size != entry["byte_size"]):
                raise ValueError(f"Ukuran objek snapshot aktif berbeda: {entry['source_name']}")
        report = {
            "status": "verified", "backup": folder.name, "verified_at": datetime.now(timezone.utc).isoformat(),
            "booking_rows": count, "raw_objects": len(objects), "active_snapshots": snapshots,
            "duration_seconds": round(time.monotonic() - started, 2),
        }
        write_json(folder / "restore-verification.json", report)
        write_json(PROJECT / "outputs" / "validation_disaster_recovery.json", report)
        return report
    finally:
        for container in containers:
            docker("rm", "-fv", container, check=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    backup = commands.add_parser("backup")
    backup.add_argument("--root", type=Path, default=PROJECT / "backups")
    verify = commands.add_parser("verify")
    verify.add_argument("folder", type=Path)
    args = parser.parse_args()
    if args.command == "backup":
        print(make_backup(args.root.resolve()))
    else:
        print(json.dumps(verify_backup(args.folder.resolve()), indent=2))


if __name__ == "__main__":
    main()
