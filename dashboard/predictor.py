"""Interactive single-booking and batch CSV cancellation prediction using CatBoost (23 features)."""

from datetime import date

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from dashboard import data, views as v

CATEGORY_CODES = {
    "hotel": {"Resort Hotel": 0, "City Hotel": 1},
    "meal": {"BB": 0, "FB": 1, "HB": 2, "SC": 3, "Undefined": 4},
    "market_segment": {
        "Direct": 0, "Corporate": 1, "Online TA": 2, "Offline TA/TO": 3,
        "Complementary": 4, "Groups": 5, "Undefined": 6, "Aviation": 7,
    },
    "distribution_channel": {"Direct": 0, "Corporate": 1, "TA/TO": 2, "Undefined": 3, "GDS": 4},
    "reserved_room_type": {"C": 0, "A": 1, "D": 2, "E": 3, "G": 4, "F": 5, "H": 6, "L": 7, "B": 8},
    "deposit_type": {"No Deposit": 0, "Refundable": 1, "Non Refund": 3},
    "customer_type": {"Transient": 0, "Contract": 1, "Transient-Party": 2, "Group": 3},
}

LOG_FEATURES = [
    "lead_time", "arrival_date_week_number", "arrival_date_day_of_month",
    "agent", "company", "adr",
]

COLUMN_ALIASES = {
    "hotel_name": "hotel",
    "market_segment_name": "market_segment",
    "distribution_channel_name": "distribution_channel",
}

DEFAULTS = {
    "hotel": "City Hotel",
    "meal": "BB",
    "market_segment": "Online TA",
    "distribution_channel": "TA/TO",
    "reserved_room_type": "A",
    "deposit_type": "No Deposit",
    "customer_type": "Transient",
    "lead_time": 30,
    "arrival_date_week_number": 28,
    "arrival_date_day_of_month": 15,
    "stays_in_weekend_nights": 1,
    "stays_in_week_nights": 2,
    "adults": 2,
    "children": 0,
    "babies": 0,
    "is_repeated_guest": 0,
    "previous_cancellations": 0,
    "previous_bookings_not_canceled": 0,
    "agent": 0,
    "company": 0,
    "adr": 100.0,
    "required_car_parking_spaces": 0,
    "total_of_special_requests": 0,
}

MEAL_LABELS = {
    "BB": "BB · Sarapan (Bed & Breakfast)",
    "HB": "HB · Half Board",
    "FB": "FB · Full Board",
    "SC": "SC · Tanpa paket makan",
    "Undefined": "Tidak tercatat",
}

DEPOSIT_LABELS = {
    "No Deposit": "Tanpa deposit (No Deposit)",
    "Non Refund": "Tidak dapat dikembalikan (Non Refund)",
    "Refundable": "Dapat dikembalikan (Refundable)",
}

