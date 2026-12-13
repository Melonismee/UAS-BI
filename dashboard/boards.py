"""Management views backed by the current mart revision."""
from pathlib import Path
from collections import deque
import json

import pandas as pd
import plotly.express as px
import streamlit as st

from dashboard import data as db, views as v
from dashboard.views import number as n


def switch(options, key):
    return st.segmented_control("Bagian", options, default=options[0], key=key,
                                label_visibility="collapsed") or options[0]


def reservations(data):
    c = db.summary(data)
    v.cards([("Reservasi", n(len(data)), "Semua status"),
             ("Tingkat pembatalan", n(100*c["cancellation_rate"], 1)+"%", f'{n(c["cancellations"])} pesanan batal'),
             ("Batal mendadak", n(c["late_cancellations"]), "0–7 hari sebelum tiba"),
             ("Malam dilepas", n(c["late_released_nights"]), "Pembatalan mendadak")])
    frame = data.assign(Jeda=pd.cut(data.lead_time, [-1,7,30,90,180,float("inf")],
                                    labels=["0–7","8–30","31–90","91–180","181+"]),
                        Deposit=data.deposit_type.fillna("Tidak tercatat"),
                        Kanal=data.distribution_channel_name.map(v.channel_name))
    for i, (field, title) in enumerate([("arrival_month","Tren pembatalan"),("Jeda","Jarak pemesanan ke kedatangan (hari)"),
                                        ("Kanal","Pembatalan per kanal"),("Deposit","Pembatalan per jenis deposit")]):
        if i % 2 == 0:
            columns = st.columns(2)
        with columns[i%2].container(border=True, key="panel_rate_"+field):
            st.subheader(title)
            rates = v.financial(frame, [field, "hotel_name"])
            opts = dict(x=field, y="Tingkat batal", color="hotel_name", color_discrete_map=v.HOTELS,
                        labels={"hotel_name":"Hotel",field:""}, hover_data=["Batal","Reservasi"])
            fig = px.line(rates.sort_values(field), **opts) if not i else px.bar(rates, barmode="group", **opts)
            fig.update_yaxes(tickformat=".0%", rangemode="tozero")
            v.plot(fig, "rate_"+field, 265)
    st.caption("Persentase dihitung dari reservasi tiap kelompok. Arahkan kursor untuk memeriksa jumlah pesanan dan pembatalan.")
    with st.expander("Rincian reservasi"):
        details = data[["source_row_number","hotel_name","arrival_date","market_segment_name","total_nights","reservation_status"]].copy()
        details.columns = ["ID","Hotel","Tanggal tiba","Segmen","Malam","Status"]
        st.dataframe(details.head(100), hide_index=True, width="stretch")
        v.download(details,"Unduh seluruh hasil filter","reservasi.csv","reservation_export")


def insights(data):
    c = db.summary(data)
    stayed = data[data.reservation_status.eq("Check-Out")]
    st.caption("Temuan mengikuti filter reservasi. Hubungan antarvariabel belum membuktikan sebab akibat.")
    items = []
    sales = v.financial(data, ["hotel_name"]).sort_values("Nilai", ascending=False)
    total = sales.Nilai.sum()
    if total > 0:
        top = sales.iloc[0]
        items.append(("Penjualan kamar", f"{top.hotel_name} menyumbang {n(100*top.Nilai/total,1)}% dari estimasi penjualan {n(total)}.",
                      f'{n(top.Malam)} malam terealisasi dengan tarif tertimbang {n(top["ADR tertimbang"],2)}. Tarif dan volume menentukan nilai penjualan.',
                      "Diskon menyeluruh dapat menekan hasil pada tanggal dengan permintaan tinggi.",
                      "Uji diskon pada tanggal sepi dan bandingkan penjualan per malam dengan tanggal sejenis."))
    early = data.lead_time.gt(30)
    rates = data.groupby(early).is_cancellation.mean()
    if len(rates)==2:
        diff = 100*(rates[True]-rates[False])
        items.append(("Waktu pemesanan", f"Batal pada pemesanan lebih dari 30 hari sebelumnya mencapai {n(100*rates[True],1)}% dari {n(early.sum())} pesanan, dibanding {n(100*rates[False],1)}% pada 0–30 hari.",
                      f"Selisih {n(abs(diff),1)} poin persentase. Waktu tunggu yang panjang memberi lebih banyak kesempatan untuk mengubah rencana.",
                      "Perubahan rencana dapat mengurangi kepastian jumlah kamar yang terisi.",
                      "Uji pengingat H-7 pada pesanan aktif yang dibuat lebih dari 30 hari sebelumnya. Bandingkan pembatalan mendadak dengan kelompok kontrol."))
    late = data.loc[data.is_late_cancellation].groupby("hotel_name").total_nights.sum().sort_values(ascending=False)
    leader = (f"{late.index[0]} mencatat {n(late.iloc[0])} malam ({n(100*late.iloc[0]/late.sum(),1)}%)." if late.sum()>0 else "")
    items.append(("Kamar yang perlu ditawarkan ulang", f'{n(c["late_cancellations"])} dari {n(c["cancellations"])} pembatalan terjadi pada H-7 hingga hari kedatangan. {n(c["late_released_nights"])} malam dilepas. {leader}',
                  "Waktu untuk mencari pengganti paling lama satu minggu.",
                  "Malam yang dilepas berisiko tidak terjual kembali. Kerugian aktual belum diketahui.",
                  f"Periksa stok {late.index[0]}, tawarkan kembali kamar yang tersedia dan ukur persentase malam yang terjual ulang." if leader else "Pantau ketersediaan kamar setiap hari."))
    if not stayed.empty:
        mix = stayed.distribution_channel_name.value_counts()
        short = stayed.loc[stayed.lead_time.between(0,7),"distribution_channel_name"].value_counts()
        detail = ", ".join(f"{v.channel_name(k)} {n(count)}" for k,count in short.head(2).items())
        items.append(("Kontribusi kanal", f"{v.channel_name(mix.index[0])} menghasilkan {n(mix.iloc[0])} dari {n(len(stayed))} reservasi terealisasi. " + (f"Kanal teratas untuk jeda 0–7 hari: {detail}." if detail else "Tidak ada pemesanan dengan jeda 0–7 hari."),
                      f"Pangsa kanal teratas mencapai {n(100*mix.iloc[0]/len(stayed),1)}% dari seluruh reservasi terealisasi.",
                      "Komisi dapat mengurangi pendapatan bersih meskipun volume tinggi.",
                      "Uji penjualan ulang pada kanal yang tersedia. Bandingkan pendapatan bersih per malam setelah komisi."))
        days = stayed.arrival_date.dt.weekday.value_counts()
        name = ["Senin","Selasa","Rabu","Kamis","Jumat","Sabtu","Minggu"][days.index[0]]
        items.append(("Beban resepsionis", f"{name} mencatat {n(days.iloc[0])} kedatangan reservasi dari {n(len(stayed))} yang terealisasi.",
                      "Jumlah ini merupakan akumulasi periode terpilih dan dipengaruhi banyaknya hari tersebut dalam kalender.",
                      "Kedatangan yang berdekatan berpotensi menambah antrean.",
                      f"Periksa jadwal kedatangan per jam pada hari {name} dan waktu tunggu sebelum mengubah jadwal petugas."))
    for i,(title,finding,reason,impact,action) in enumerate(items,1):
        with st.container(border=True,key=f"panel_insight_{i}"):
            st.subheader(f"{i:02}  ·  {title}")
            st.write(finding)
            st.markdown(f"**Tindakan**  {action}")
            with st.expander("Interpretasi dan dampak"):
                st.markdown(f"**Interpretasi**  {reason}")
                st.markdown(f"**Dampak**  {impact}")


