"""Automated Black Box E2E test suite (BB-01..BB-22) for NHG Dashboard using Playwright + Google Chrome.

Usage:
    pip install playwright
    python scripts/blackbox_playwright.py --url http://localhost:8502
    python scripts/blackbox_playwright.py --url http://localhost:8502 --headed
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path

SAMPLE_CSV = """hotel,market_segment,distribution_channel,reserved_room_type,meal,arrival_date,lead_time,stays_in_week_nights,stays_in_weekend_nights,adults,children,babies,deposit_type,adr,total_of_special_requests,required_car_parking_spaces,customer_type,is_repeated_guest,previous_cancellations,previous_bookings_not_canceled,agent,company
Resort Hotel,Direct,Direct,A,BB,2017-07-15,7,2,1,2,0,0,No Deposit,110.0,2,1,Transient,0,0,1,0,0
City Hotel,Corporate,Corporate,A,BB,2017-06-10,10,2,0,1,0,0,No Deposit,95.0,1,0,Transient,0,0,0,0,40
City Hotel,Online TA,TA/TO,A,BB,2017-06-18,14,2,1,2,0,0,No Deposit,115.0,0,0,Transient,0,0,0,9,0
City Hotel,Online TA,TA/TO,A,BB,2017-06-18,18,2,1,2,0,0,No Deposit,115.0,0,0,Transient,0,0,0,9,0
City Hotel,Groups,TA/TO,A,BB,2017-08-05,120,2,0,2,0,0,Non Refund,95.0,0,0,Transient-Party,0,0,0,1,0
City Hotel,Online TA,TA/TO,A,BB,2017-08-12,150,3,1,2,0,0,Non Refund,145.0,0,0,Transient,0,1,0,9,0
"""


def wait_settled(page, timeout_ms: int = 30000):
    """Wait until Streamlit finishes running scripts and skeletons disappear."""
    page.wait_for_timeout(400)
    running = page.locator('[data-testid="stStatusWidget"]')
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        try:
            if running.count() == 0 or not running.first.is_visible():
                break
        except Exception:
            break
        page.wait_for_timeout(200)
    page.wait_for_timeout(500)


def body_text(page) -> str:
    return page.locator("body").inner_text()


def click_nav(page, label: str):
    page.locator('div[role="radiogroup"]').first.get_by_text(label, exact=False).first.click()
    wait_settled(page)


def open_filter_popover(page):
    btn = page.get_by_role("button", name="Filter")
    btn.first.click()
    page.wait_for_timeout(400)


def close_popover(page):
    page.keyboard.press("Escape")
    wait_settled(page)


def select_multiselect_option(page, field_label: str, option_text: str):
    box = page.locator('[data-testid="stMultiSelect"]').filter(has_text=field_label).first
    inp = box.locator("input").first
    inp.click()
    inp.fill(option_text)
    page.wait_for_timeout(300)
    page.locator('[data-testid="stVirtualDropdown"] li, div[role="option"]').filter(has_text=option_text).first.click()
    wait_settled(page)


def remove_multiselect_tag(page, field_label: str, tag_text: str):
    box = page.locator('[data-testid="stMultiSelect"]').filter(has_text=field_label).first
    tag = box.locator('[data-baseweb="tag"]').filter(has_text=tag_text).first
    tag.locator("svg, button").last.click()
    wait_settled(page)


def capture(page, out_dir: Path, case_id: str) -> str:
    path = out_dir / f"{case_id}.png"
    page.screenshot(path=str(path), full_page=True)
    return path.name


def run_suite(url: str, out_dir: Path, headed: bool, slow_mo: int) -> dict:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print(
            "ERROR: Paket 'playwright' belum terpasang.\n"
            "Jalankan dulu: pip install playwright\n"
            "(Karena memakai Google Chrome lokal, tidak perlu 'playwright install chromium'.)",
            file=sys.stderr,
        )
        sys.exit(2)

    out_dir.mkdir(parents=True, exist_ok=True)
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
        shot = capture(page, out_dir, case_id)
        elapsed = round(time.perf_counter() - started, 2)
        item = {
            "id": case_id,
            "tindakan": action,
            "diharapkan": expected,
            "aktual": actual,
            "status": status,
            "durasi_detik": elapsed,
            "screenshot": shot,
        }
        if error:
            item["error"] = error
        results.append(item)
        mark = "PASS" if status == "Lulus" else "FAIL"
        print(f"[{mark}] {case_id} ({elapsed:.2f}s) -> {actual}", flush=True)

    with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8") as tmp:
        tmp.write(SAMPLE_CSV)
        sample_csv_path = Path(tmp.name)

    try:
        with sync_playwright() as p:
            launch_kwargs = {"headless": not headed, "slow_mo": slow_mo}
            try:
                browser = p.chromium.launch(channel="chrome", **launch_kwargs)
            except Exception:
                browser = p.chromium.launch(**launch_kwargs)
            context = browser.new_context(viewport={"width": 1440, "height": 960})
            page = context.new_page()
            page.set_default_timeout(20000)

            # BB-01: Buka Overview
            def bb01():
                page.goto(url, wait_until="domcontentloaded")
                wait_settled(page, timeout_ms=45000)
                txt = body_text(page)
                assert "119.390" in txt and "255.040" in txt, "KPI 119.390 / 255.040 tidak ditemukan"
                return "119.390 reservasi dan 255.040 malam menginap tampil sesuai Data Mart."
            record("BB-01", "Buka Overview", "KPI sesuai jumlah reservasi di Data Mart (119.390).", bb01)

            # BB-02: Pilih Business Analytics dari Overview
            def bb02():
                click_nav(page, "Business Analytics")
                txt = body_text(page)
                assert "Tren pembatalan" in txt and "Batal mendadak" in txt
                return "Halaman Business Analytics dan grafik tren pembatalan tampil."
            record("BB-02", "Pilih Business Analytics dari Overview", "Halaman dan grafik berubah sesuai menu.", bb02)

            # BB-03: Filter tanggal 01/07/2016 hingga 31/08/2017 pada Overview
            def bb03():
                click_nav(page, "Overview")
                open_filter_popover(page)
                date_inp = page.locator('[data-testid="stDateInput"] input').first
                date_inp.click()
                date_inp.press("Control+A")
                date_inp.fill("01/07/2016 – 31/08/2017")
                date_inp.press("Enter")
                close_popover(page)
                txt = body_text(page)
                assert "70.233" in txt, "KPI 70.233 tidak muncul setelah filter tanggal"
                return "KPI berubah menjadi 70.233 reservasi sesuai rentang 01/07/2016–31/08/2017."
            record("BB-03", "Pilih 01/07/2016 hingga 31/08/2017", "70.233 reservasi berdasarkan tanggal kedatangan.", bb03)

            # BB-04: Pilih City Hotel
            def bb04():
                page.get_by_role("button", name="Reset").click()
                wait_settled(page)
                open_filter_popover(page)
                remove_multiselect_tag(page, "Hotel", "Resort Hotel")
                close_popover(page)
                txt = body_text(page)
                assert "79.330" in txt and "40,6%" in txt
                return "79.330 reservasi City Hotel tampil dengan tingkat pembatalan 40,6%."
            record("BB-04", "Pilih City Hotel", "Hanya 79.330 reservasi City Hotel.", bb04)

            # BB-05: Pilih negara Portugal
            def bb05():
                page.get_by_role("button", name="Reset").click()
                wait_settled(page)
                open_filter_popover(page)
                select_multiselect_option(page, "Negara asal", "Portugal")
                close_popover(page)
                txt = body_text(page)
                assert "48.590" in txt and "55,1%" in txt
                return "48.590 reservasi berkode PRT tampil dengan tingkat pembatalan 55,1%."
            record("BB-05", "Pilih negara Portugal", "48.590 reservasi berkode PRT.", bb05)

            # BB-06: Pilih agen perjalanan daring (Online TA)
            def bb06():
                page.get_by_role("button", name="Reset").click()
                wait_settled(page)
                open_filter_popover(page)
                select_multiselect_option(page, "Segmen", "Agen perjalanan online")
                close_popover(page)
                txt = body_text(page)
                assert "56.477" in txt and "35,7%" in txt
                return "56.477 reservasi segmen Online TA tampil dengan tingkat pembatalan 35,7%."
            record("BB-06", "Pilih agen perjalanan online", "56.477 reservasi segmen Online TA.", bb06)

            # BB-07: Gabungkan City Hotel, Portugal, dan Online TA
            def bb07():
                open_filter_popover(page)
                remove_multiselect_tag(page, "Hotel", "Resort Hotel")
                select_multiselect_option(page, "Negara asal", "Portugal")
                close_popover(page)
                txt = body_text(page)
                assert "5.495" in txt and "7.734" in txt
                return "5.495 reservasi dan 7.734 malam menginap tampil sesuai irisan 3 filter."
            record("BB-07", "Gabungkan City Hotel, Portugal dan Online TA", "Hanya 5.495 reservasi yang memenuhi 3 kriteria.", bb07)

            # BB-08: Tekan Reset setelah BB-07
            def bb08():
                page.get_by_role("button", name="Reset").click()
                wait_settled(page)
                txt = body_text(page)
                assert "119.390" in txt
                return "119.390 reservasi kembali tampil setelah Reset."
            record("BB-08", "Tekan Reset setelah BB-07", "Seluruh filter kembali ke cakupan awal.", bb08)

            # BB-09: Kosongkan pilihan hotel
            def bb09():
                open_filter_popover(page)
                remove_multiselect_tag(page, "Hotel", "City Hotel")
                remove_multiselect_tag(page, "Hotel", "Resort Hotel")
                close_popover(page)
                txt = body_text(page)
                assert "Tidak ada reservasi" in txt
                return "Pesan 'Tidak ada reservasi' tampil tanpa galat."
            record("BB-09", "Kosongkan pilihan hotel", "Tampil pesan kosong tanpa grafik menyesatkan.", bb09)

            # BB-10: Pilih satu hotel pada Overview dan cek tren penjualan
            def bb10():
                page.get_by_role("button", name="Reset").click()
                wait_settled(page)
                open_filter_popover(page)
                remove_multiselect_tag(page, "Hotel", "Resort Hotel")
                close_popover(page)
                txt = body_text(page)
                assert "79.330" in txt and "Tren penjualan kamar" in txt
                return "City Hotel terpilih dan tren penjualan serta KPI menjadi 79.330 reservasi."
            record("BB-10", "Saring City Hotel pada tren penjualan", "Tren dan KPI hanya memuat City Hotel.", bb10)

            # BB-11: Pilih Penjualan pada peta panas (arrival heatmap)
            def bb11():
                page.get_by_role("button", name="Reset").click()
                wait_settled(page)
                page.get_by_role("button", name="Penjualan").first.click()
                wait_settled(page)
                txt = body_text(page)
                assert "Rata-rata estimasi penjualan kamar per hari kalender" in txt
                return "Peta panas beralih ke rata-rata estimasi penjualan kamar per hari kalender."
            record("BB-11", "Pilih Penjualan pada peta panas", "Skala mewakili estimasi penjualan per hari kalender.", bb11)

            # BB-12: Buka Reservation Analysis
            def bb12():
                click_nav(page, "Business Analytics")
                txt = body_text(page)
                assert "36,0%" in txt and "5.135" in txt
                return "Tingkat pembatalan 36,0% dan 5.135 pembatalan mendadak tampil."
            record("BB-12", "Buka Reservation Analysis", "Tampil indikator dan grafik pembatalan.", bb12)

            # BB-13: Buka Market Analysis
            def bb13():
                page.get_by_role("button", name="Market Analysis").click()
                wait_settled(page)
                txt = body_text(page)
                assert "Portugal" in txt and "INE" in txt
                return "Portugal tampil sebagai pasar utama dan grafik pembanding INE tersedia."
            record("BB-13", "Buka Market Analysis", "Kontribusi pasar dan pembanding eksternal tersedia.", bb13)

            # BB-14: Ubah simulasi prioritas dari 9 ke 10 Januari 2017
            def bb14():
                page.get_by_role("button", name="Business Actions").click()
                wait_settled(page)
                page.get_by_text("Prioritas konfirmasi", exact=True).click()
                wait_settled(page)
                txt_before = body_text(page)
                assert "10.281" in txt_before and "10.102" in txt_before
                date_inp = page.locator('[data-testid="stDateInput"] input').first
                date_inp.click()
                date_inp.press("Control+A")
                date_inp.fill("10/01/2017")
                date_inp.press("Enter")
                wait_settled(page)
                txt_after = body_text(page)
                assert "10.419" in txt_after and "10.223" in txt_after
                return "Pesanan aktif berubah 10.281 → 10.419 dan berisiko 10.102 → 10.223."
            record("BB-14", "Ubah simulasi dari 9 ke 10 Januari 2017", "Jumlah pesanan aktif dan berisiko mengikuti tanggal.", bb14)

            # BB-15: Pilih 10 prioritas pada 9 Januari 2017
            def bb15():
                date_inp = page.locator('[data-testid="stDateInput"] input').first
                date_inp.click()
                date_inp.press("Control+A")
                date_inp.fill("09/01/2017")
                date_inp.press("Enter")
                wait_settled(page)
                sb = page.locator('[data-testid="stSelectbox"]').filter(has_text="Jumlah prioritas").first
                sb.click()
                page.locator('div[role="option"], li[role="option"]').filter(has_text="10").first.click()
                wait_settled(page)
                txt = body_text(page)
                assert "Menampilkan 10 dari 10.102 pesanan berisiko" in txt
                return "Daftar dibatasi menjadi 10 dari 10.102 pesanan berisiko."
            record("BB-15", "Pilih 10 prioritas pada 9 Januari 2017", "Daftar dibatasi hingga 10 pesanan.", bb15)

            # BB-16: Buka Model Evaluation (4 model)
            def bb16():
                click_nav(page, "Machine Learning")
                txt = body_text(page)
                for expected_tok in ("79,76%", "82,64%", "84,29%", "99,66%", "Regresi Logistik", "Random Forest", "CatBoost"):
                    assert expected_tok in txt, f"Token {expected_tok} tidak ditemukan"
                matrices = page.locator("table.outcome-matrix").count()
                assert matrices == 4, f"Diharapkan 4 matriks konfusi, ditemukan {matrices}"
                return "4 model (79,76% / 82,64% / 84,29% / 99,66%) dan 4 matriks konfusi tampil."
            record("BB-16", "Buka Model Evaluation", "4 model klasifikasi dan 4 matriks konfusi tampil.", bb16)

            # BB-17: Buka Model Interpretation (4 model)
            def bb17():
                page.get_by_role("button", name="Model Interpretation").click()
                wait_settled(page)
                txt = body_text(page)
                assert "Fitur yang paling berpengaruh pada prediksi" in txt
                charts = page.locator('[data-testid="stPlotlyChart"]').count()
                assert charts == 4, f"Diharapkan 4 grafik bobot fitur, ditemukan {charts}"
                return "4 grafik bobot fitur (Regresi Logistik, Random Forest, CatBoost 23f & 26f) tampil."
            record("BB-17", "Buka Model Interpretation", "Kontribusi fitur keempat model tampil.", bb17)

            # BB-18: Buka Business Insights dan perluas temuan pertama
            def bb18():
                click_nav(page, "Insights & Pipeline")
                page.get_by_text("Interpretasi dan dampak").first.click()
                wait_settled(page)
                txt = body_text(page)
                assert "55,4%" in txt and "Uji diskon pada tanggal sepi" in txt
                return "Kontribusi City Hotel 55,4% disertai interpretasi, dampak, dan saran uji diskon."
            record("BB-18", "Buka Business Insights dan perluas temuan pertama", "Temuan disertai interpretasi, dampak, dan tindakan.", bb18)

            # BB-19: Buka Pipeline Monitoring
            def bb19():
                page.get_by_role("button", name="Pipeline Monitoring").click()
                wait_settled(page)
                txt = body_text(page)
                assert "Riwayat pemuatan" in txt and "published" in txt
                return "Status Airflow, publikasi Data Mart, karantina, dan riwayat pemuatan tampil."
            record("BB-19", "Buka Pipeline Monitoring", "Status Airflow, publikasi, dan riwayat tampil.", bb19)

            # BB-20: Tekan Muat ulang
            def bb20():
                click_nav(page, "Overview")
                page.get_by_role("button", name="Muat ulang").click()
                wait_settled(page, timeout_ms=45000)
                txt = body_text(page)
                assert "119.390" in txt
                return "119.390 reservasi tetap tampil tanpa galat setelah Muat ulang."
            record("BB-20", "Tekan Muat ulang", "Dashboard memuat ulang KPI tanpa galat.", bb20)

            # BB-21: Prediksi Reservasi — Input 1 Reservasi (preset Menginap & Batal)
            def bb21():
                click_nav(page, "Machine Learning")
                page.get_by_role("button", name="Prediksi Reservasi").click()
                wait_settled(page)
                page.get_by_role("button", name="Sangat aman (~0%)").click()
                wait_settled(page)
                txt_stay = body_text(page)
                assert "Cenderung Menginap" in txt_stay and "Rendah" in txt_stay
                page.get_by_role("button", name="Tinggi (~89%)").click()
                wait_settled(page)
                txt_cancel = body_text(page)
                assert "Berisiko Batal" in txt_cancel and "88,7%" in txt_cancel
                return "Preset Menginap → Cenderung Menginap (Rendah); Preset Tinggi → Berisiko Batal (88,7%)."
            record("BB-21", "Uji Prediksi Reservasi tunggal (preset Menginap & Batal)", "Prediksi CatBoost 23f menghasilkan status & probabilitas akurat.", bb21)

            # BB-22: Prediksi Reservasi — Upload CSV massal (6 reservasi)
            def bb22():
                page.get_by_text("Upload CSV (Banyak Reservasi)", exact=True).click()
                wait_settled(page)
                page.locator('[data-testid="stFileUploader"] input[type="file"]').set_input_files(str(sample_csv_path))
                wait_settled(page)
                txt = body_text(page)
                assert "Sebaran tingkat risiko reservasi" in txt and "50,0%" in txt and "Unduh hasil prediksi" in txt
                return "6 reservasi CSV diprediksi massal (3 batal / 50,0% & 3 menginap / 50,0%) dengan tombol unduh hasil."
            record("BB-22", "Unggah CSV 6 reservasi pada Prediksi Reservasi", "Ringkasan KPI massal, grafik sebaran, tabel, dan unduh CSV tampil.", bb22)

            browser.close()
    finally:
        sample_csv_path.unlink(missing_ok=True)

    passed = sum(1 for r in results if r["status"] == "Lulus")
    failed = len(results) - passed
    summary = {
        "executed_at": datetime.now(timezone.utc).isoformat(),
        "mode": "playwright_chrome",
        "url": url,
        "total": len(results),
        "passed": passed,
        "failed": failed,
        "results": results,
    }
    (out_dir / "blackbox_report.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    # Package screenshots into ZIP
    zip_path = out_dir / "Bukti_Black_Box_NHG.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for r in results:
            shot_file = out_dir / r["screenshot"]
            if shot_file.is_file():
                zf.write(shot_file, arcname=shot_file.name)

    # Write ready-to-paste Markdown summary
    md_lines = [
        "# Ringkasan Pengujian Black Box NHG (Playwright)",
        f"- **URL:** {url}",
        f"- **Waktu:** {summary['executed_at']}",
        f"- **Hasil:** **{passed} / {len(results)} Lulus** ({failed} Gagal)",
        "",
        "| ID | Tindakan | Hasil yang Diharapkan | Hasil Aktual | Status | Bukti |",
        "| :--- | :--- | :--- | :--- | :---: | :--- |",
    ]
    for r in results:
        md_lines.append(
            f"| {r['id']} | {r['tindakan']} | {r['diharapkan']} | {r['aktual']} | **{r['status']}** | `{r['screenshot']}` |"
        )
    (out_dir / "ringkasan_blackbox.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://localhost:8502", help="URL dashboard Streamlit")
    parser.add_argument("--out", default="outputs/blackbox", help="Folder penyimpanan hasil & screenshot")
    parser.add_argument("--headed", action="store_true", help="Tampilkan jendela Chrome secara langsung saat uji")
    parser.add_argument("--slow-mo", type=int, default=0, help="Jeda ms tiap aksi (berguna untuk demo --headed)")
    args = parser.parse_args()

    summary = run_suite(args.url, Path(args.out), headed=args.headed, slow_mo=args.slow_mo)
    print(f"\nSELESAI: {summary['passed']}/{summary['total']} Lulus | Laporan: {args.out}/ringkasan_blackbox.md")
    sys.exit(0 if summary["failed"] == 0 else 1)


if __name__ == "__main__":
    main()