PRESETS = {
    "stay_very_safe": {
        "hotel": "Resort Hotel",
        "market_segment": "Direct",
        "distribution_channel": "Direct",
        "reserved_room_type": "A",
        "meal": "BB",
        "arrival_date": date(2017, 7, 15),
        "lead_time": 7,
        "stays_in_week_nights": 2,
        "stays_in_weekend_nights": 1,
        "adults": 2,
        "children": 0,
        "babies": 0,
        "deposit_type": "No Deposit",
        "adr": 110.0,
        "total_of_special_requests": 2,
        "required_car_parking_spaces": 1,
        "customer_type": "Transient",
        "is_repeated_guest": 0,
        "previous_cancellations": 0,
        "previous_bookings_not_canceled": 1,
        "agent": 0,
        "company": 0,
    },
    "stay_safe": {
        "hotel": "City Hotel",
        "market_segment": "Corporate",
        "distribution_channel": "Corporate",
        "reserved_room_type": "A",
        "meal": "BB",
        "arrival_date": date(2017, 6, 10),
        "lead_time": 10,
        "stays_in_week_nights": 2,
        "stays_in_weekend_nights": 0,
        "adults": 1,
        "children": 0,
        "babies": 0,
        "deposit_type": "No Deposit",
        "adr": 95.0,
        "total_of_special_requests": 1,
        "required_car_parking_spaces": 0,
        "customer_type": "Transient",
        "is_repeated_guest": 0,
        "previous_cancellations": 0,
        "previous_bookings_not_canceled": 0,
        "agent": 0,
        "company": 40,
    },
    "stay_borderline": {
        "hotel": "City Hotel",
        "market_segment": "Online TA",
        "distribution_channel": "TA/TO",
        "reserved_room_type": "A",
        "meal": "BB",
        "arrival_date": date(2017, 6, 18),
        "lead_time": 14,
        "stays_in_week_nights": 2,
        "stays_in_weekend_nights": 1,
        "adults": 2,
        "children": 0,
        "babies": 0,
        "deposit_type": "No Deposit",
        "adr": 115.0,
        "total_of_special_requests": 0,
        "required_car_parking_spaces": 0,
        "customer_type": "Transient",
        "is_repeated_guest": 0,
        "previous_cancellations": 0,
        "previous_bookings_not_canceled": 0,
        "agent": 9,
        "company": 0,
    },
    "cancel_mid": {
        "hotel": "City Hotel",
        "market_segment": "Online TA",
        "distribution_channel": "TA/TO",
        "reserved_room_type": "A",
        "meal": "BB",
        "arrival_date": date(2017, 6, 18),
        "lead_time": 18,
        "stays_in_week_nights": 2,
        "stays_in_weekend_nights": 1,
        "adults": 2,
        "children": 0,
        "babies": 0,
        "deposit_type": "No Deposit",
        "adr": 115.0,
        "total_of_special_requests": 0,
        "required_car_parking_spaces": 0,
        "customer_type": "Transient",
        "is_repeated_guest": 0,
        "previous_cancellations": 0,
        "previous_bookings_not_canceled": 0,
        "agent": 9,
        "company": 0,
    },
    "cancel_high": {
        "hotel": "City Hotel",
        "market_segment": "Groups",
        "distribution_channel": "TA/TO",
        "reserved_room_type": "A",
        "meal": "BB",
        "arrival_date": date(2017, 8, 5),
        "lead_time": 120,
        "stays_in_week_nights": 2,
        "stays_in_weekend_nights": 0,
        "adults": 2,
        "children": 0,
        "babies": 0,
        "deposit_type": "Non Refund",
        "adr": 95.0,
        "total_of_special_requests": 0,
        "required_car_parking_spaces": 0,
        "customer_type": "Transient-Party",
        "is_repeated_guest": 0,
        "previous_cancellations": 0,
        "previous_bookings_not_canceled": 0,
        "agent": 1,
        "company": 0,
    },
    "cancel_very_high": {
        "hotel": "City Hotel",
        "market_segment": "Online TA",
        "distribution_channel": "TA/TO",
        "reserved_room_type": "A",
        "meal": "BB",
        "arrival_date": date(2017, 8, 12),
        "lead_time": 150,
        "stays_in_week_nights": 3,
        "stays_in_weekend_nights": 1,
        "adults": 2,
        "children": 0,
        "babies": 0,
        "deposit_type": "Non Refund",
        "adr": 145.0,
        "total_of_special_requests": 0,
        "required_car_parking_spaces": 0,
        "customer_type": "Transient",
        "is_repeated_guest": 0,
        "previous_cancellations": 1,
        "previous_bookings_not_canceled": 0,
        "agent": 9,
        "company": 0,
    },
}

RISK_COLORS = {"Rendah": v.RESORT, "Sedang": v.CITY, "Tinggi": v.LILAC}


@st.cache_resource(show_spinner="Memuat model CatBoost…")
def load_catboost_model(model_path: str):
    from catboost import CatBoostClassifier

    model = CatBoostClassifier()
    model.load_model(model_path)
    return model


def risk_level(probability: float) -> str:
    if probability < 0.30:
        return "Rendah"
    if probability < 0.60:
        return "Sedang"
    return "Tinggi"


