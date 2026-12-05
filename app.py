"""Ranara Analytics — dashboard penelitian FP-Growth & Weighted Support."""
from __future__ import annotations

from io import BytesIO
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import fpgrowth_ws as ws

ROOT = Path(__file__).resolve().parent
DATA_CANDIDATES = [ROOT / "data_ranara_bersih.xlsx", ROOT / "data" / "data_ranara_bersih.xlsx"]
DATA_FILE = next((p for p in DATA_CANDIDATES if p.exists()), DATA_CANDIDATES[0])
SHEET_NAME = "Data_Harian"
BLUE = "#2a78d6"
ORANGE = "#eb6834"
GREEN = "#15966a"
SLATE = "#64748b"

st.set_page_config(
    page_title="Ranara Analytics",
    page_icon="☕",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown("""
<style>
    .block-container {padding-top: 1.7rem; padding-bottom: 2.5rem;}
    [data-testid="stMetric"] {background: rgba(42,120,214,.055); border: 1px solid rgba(42,120,214,.12); padding: 14px 16px; border-radius: 13px;}
    [data-testid="stSidebar"] {border-right: 1px solid rgba(128,128,128,.18);}
    .ranara-sub {color: #8793a2; font-size: .9rem; margin-top: -.6rem;}
</style>
""", unsafe_allow_html=True)


@st.cache_data(show_spinner="Membaca dataset Ranara...")
def load_data(path_string: str, modified: float) -> tuple[pd.DataFrame, dict]:
    """Load the repository Excel file. modified invalidates cache after replacement."""
    del modified
    book = pd.ExcelFile(path_string)
    if SHEET_NAME not in book.sheet_names:
        raise ValueError(f"Sheet '{SHEET_NAME}' tidak ditemukan. Sheet tersedia: {', '.join(book.sheet_names)}")
    raw = pd.read_excel(path_string, sheet_name=SHEET_NAME)
    if raw.empty or len(raw.columns) < 2:
        raise ValueError("Sheet Data_Harian kosong atau tidak memiliki kolom produk.")
    raw.columns = [str(c).strip() for c in raw.columns]
    date_col = next((c for c in raw.columns if c.casefold() in {"tanggal", "date", "tgl"}), raw.columns[0])
    raw[date_col] = pd.to_datetime(raw[date_col], errors="coerce")
    valid_dates = raw[date_col].notna()
    skipped_dates = int((~valid_dates).sum())
    raw = raw.loc[valid_dates].copy()
    product_cols = [c for c in raw.columns if c != date_col]
    for col in product_cols:
        raw[col] = pd.to_numeric(raw[col], errors="coerce").fillna(0)
        if (raw[col] < 0).any():
            raise ValueError(f"Kolom '{col}' memiliki jumlah negatif. Periksa dataset sebelum analisis.")
    data = raw.set_index(date_col)[product_cols].groupby(level=0).sum().sort_index()
    data = data.loc[:, data.sum(axis=0) > 0]
    if data.empty:
        raise ValueError("Tidak ada data penjualan positif pada sheet Data_Harian.")
    info = {
        "skipped_dates": skipped_dates,
        "duplicate_dates": int(raw[date_col].duplicated().sum()),
        "sheet_names": book.sheet_names,
        "source_name": Path(path_string).name,
    }
    return data.astype(float), info


def format_id(value: float, decimals: int = 0) -> str:
    return f"{value:,.{decimals}f}".replace(",", "#").replace(".", ",").replace("#", ".")


def style_fig(fig, height=360):
    fig.update_layout(
        height=height,
        margin=dict(l=10, r=12, t=42, b=10),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Inter, sans-serif"),
        legend=dict(orientation="h", y=1.12),
    )
    return fig


def chart(fig, height=360):
    st.plotly_chart(style_fig(fig, height), use_container_width=True)


def weighted_tree_table(tree: ws.FPTree) -> pd.DataFrame:
    rows = tree.node_rows()
    return pd.DataFrame(rows, columns=["Level", "Produk", "Bobot node", "Parent"])


def export_report(data, min_sup, min_conf, max_len, comparison, method_main, method_compare) -> bytes:
    output = BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        pd.DataFrame({"Parameter": ["Minimum Support", "Minimum Confidence", "Maksimum panjang itemset", "Metode utama", "Metode pembanding"],
                      "Nilai": [min_sup, min_conf, max_len, method_main, method_compare]}).to_excel(writer, sheet_name="Parameter", index=False)
        comparison["ringkasan"].to_excel(writer, sheet_name="Perbandingan", index=False)
        for key, result in comparison["hasil"].items():
            safe = {ws.BIASA: "FP_Biasa", ws.TOTAL_UNIT: "WS_Total_Unit", ws.BOBOT_ITEM: "WS_Bobot_Produk"}[key]
            result["itemset"].drop(columns=["_set"], errors="ignore").to_excel(writer, sheet_name=f"Itemset_{safe}"[:31], index=False)
            result["aturan"].to_excel(writer, sheet_name=f"Aturan_{safe}"[:31], index=False)
        data.assign(Total=data.sum(axis=1)).to_excel(writer, sheet_name="Data_Dianalisis")
    output.seek(0)
    return output.getvalue()


# ---------------------------------------------------------------------------
# Load fixed dataset from the project repository (no recurring file uploader).
# ---------------------------------------------------------------------------
if not DATA_FILE.exists():
    st.error("Dataset tidak ditemukan pada repository.")
    st.markdown("Pastikan file **`data_ranara_bersih.xlsx`** ikut diunggah ke GitHub bersama `app.py`.")
    st.stop()

try:
    data_all, info_data = load_data(str(DATA_FILE), DATA_FILE.stat().st_mtime)
except Exception as exc:
    st.error(f"Dataset gagal dibaca: {exc}")
    st.stop()

# Sidebar controls
st.sidebar.markdown("# ☕ Ranara Analytics")
st.sidebar.caption("Dashboard analisis penjualan harian")
st.sidebar.divider()
st.sidebar.subheader("Filter Pengamatan")
start_date, end_date = data_all.index.min().date(), data_all.index.max().date()
date_range = st.sidebar.date_input(
    "Rentang tanggal",
    value=(start_date, end_date),
    min_value=start_date,
    max_value=end_date,
    format="DD/MM/YYYY",
)
if not isinstance(date_range, (tuple, list)) or len(date_range) != 2:
    st.info("Pilih tanggal awal dan tanggal akhir untuk melanjutkan.")
    st.stop()
all_products = data_all.sum().sort_values(ascending=False).index.tolist()
selected_products = st.sidebar.multiselect("Produk yang dianalisis", all_products, default=all_products)
products = selected_products or all_products
mask = (data_all.index.date >= date_range[0]) & (data_all.index.date <= date_range[1])
data = data_all.loc[mask, products]
if data.empty:
    st.warning("Tidak ada data pada rentang tanggal yang dipilih.")
    st.stop()
if float(data.to_numpy().sum()) <= 0:
    st.warning("Tidak ada unit penjualan pada filter saat ini.")
    st.stop()

st.sidebar.divider()
st.sidebar.subheader("Parameter Eksperimen")
min_sup_pct = st.sidebar.slider("Minimum Support (%)", 1, 100, 10, 1)
min_conf_pct = st.sidebar.slider("Minimum Confidence (%)", 1, 100, 60, 1)
max_len_limit = max(2, min(8, len(products)))
max_len = st.sidebar.slider("Maksimum produk per kombinasi", 2, max_len_limit, min(5, max_len_limit), 1)
method_main = st.sidebar.selectbox("Metode utama", ws.METODE, index=1)
method_compare = st.sidebar.selectbox("Metode pembanding", ws.METODE, index=0)
min_sup, min_conf = min_sup_pct / 100.0, min_conf_pct / 100.0

# Main computation
with st.spinner("Menghitung pola penjualan dengan tiga metode..."):
    comparison = ws.bandingkan_tiga_metode(data, min_sup, min_conf, max_len)
main_result = comparison["hasil"][method_main]
compare_result = comparison["hasil"][method_compare]
hourly_total = data.sum(axis=1)
product_total = data.sum().sort_values(ascending=False)
bundling = ws.rekomendasi_bundling(main_result)
report_bytes = export_report(data, min_sup_pct, min_conf_pct, max_len, comparison, method_main, method_compare)

# Header
st.title("☕ Ranara Analytics")
st.markdown('<div class="ranara-sub">Dashboard analisis pola penjualan produk minuman</div>', unsafe_allow_html=True)
st.caption(
    f"Sumber data: **{DATA_FILE.name}** · Sheet: **{SHEET_NAME}** · "
    f"Periode: **{data.index.min():%d/%m/%Y} – {data.index.max():%d/%m/%Y}** · "
    f"{len(data):,} hari pengamatan"
)
st.info(
    "**Interpretasi data:** satu baris tanggal diperlakukan sebagai satu transaksi/pengamatan harian. "
    "Pola menunjukkan produk yang sama-sama terjual pada hari yang sama, bukan bukti bahwa produk dibeli "
    "bersamaan dalam satu struk oleh pelanggan yang sama."
)
if info_data["skipped_dates"] or info_data["duplicate_dates"]:
    with st.expander("Log validasi dataset"):
        st.write(f"Baris tanggal tidak valid yang dilewati: {info_data['skipped_dates']}")
        st.write(f"Tanggal duplikat yang digabung: {info_data['duplicate_dates']}")

# KPI row
kpis = st.columns(5)
kpis[0].metric("Hari pengamatan", f"{len(data):,}")
kpis[1].metric("Produk dianalisis", f"{len(products)}")
kpis[2].metric("Total penjualan", f"{format_id(hourly_total.sum())} unit")
kpis[3].metric("Rata-rata per hari", f"{format_id(hourly_total.mean(), 1)} unit")
kpis[4].metric("Produk terlaris", product_total.index[0], f"{format_id(product_total.iloc[0])} unit")

st.markdown("#### Parameter analisis aktif")
p1, p2, p3, p4, p5 = st.columns(5)
p1.metric("Minimum Support", f"{min_sup_pct}%")
p2.metric("Minimum Confidence", f"{min_conf_pct}%")
p3.metric("Panjang kombinasi", f"maks. {max_len} produk")
p4.metric("Metode utama", "FP-Growth" if method_main == ws.BIASA else "Weighted Support")
p5.metric("Pembanding", "FP-Growth" if method_compare == ws.BIASA else "Weighted Support")

# Tabs
tab_overview, tab_trend, tab_time, tab_stats, tab_fp, tab_compare, tab_bundle, tab_tree, tab_data = st.tabs([
    "Ringkasan Penjualan", "Tren Produk", "Pola Waktu", "Statistik", "Analisis FP-Growth",
    "Perbandingan 3 Metode", "Rekomendasi Bundling", "Struktur FP-Tree", "Data Harian"
])

with tab_overview:
    st.subheader("Tren total penjualan harian")
    fig = go.Figure()
    fig.add_scatter(x=hourly_total.index, y=hourly_total, name="Penjualan harian", line=dict(color="#9ec5f4", width=1.2))
    fig.add_scatter(x=hourly_total.index, y=hourly_total.rolling(7, min_periods=1).mean(), name="Rata-rata 7 hari", line=dict(color=BLUE, width=2.5))
    fig.add_scatter(x=hourly_total.index, y=hourly_total.rolling(30, min_periods=1).mean(), name="Rata-rata 30 hari", line=dict(color=ORANGE, width=2))
    fig.update_layout(hovermode="x unified", yaxis_title="Jumlah unit", xaxis_title=None)
    chart(fig, 390)
    left, right = st.columns(2)
    with left:
        st.subheader("Total penjualan per produk")
        fig = px.bar(x=product_total.values, y=product_total.index, orientation="h", text=product_total.values)
        fig.update_traces(marker_color=BLUE, textposition="outside", cliponaxis=False)
        fig.update_layout(xaxis_title="Unit terjual", yaxis_title=None, yaxis=dict(autorange="reversed"))
        chart(fig, max(340, 27 * len(products)))
    with right:
        st.subheader("Kontribusi produk")
        contribution = pd.DataFrame({"Total unit": product_total, "Kontribusi (%)": product_total / product_total.sum() * 100})
        st.dataframe(contribution.style.format({"Total unit": "{:,.0f}", "Kontribusi (%)": "{:.2f}%"}), use_container_width=True, height=420)

with tab_trend:
    c1, c2 = st.columns(2)
    period = c1.radio("Periode", ["Harian", "Mingguan", "Bulanan"], horizontal=True, index=1)
    measure = c2.radio("Ukuran", ["Rata-rata per hari", "Total unit"], horizontal=True)
    freq = {"Harian": "D", "Mingguan": "W-SUN", "Bulanan": "MS"}[period]
    grouped = data.resample(freq)
    aggregate = (grouped.mean() if measure == "Rata-rata per hari" else grouped.sum()).dropna()
    visible = st.multiselect("Produk yang ditampilkan", product_total.index.tolist(), default=product_total.index[:min(5, len(products))].tolist())
    if visible:
        melted = aggregate[visible].rename_axis("Tanggal").reset_index().melt("Tanggal", var_name="Produk", value_name="Unit")
        fig = px.line(melted, x="Tanggal", y="Unit", color="Produk", markers=(period == "Harian"))
        fig.update_layout(yaxis_title="Unit", xaxis_title=None)
        chart(fig, 480)
    else:
        st.info("Pilih minimal satu produk untuk menampilkan tren.")

with tab_time:
    st.subheader("Rata-rata penjualan menurut hari dalam seminggu")
    day_names = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
    daily_average = hourly_total.groupby(hourly_total.index.dayofweek).mean().reindex(range(7))
    fig = px.bar(x=day_names, y=daily_average.values, text=[format_id(x, 1) for x in daily_average.values])
    fig.update_traces(marker_color=BLUE, textposition="outside")
    fig.update_layout(xaxis_title=None, yaxis_title="Rata-rata unit/hari")
    chart(fig, 340)
    st.subheader("Rata-rata penjualan per bulan")
    monthly = hourly_total.resample("MS").mean().dropna()
    fig = px.bar(x=monthly.index.strftime("%b %Y"), y=monthly.values)
    fig.update_traces(marker_color=GREEN)
    fig.update_layout(xaxis_title=None, yaxis_title="Rata-rata unit/hari")
    chart(fig, 340)

with tab_stats:
    st.subheader("Statistik deskriptif per produk")
    stats = pd.DataFrame({
        "Total unit": data.sum(), "Rata-rata/hari": data.mean(), "Median": data.median(),
        "Modus": data.mode().iloc[0], "Std. deviasi": data.std(), "Varians": data.var(),
        "Minimum": data.min(), "Maksimum": data.max(), "Hari terjual": data.gt(0).sum(),
        "% hari terjual": data.gt(0).mean() * 100,
    }).sort_values("Total unit", ascending=False)
    st.dataframe(stats.style.format(precision=2), use_container_width=True, height=470)
    a, b = st.columns(2)
    with a:
        st.markdown("**Distribusi total penjualan harian**")
        fig = px.histogram(x=hourly_total, nbins=25)
        fig.update_layout(xaxis_title="Unit per hari", yaxis_title="Jumlah hari")
        chart(fig, 340)
    with b:
        st.markdown("**Sebaran penjualan per produk**")
        fig = go.Figure()
        for product in product_total.index[:10]:
            fig.add_box(y=data[product], name=product)
        fig.update_layout(yaxis_title="Unit per hari", showlegend=False)
        chart(fig, 340)
    corr = data.loc[:, data.std() > 0].corr()
    if corr.shape[0] >= 2:
        st.subheader("Korelasi penjualan antarproduk")
        fig = px.imshow(corr, color_continuous_scale="RdBu", zmin=-1, zmax=1, text_auto=".2f", aspect="auto")
        chart(fig, max(360, 34 * len(corr)))

with tab_fp:
    st.subheader(f"Hasil metode utama: {method_main}")
    res = main_result
    m = st.columns(4)
    m[0].metric("Frequent itemsets", res["jumlah_itemset"])
    m[1].metric("Kombinasi 2+ produk", res["jumlah_itemset_multi"])
    m[2].metric("Aturan asosiasi", res["jumlah_aturan"])
    m[3].metric("Waktu komputasi", f"{res['waktu_ms']:.2f} ms")
    with st.expander("Rumus Weighted Support dan bobot transaksi", expanded=False):
        st.latex(r"WS(X)=\frac{\sum_{t\supseteq X} w(t)}{\sum_t w(t)}")
        st.latex(r"WConf(X\rightarrow Y)=\frac{WS(X\cup Y)}{WS(X)}\qquad WLift(X\rightarrow Y)=\frac{WConf(X\rightarrow Y)}{WS(Y)}")
        if method_main == ws.BIASA:
            st.latex(r"w(t)=1")
            st.write("Baseline: semua hari pengamatan memiliki bobot yang sama.")
        elif method_main == ws.TOTAL_UNIT:
            st.latex(r"w(t)=\sum_i q_{ti}")
            st.write("Bobot hari adalah jumlah seluruh unit minuman yang terjual pada hari tersebut.")
        else:
            st.latex(r"w(i)=\frac{\sum_t q_{ti}}{\max_j\sum_t q_{tj}}\qquad w(t)=\frac{\sum_{i\in t}w(i)}{|t|}")
            st.write("Bobot produk dihitung relatif terhadap produk dengan total unit tertinggi; bobot hari adalah rata-rata bobot produk yang terjual.")
        st.caption("Perhitungan menggunakan unit penjualan agregat harian sesuai dataset.")
    if res["itemset"].empty:
        st.warning("Belum ada frequent itemset yang memenuhi Minimum Support. Coba turunkan batas support.")
    else:
        st.markdown("**Frequent Itemsets**")
        show_itemsets = res["itemset"].drop(columns=["_set"], errors="ignore")
        st.dataframe(show_itemsets, use_container_width=True, hide_index=True,
                     column_config={c: st.column_config.NumberColumn(format="%.4f") for c in ["Support biasa", "Weighted support", "Selisih"]})
        multi = show_itemsets[show_itemsets["Jumlah produk"] >= 2].head(15)
        if not multi.empty:
            st.markdown("**Perbandingan Support Biasa dan Weighted Support untuk kombinasi**")
            long = multi.melt(id_vars="Itemset", value_vars=["Support biasa", "Weighted support"], var_name="Metrik", value_name="Support")
            fig = px.bar(long, y="Itemset", x="Support", color="Metrik", barmode="group", orientation="h")
            fig.update_layout(yaxis=dict(autorange="reversed"), xaxis_tickformat=".0%")
            chart(fig, max(350, 30 * len(multi)))
    st.markdown("**Association Rules**")
    if res["aturan"].empty:
        st.info("Belum ada aturan yang memenuhi Minimum Confidence.")
    else:
        st.dataframe(res["aturan"], use_container_width=True, hide_index=True,
                     column_config={c: st.column_config.NumberColumn(format="%.4f") for c in ["Support biasa", "Weighted support", "Confidence biasa", "Weighted confidence", "Lift biasa", "Weighted lift"]})

with tab_compare:
    st.subheader("Perbandingan tiga metode dengan parameter yang sama")
    st.dataframe(comparison["ringkasan"], use_container_width=True, hide_index=True,
                 column_config={c: st.column_config.NumberColumn(format="%.4f") for c in ["Rata-rata WS/Support", "Rata-rata WConf/Conf", "Rata-rata WLift/Lift"]} |
                 {"Waktu komputasi (ms)": st.column_config.NumberColumn(format="%.2f ms")})
    counts_long = comparison["ringkasan"].melt(id_vars="Metode", value_vars=["Frequent itemset", "Kombinasi (>=2 produk)", "Aturan asosiasi"], var_name="Kategori", value_name="Jumlah")
    fig = px.bar(counts_long, x="Metode", y="Jumlah", color="Kategori", barmode="group", text="Jumlah")
    chart(fig, 400)
    st.markdown("**Pola yang berbeda dari FP-Growth biasa**")
    for method, diff in comparison["vs_biasa"].items():
        with st.expander(method):
            ca, cb = st.columns(2)
            with ca:
                st.markdown("**Itemset khusus Weighted Support**")
                st.write(diff["hanya_ws_itemset"][:50] or "Tidak ada")
                st.markdown("**Aturan khusus Weighted Support**")
                st.write(diff["hanya_ws_aturan"][:50] or "Tidak ada")
            with cb:
                st.markdown("**Itemset yang hanya lolos di baseline**")
                st.write(diff["hanya_biasa_itemset"][:50] or "Tidak ada")
                st.markdown("**Aturan yang hanya lolos di baseline**")
                st.write(diff["hanya_biasa_aturan"][:50] or "Tidak ada")
    st.caption("Jumlah pola dan waktu komputasi dipengaruhi oleh filter, panjang maksimum kombinasi, serta karakteristik data.")

with tab_bundle:
    st.subheader("Kandidat bundling produk")
    st.caption("Kandidat disusun dari itemset 2+ produk yang lolos Minimum Support. Validasi dengan data struk tetap diperlukan untuk memastikan produk dibeli dalam satu transaksi pelanggan.")
    if bundling.empty:
        st.info("Belum ada kandidat bundling. Coba turunkan Minimum Support atau naikkan panjang kombinasi.")
    else:
        b1, b2 = st.columns(2)
        type_choice = b1.radio("Ukuran paket", ["Semua", "Duo (2 produk)", "Combo (3+ produk)"], horizontal=True)
        only_positive = b2.checkbox("Hanya Weighted Lift > 1", value=False)
        visible_bundle = bundling.copy()
        if type_choice == "Duo (2 produk)":
            visible_bundle = visible_bundle[visible_bundle["Jumlah produk"] == 2]
        elif type_choice == "Combo (3+ produk)":
            visible_bundle = visible_bundle[visible_bundle["Jumlah produk"] >= 3]
        if only_positive:
            visible_bundle = visible_bundle[visible_bundle["Weighted lift"] > 1]
        st.metric("Jumlah kandidat bundling", len(visible_bundle))
        if not visible_bundle.empty:
            st.dataframe(visible_bundle, use_container_width=True, hide_index=True,
                         column_config={c: st.column_config.NumberColumn(format="%.4f") for c in ["Weighted support", "Support biasa", "Weighted confidence", "Weighted lift"]})
            top = visible_bundle.head(12)
            fig = px.bar(top, y="Paket Bundling", x="Weighted support", color="Weighted lift", orientation="h", hover_data=["Jumlah hari", "Weighted confidence", "Status rekomendasi"])
            fig.update_layout(yaxis=dict(autorange="reversed"), xaxis_tickformat=".0%")
            chart(fig, max(360, len(top) * 32))

with tab_tree:
    st.subheader("Struktur FP-Tree metode utama")
    st.caption("Tabel node menunjukkan jalur parent-child pada FP-Tree untuk data dan parameter yang sedang dipilih.")
    header_rows = [{"Produk": item, "Weighted count": float(entry["weight"]), "Weighted support": float(entry["weight"]) / res["total_bobot"] if res["total_bobot"] else 0.0}
                   for item, entry in main_result["tree"].header.items()]
    if header_rows:
        header_df = pd.DataFrame(header_rows).sort_values("Weighted count", ascending=False)
        st.markdown("**Header Table**")
        st.dataframe(header_df, use_container_width=True, hide_index=True)
        nodes = weighted_tree_table(main_result["tree"])
        st.markdown(f"**Node Tree ({len(nodes)} node)**")
        st.dataframe(nodes, use_container_width=True, hide_index=True, height=430)
    else:
        st.info("FP-Tree kosong untuk nilai Minimum Support saat ini.")

with tab_data:
    st.subheader("Data penjualan harian yang dianalisis")
    visible_data = data.copy()
    visible_data["Total"] = visible_data.sum(axis=1)
    st.dataframe(visible_data.sort_index(ascending=False), use_container_width=True, height=500)
    st.download_button("Unduh data terfilter (CSV)", visible_data.to_csv(index_label="Tanggal").encode("utf-8-sig"), "data_penjualan_ranara.csv", "text/csv")

st.divider()
st.download_button(
    "📥 Unduh Laporan Analisis Lengkap (.xlsx)",
    data=report_bytes,
    file_name=f"laporan_ranara_sup{min_sup_pct}_conf{min_conf_pct}.xlsx",
    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    type="primary",
)
st.caption("Ranara Analytics · Dataset yang aktif berasal dari file Excel di repository GitHub. Untuk memperbarui data, ganti file Excel pada repository dengan nama yang sama.")