def monitor(current):
    quality, runs = db.quality_data(current["revision"])
    path = Path(__file__).resolve().parents[1]/"logs/airflow/nhg_events.jsonl"
    events = []
    try:
        with path.open(encoding="utf8") as file:
            for line in deque(file, maxlen=500):
                try:
                    row = json.loads(line)
                    if row.get("dag_id")=="nhg_pipeline":
                        events.append(row)
                except (ValueError, AttributeError):
                    continue
    except OSError:
        pass
    latest = events[-1] if events else {}
    last = runs.iloc[0] if not runs.empty else None
    v.cards([("Airflow",latest.get("dag_state") or "—","Status terakhir tercatat"),
             ("Data Mart",str(last.status) if last is not None else "—","Proses terakhir"),
             ("Karantina",n(last.quarantined_rows) if last is not None and pd.notna(last.quarantined_rows) else "—","Baris pada proses terakhir"),
             ("Pemeriksaan",n(len(quality)),"Snapshot aktif")])
    st.caption("MinIO  →  Staging  →  Validasi  →  Data Warehouse  →  Data Mart  →  Dashboard")
    if events:
        tasks = pd.DataFrame(events)
        tasks = tasks[tasks.run_id.eq(latest["run_id"])].copy()
        tasks["Waktu (WITA)"] = pd.to_datetime(tasks.timestamp,utc=True,errors="coerce").dt.tz_convert("Asia/Makassar").dt.strftime("%d/%m/%Y %H:%M:%S")
        with st.container(border=True,key="panel_tasks"):
            st.subheader("Eksekusi Airflow")
            st.caption(latest["run_id"])
            st.dataframe(tasks[["task_id","state","try_number","Waktu (WITA)"]].rename(columns={"task_id":"Tugas","state":"Status","try_number":"Percobaan"}),hide_index=True,width="stretch")
    else:
        st.info("Log Airflow belum tersedia. Riwayat pemuatan tetap dibaca dari PostgreSQL.")
    st.link_button("Buka Airflow","http://localhost:8080")
    st.subheader("Riwayat pemuatan")
    st.caption("Status no_op berarti tidak ada versi baru yang diterbitkan. Proses terakhir bisa berbeda dari snapshot yang digunakan dashboard.")
    if not runs.empty:
        history = runs.drop(columns="run_id").copy()
        history["Durasi (detik)"] = (pd.to_datetime(history.finished_at,utc=True)-pd.to_datetime(history.started_at,utc=True)).dt.total_seconds().round(1)
        st.dataframe(history,hide_index=True,width="stretch")
    with st.expander("Kualitas data dan sumber aktif"):
        st.dataframe(quality.drop(columns="run_id",errors="ignore"), hide_index=True,width="stretch")
        st.dataframe(pd.DataFrame(current["sources"])[["source_description","published_at","external_mode","snapshot_id"]],hide_index=True,width="stretch")