def prepare_features(raw: pd.DataFrame, feature_order: list[str], adr_log_mean: float):
    """Transform raw booking attributes to match src/ml_kaggle_nitesh_replica.py (23 features)."""
    df = raw.copy()
    df.columns = [str(col).strip() for col in df.columns]
    for alias, canonical in COLUMN_ALIASES.items():
        if alias in df.columns and canonical not in df.columns:
            df[canonical] = df[alias]

    if "arrival_date" in df.columns:
        parsed_dates = pd.to_datetime(df["arrival_date"], errors="coerce")
        if "arrival_date_week_number" not in df.columns:
            df["arrival_date_week_number"] = parsed_dates.dt.isocalendar().week.astype("Float64")
        if "arrival_date_day_of_month" not in df.columns:
            df["arrival_date_day_of_month"] = parsed_dates.dt.day.astype("Float64")

    missing_columns = []
    for col in feature_order:
        if col not in df.columns:
            df[col] = DEFAULTS[col]
            missing_columns.append(col)

    unknown_categories = {}
    encoded = pd.DataFrame(index=df.index)
    for col in feature_order:
        if col in CATEGORY_CODES:
            codes = CATEGORY_CODES[col]
            fallback_label = "Undefined" if "Undefined" in codes else DEFAULTS[col]
            fallback_code = codes[fallback_label]
            raw_values = df[col].fillna(fallback_label).astype(str).str.strip()
            unmapped = sorted(set(raw_values.unique()) - set(codes))
            if unmapped:
                unknown_categories[col] = unmapped
            encoded[col] = raw_values.map(codes).fillna(fallback_code).astype(float)
        else:
            numeric = pd.to_numeric(df[col], errors="coerce").fillna(0.0).astype(float)
            if col in LOG_FEATURES:
                with np.errstate(invalid="ignore", divide="ignore"):
                    transformed = np.log(numeric + 1.0)
                fill_value = adr_log_mean if col == "adr" else 0.0
                transformed = transformed.replace([np.inf, -np.inf], np.nan).fillna(fill_value)
                encoded[col] = transformed
            else:
                encoded[col] = numeric

    return encoded[feature_order], missing_columns, unknown_categories


def predict_batch(raw: pd.DataFrame, model, feature_order: list[str], adr_log_mean: float, threshold: float = 0.50):
    X, missing_columns, unknown_categories = prepare_features(raw, feature_order, adr_log_mean)
    probabilities = model.predict_proba(X)[:, 1]
    result = raw.copy()
    result["probabilitas_batal"] = probabilities
    result["prediksi"] = np.where(probabilities >= threshold, "Berisiko Batal", "Cenderung Menginap")
    result["tingkat_risiko"] = [risk_level(float(p)) for p in probabilities]
    return result, missing_columns, unknown_categories


def sample_template_frame() -> pd.DataFrame:
    rows = [
        {**PRESETS[key], "arrival_date": PRESETS[key]["arrival_date"].isoformat()}
        for key in (
            "stay_very_safe", "stay_safe", "stay_borderline",
            "cancel_mid", "cancel_high", "cancel_very_high",
        )
    ]
    return pd.DataFrame(rows)


def predict_single_record(record: dict, model, features: list[str], adr_log_mean: float, threshold: float) -> dict:
    arrival_date = record["arrival_date"]
    row = pd.DataFrame([{
        "hotel": record["hotel"],
        "meal": record["meal"],
        "market_segment": record["market_segment"],
        "distribution_channel": record["distribution_channel"],
        "reserved_room_type": record["reserved_room_type"],
        "deposit_type": record["deposit_type"],
        "customer_type": record["customer_type"],
        "lead_time": record["lead_time"],
        "arrival_date_week_number": int(arrival_date.isocalendar().week),
        "arrival_date_day_of_month": int(arrival_date.day),
        "stays_in_weekend_nights": record["stays_in_weekend_nights"],
        "stays_in_week_nights": record["stays_in_week_nights"],
        "adults": record["adults"],
        "children": record["children"],
        "babies": record["babies"],
        "is_repeated_guest": record["is_repeated_guest"],
        "previous_cancellations": record["previous_cancellations"],
        "previous_bookings_not_canceled": record["previous_bookings_not_canceled"],
        "agent": record["agent"],
        "company": record["company"],
        "adr": record["adr"],
        "required_car_parking_spaces": record["required_car_parking_spaces"],
        "total_of_special_requests": record["total_of_special_requests"],
    }])
    predicted, _, _ = predict_batch(row, model, features, adr_log_mean, threshold=threshold)
    return {
        "probability": float(predicted["probabilitas_batal"].iloc[0]),
        "prediction": str(predicted["prediksi"].iloc[0]),
        "level": str(predicted["tingkat_risiko"].iloc[0]),
        "threshold": float(threshold),
        "lead_time": int(record["lead_time"]),
        "hotel": record["hotel"],
        "total_nights": int(record["stays_in_week_nights"] + record["stays_in_weekend_nights"]),
    }


def apply_preset(name: str, model, features: list[str], adr_log_mean: float):
    preset = PRESETS[name]
    for field, value in preset.items():
        st.session_state[f"pred_{field}"] = value
    threshold = float(st.session_state.get("pred_single_threshold", 0.50))
    st.session_state["last_single_prediction"] = predict_single_record(
        preset, model, features, adr_log_mean, threshold
    )


def init_form_defaults():
    for field, value in PRESETS["stay_borderline"].items():
        st.session_state.setdefault(f"pred_{field}", value)


def plot_probability_bar(probability: float, threshold: float):
    level = risk_level(probability)
    fig = go.Figure()
    fig.add_trace(go.Bar(
        x=[probability * 100],
        y=["Risiko batal"],
        orientation="h",
        marker_color=RISK_COLORS[level],
        text=[f"{v.number(probability * 100, 1)}%"],
        textposition="outside",
        cliponaxis=False,
        hovertemplate="Probabilitas batal: %{x:.1f}%<extra></extra>",
    ))
    fig.add_vline(
        x=threshold * 100,
        line_dash="dash",
        line_color="#E0DEEB",
        annotation_text=f"Ambang {v.number(threshold * 100, 0)}%",
        annotation_position="top right",
    )
    fig.update_xaxes(range=[0, 112], ticksuffix="%", title="")
    fig.update_yaxes(title="")
    v.plot(fig, "single_prediction_prob_bar", height=125)


def recommendation_for_risk(level: str, lead_time: int) -> str:
    if level == "Tinggi":
        return (
            "Prioritaskan konfirmasi lebih awal (misalnya H-7 atau lebih cepat). "
            "Verifikasi komitmen tamu dan siapkan alokasi kanal penawaran ulang jika batal."
        )
    if level == "Sedang":
        extra = " karena jeda pemesanan cukup panjang (>30 hari)" if lead_time > 30 else ""
        return (
            f"Kirim pengingat jadwal otomatis menjelang kedatangan{extra}. "
            "Pantau perubahan pesanan sebelum memasuki jendela H-7."
        )
    return "Risiko batal relatif rendah. Reservasi dapat diproses mengikuti alur standar operasional."


def show_single_prediction(model, features: list[str], adr_log_mean: float):
    init_form_defaults()
    stay_col, cancel_col = st.columns(2)
    with stay_col.container(border=True, key="preset_group_stay"):
        st.caption("Isi cepat · Diprediksi Menginap (otomatis hitung prediksi)")
        with st.container(horizontal=True, gap="small"):
            st.button(
                "Sangat aman (~0%)",
                key="preset_stay_very_safe",
                on_click=apply_preset,
                args=("stay_very_safe", model, features, adr_log_mean),
            )
            st.button(
                "Aman (~8%)",
                key="preset_stay_safe",
                on_click=apply_preset,
                args=("stay_safe", model, features, adr_log_mean),
            )
            st.button(
                "Dekat ambang (~43%)",
                key="preset_stay_borderline",
                on_click=apply_preset,
                args=("stay_borderline", model, features, adr_log_mean),
            )
    with cancel_col.container(border=True, key="preset_group_cancel"):
        st.caption("Isi cepat · Diprediksi Batal (otomatis hitung prediksi)")
        with st.container(horizontal=True, gap="small"):
            st.button(
                "Sedang-tinggi (~59%)",
                key="preset_cancel_mid",
                on_click=apply_preset,
                args=("cancel_mid", model, features, adr_log_mean),
            )
            st.button(
                "Tinggi (~89%)",
                key="preset_cancel_high",
                on_click=apply_preset,
                args=("cancel_high", model, features, adr_log_mean),
            )
            st.button(
                "Sangat tinggi (~100%)",
                key="preset_cancel_very_high",
                on_click=apply_preset,
                args=("cancel_very_high", model, features, adr_log_mean),
            )

    with st.form("single_prediction_form"):
        col1, col2, col3 = st.columns(3)
        with col1:
            st.markdown("**Profil reservasi**")
            hotel = st.selectbox("Hotel", ["City Hotel", "Resort Hotel"], key="pred_hotel")
            market_segment = st.selectbox(
                "Segmen pasar",
                ["Online TA", "Offline TA/TO", "Direct", "Groups", "Corporate", "Complementary", "Aviation", "Undefined"],
                format_func=v.segment_name,
                key="pred_market_segment",
            )
            distribution_channel = st.selectbox(
                "Kanal pemesanan",
                ["TA/TO", "Direct", "Corporate", "GDS", "Undefined"],
                format_func=v.channel_name,
                key="pred_distribution_channel",
            )
            reserved_room_type = st.selectbox(
                "Tipe kamar",
                ["A", "B", "C", "D", "E", "F", "G", "H", "L"],
                key="pred_reserved_room_type",
            )
            meal = st.selectbox(
                "Paket makan",
                ["BB", "HB", "FB", "SC", "Undefined"],
                format_func=lambda code: MEAL_LABELS.get(code, code),
                key="pred_meal",
            )

        with col2:
            st.markdown("**Jadwal & tamu**")
            arrival_date = st.date_input("Tanggal kedatangan", format="DD/MM/YYYY", key="pred_arrival_date")
            lead_time = st.number_input("Jarak pemesanan / lead time (hari)", min_value=0, max_value=750, step=1, key="pred_lead_time")
            c_week, c_wknd = st.columns(2)
            stays_in_week_nights = c_week.number_input("Malam hari kerja", min_value=0, max_value=50, step=1, key="pred_stays_in_week_nights")
            stays_in_weekend_nights = c_wknd.number_input("Malam akhir pekan", min_value=0, max_value=20, step=1, key="pred_stays_in_weekend_nights")
            c_ad, c_ch, c_bb = st.columns(3)
            adults = c_ad.number_input("Dewasa", min_value=0, max_value=20, step=1, key="pred_adults")
            children = c_ch.number_input("Anak", min_value=0, max_value=10, step=1, key="pred_children")
            babies = c_bb.number_input("Bayi", min_value=0, max_value=10, step=1, key="pred_babies")

        with col3:
            st.markdown("**Tarif & komitmen**")
            deposit_type = st.selectbox(
                "Jenis deposit",
                ["No Deposit", "Non Refund", "Refundable"],
                format_func=lambda code: DEPOSIT_LABELS.get(code, code),
                key="pred_deposit_type",
            )
            adr = st.number_input("Tarif per malam (ADR)", min_value=0.0, max_value=5000.0, step=5.0, key="pred_adr")
            total_of_special_requests = st.number_input("Jumlah permintaan khusus", min_value=0, max_value=10, step=1, key="pred_total_of_special_requests")
            required_car_parking_spaces = st.number_input("Kebutuhan parkir mobil", min_value=0, max_value=8, step=1, key="pred_required_car_parking_spaces")

        with st.expander("Detail tambahan (opsional — sudah terisi default)"):
            e1, e2, e3 = st.columns(3)
            customer_type = e1.selectbox(
                "Tipe pelanggan",
                ["Transient", "Transient-Party", "Contract", "Group"],
                format_func=lambda code: v.CUSTOMERS.get(code, code),
                key="pred_customer_type",
            )
            is_repeated_guest = e1.selectbox(
                "Tamu berulang",
                [0, 1],
                format_func=lambda val: "Ya" if val == 1 else "Tidak",
                key="pred_is_repeated_guest",
            )
            previous_cancellations = e2.number_input("Riwayat pembatalan sebelumnya", min_value=0, max_value=50, step=1, key="pred_previous_cancellations")
            previous_bookings_not_canceled = e2.number_input("Riwayat pesanan tidak batal", min_value=0, max_value=100, step=1, key="pred_previous_bookings_not_canceled")
            agent = e3.number_input("ID agen (0 jika tidak ada)", min_value=0, max_value=1000, step=1, key="pred_agent")
            company = e3.number_input("ID perusahaan (0 jika tidak ada)", min_value=0, max_value=1000, step=1, key="pred_company")
            threshold = st.slider(
                "Ambang klasifikasi batal",
                min_value=0.10,
                max_value=0.90,
                value=0.50,
                step=0.05,
                help="Standar evaluasi model adalah 0,50 (50%). Turunkan ambang jika ingin lebih sensitif menangkap risiko.",
                key="pred_single_threshold",
            )

        submitted = st.form_submit_button("Prediksi risiko pembatalan", type="primary")

    if submitted:
        if adults + children + babies == 0:
            st.warning("Jumlah tamu (dewasa + anak + bayi) harus minimal 1 orang.")
            return
        st.session_state["last_single_prediction"] = predict_single_record({
            "hotel": hotel,
            "meal": meal,
            "market_segment": market_segment,
            "distribution_channel": distribution_channel,
            "reserved_room_type": reserved_room_type,
            "deposit_type": deposit_type,
            "customer_type": customer_type,
            "arrival_date": arrival_date,
            "lead_time": lead_time,
            "stays_in_weekend_nights": stays_in_weekend_nights,
            "stays_in_week_nights": stays_in_week_nights,
            "adults": adults,
            "children": children,
            "babies": babies,
            "is_repeated_guest": is_repeated_guest,
            "previous_cancellations": previous_cancellations,
            "previous_bookings_not_canceled": previous_bookings_not_canceled,
            "agent": agent,
            "company": company,
            "adr": adr,
            "required_car_parking_spaces": required_car_parking_spaces,
            "total_of_special_requests": total_of_special_requests,
        }, model, features, adr_log_mean, threshold)

    result = st.session_state.get("last_single_prediction")
    if result:
        with st.container(border=True, key="panel_single_prediction_result"):
            st.subheader("Hasil prediksi reservasi")
            v.cards([
                ("Status prediksi", result["prediction"], f'Ambang {v.number(result["threshold"] * 100, 0)}%'),
                ("Probabilitas batal", f'{v.number(result["probability"] * 100, 1)}%', "Peluang batal / no-show"),
                ("Tingkat risiko", result["level"], f'{result["hotel"]} · {result["total_nights"]} malam'),
            ])
            plot_probability_bar(result["probability"], result["threshold"])
            st.markdown(f'**Saran tindakan**  {recommendation_for_risk(result["level"], result["lead_time"])}')


def show_batch_prediction(model, features: list[str], adr_log_mean: float):
    st.write(
        "Unggah file CSV berisi banyak data reservasi untuk menghitung skor risiko secara massal. "
        "Anda dapat memakai template di bawah atau file CSV dengan kolom standar dataset hotel."
    )
    template = sample_template_frame()
    left, right = st.columns([1.2, 1], vertical_alignment="bottom")
    with left:
        v.download(template, "Unduh template CSV (6 contoh)", "template_prediksi_reservasi.csv", "pred_template_csv")
    with right:
        threshold = st.slider(
            "Ambang klasifikasi batal",
            min_value=0.10,
            max_value=0.90,
            value=0.50,
            step=0.05,
            key="pred_batch_threshold",
        )

    uploaded = st.file_uploader("Unggah file CSV reservasi", type=["csv"], key="pred_csv_upload")
    if uploaded is None:
        st.info("Pilih file CSV untuk memulai prediksi massal, atau unduh template CSV di atas untuk mencoba.")
        return

    try:
        uploaded_df = pd.read_csv(uploaded)
    except Exception as exc:
        st.error(f"File CSV gagal dibaca ({type(exc).__name__}). Periksa pemisah koma dan format berkas.")
        return

    if uploaded_df.empty:
        st.warning("File CSV tidak berisi baris data.")
        return

    predicted, missing_cols, unknown_cats = predict_batch(
        uploaded_df, model, features, adr_log_mean, threshold=threshold
    )
    if missing_cols:
        st.caption(f'Kolom yang tidak ada di CSV diisi otomatis dengan nilai default: {", ".join(missing_cols)}.')
    if unknown_cats:
        details = "; ".join(f"{col}: {', '.join(vals[:5])}" for col, vals in unknown_cats.items())
        st.warning(f"Sebagian nilai kategori tidak dikenali dan dipetakan ke kategori default ({details}).")

    total = len(predicted)
    at_risk_count = int(predicted["prediksi"].eq("Berisiko Batal").sum())
    stay_count = total - at_risk_count
    avg_prob = float(predicted["probabilitas_batal"].mean())

    v.cards([
        ("Total reservasi", v.number(total), "Baris diproses dari CSV"),
        ("Diprediksi batal", v.number(at_risk_count), f'{v.number(100 * at_risk_count / total, 1)}% (ambang {v.number(threshold * 100, 0)}%)'),
        ("Cenderung menginap", v.number(stay_count), f'{v.number(100 * stay_count / total, 1)}% dari total'),
        ("Rata-rata risiko batal", f'{v.number(avg_prob * 100, 1)}%', "Skor probabilitas CatBoost"),
    ])

    dist = (
        predicted["tingkat_risiko"]
        .value_counts()
        .reindex(["Rendah", "Sedang", "Tinggi"], fill_value=0)
        .rename_axis("Tingkat risiko")
        .reset_index(name="Jumlah reservasi")
    )
    with st.container(border=True, key="panel_batch_distribution"):
        st.subheader("Sebaran tingkat risiko reservasi")
        fig = px.bar(
            dist,
            x="Tingkat risiko",
            y="Jumlah reservasi",
            color="Tingkat risiko",
            color_discrete_map=RISK_COLORS,
            text="Jumlah reservasi",
        )
        fig.update_traces(textposition="outside", hovertemplate="%{x}: %{y} reservasi<extra></extra>")
        fig.update_layout(showlegend=False)
        fig.update_yaxes(rangemode="tozero", range=[0, max(3, int(dist["Jumlah reservasi"].max()) * 1.18)])
        v.plot(fig, "batch_risk_distribution", height=240)

    with st.container(border=True, key="panel_batch_table"):
        st.subheader("Hasil prediksi per reservasi")
        only_risk = st.checkbox("Hanya tampilkan yang diprediksi Berisiko Batal", key="pred_batch_only_risk")
        view = predicted.sort_values("probabilitas_batal", ascending=False).copy()
        if only_risk:
            view = view.loc[view["prediksi"].eq("Berisiko Batal")]
        priority_cols = ["prediksi", "tingkat_risiko", "probabilitas_batal"]
        display_cols = priority_cols + [c for c in view.columns if c not in priority_cols]
        preview = view[display_cols].head(200)
        st.dataframe(
            preview,
            hide_index=True,
            width="stretch",
            key="batch_prediction_table",
            column_config={
                "prediksi": "Prediksi",
                "tingkat_risiko": "Risiko",
                "probabilitas_batal": st.column_config.ProgressColumn(
                    "Probabilitas batal", min_value=0.0, max_value=1.0, format="percent"
                ),
            },
        )
        if len(view) > len(preview):
            st.caption(f"Menampilkan {v.number(len(preview))} dari {v.number(len(view))} baris berisiko tertinggi. Unduh CSV untuk seluruh hasil.")
        v.download(
            view[display_cols],
            "Unduh hasil prediksi (.csv)",
            "hasil_prediksi_pembatalan_nhg.csv",
            "pred_batch_download",
        )


def show_prediction_simulator():
    report, model_path = data.kaggle_replica_model_artifact()
    if not report or not model_path:
        st.info(
            "Model CatBoost 23 fitur (.cbm) belum tersedia. "
            "Jalankan `python -m src.ml_kaggle_nitesh_replica --seed 42` untuk mengekspor model."
        )
        return

    entry = report["results"]["without_final_status_date"]
    features = entry["features"]
    adr_log_mean = float(report.get("adr_log_mean", 4.53))
    accuracy_pct = v.number(entry["accuracy"] * 100, 2)
    st.caption(
        f"CatBoost 23 fitur (tanpa tanggal status akhir · akurasi uji {accuracy_pct}%). "
        "Target mencakup pembatalan dan no-show. Simulasi ini hanya membaca model dan tidak mengubah Data Mart."
    )

    try:
        model = load_catboost_model(str(model_path))
    except ImportError:
        st.error("Pustaka CatBoost belum terpasang di layanan dashboard. Bangun ulang container dashboard terlebih dahulu.")
        return
    except Exception as exc:
        st.error(f"Model CatBoost gagal dimuat ({type(exc).__name__}).")
        return

    mode = st.radio(
        "Mode input",
        ["Input 1 Reservasi", "Upload CSV (Banyak Reservasi)"],
        horizontal=True,
        key="predict_mode",
        label_visibility="collapsed",
    )
    if mode == "Input 1 Reservasi":
        show_single_prediction(model, features, adr_log_mean)
    else:
        show_batch_prediction(model, features, adr_log_mean)
