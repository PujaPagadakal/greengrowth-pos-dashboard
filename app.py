# 🌿 GreenGrowth – POS Manager Dashboard (MVP, CSV-based)
# Paste this entire file into app.py and run: streamlit run app.py

import streamlit as st
import pandas as pd
import plotly.express as px
from datetime import datetime, date
import os

# ---------- SETTINGS ----------
DATA_DIR = "sample_data"
EASTERN_TZ = "America/New_York"   # Columbus & Cincinnati are both ET

st.set_page_config(page_title="Puja Pagadakal – GreenGrowth POS Dashboard", layout="wide")


# ---------- HELPERS ----------
def _daypart_from_hour(h: int) -> str:
    if 0 <= h < 12:
        return "open–noon"
    if 12 <= h < 17:
        return "noon–5"
    return "5–close"

def _normalize_str(x):
    if pd.isna(x):
        return None
    return " ".join(str(x).strip().lower().split())

def load_all_csvs():
    """Read sales_* and line_items_* CSVs from sample_data/ and tag location by file name."""
    if not os.path.isdir(DATA_DIR):
        st.error(f"Folder '{DATA_DIR}' not found. Create it and add CSVs.")
        st.stop()

    sales_frames, items_frames = [], []
    for fname in os.listdir(DATA_DIR):
        path = os.path.join(DATA_DIR, fname)
        if not fname.endswith(".csv"):
            continue

        if fname.startswith("sales_"):
            df = pd.read_csv(path)
            df["location"] = "Columbus" if "columbus" in fname.lower() else "Cincinnati"
            sales_frames.append(df)

        if fname.startswith("line_items_"):
            df = pd.read_csv(path)
            df["location"] = "Columbus" if "columbus" in fname.lower() else "Cincinnati"
            items_frames.append(df)

    if not sales_frames or not items_frames:
        st.error("Missing CSVs. Expecting files like sales_columbus.csv and line_items_columbus.csv in sample_data/.")
        st.stop()

    sales = pd.concat(sales_frames, ignore_index=True)
    items = pd.concat(items_frames, ignore_index=True)

    # --- Clean sales ---
    # expected columns: sale_id, staff_id, staff_name, order_type, ts, subtotal, discount, tax, total, voided, refunded
    sales["staff_id"] = sales["staff_id"].apply(_normalize_str)
    sales["staff_name"] = sales["staff_name"].fillna("Unknown")
    sales["order_type"] = sales["order_type"].apply(lambda s: _normalize_str(s) or "")
    # parse timestamps -> local ET (CSV uses Z i.e. UTC)
    sales["ts"] = pd.to_datetime(sales["ts"], utc=True).dt.tz_convert(EASTERN_TZ).dt.tz_localize(None)

    num_cols = ["subtotal", "discount", "tax", "total"]
    for c in num_cols:
        sales[c] = pd.to_numeric(sales[c], errors="coerce").fillna(0.0)

    # booleans can come as true/false or strings; normalize
    for b in ["voided", "refunded"]:
        sales[b] = sales[b].astype(str).str.lower().isin(["true", "1", "yes"])

    sales["date"] = sales["ts"].dt.date
    sales["hour"] = sales["ts"].dt.hour
    sales["daypart"] = sales["hour"].apply(_daypart_from_hour)

    # --- Clean items ---
    # expected columns: line_id,sale_id,product_id,product_name,category,unit_cost,qty,unit_price,line_subtotal,line_discount,line_tax,line_total
    items["product_id"] = items["product_id"].apply(_normalize_str)
    items["product_name"] = items["product_name"].astype(str).str.strip().str.title()
    items["category"] = items["category"].astype(str).str.strip().str.title()
    for c in ["unit_cost","qty","unit_price","line_subtotal","line_discount","line_tax","line_total"]:
        items[c] = pd.to_numeric(items[c], errors="coerce").fillna(0.0)

    return sales, items

def apply_filters(sales, items, f):
    s = sales.copy()

    if f["locations"]:
        s = s[s["location"].isin(f["locations"])]

    if f["start_date"] and f["end_date"]:
        s = s[(s["date"] >= f["start_date"]) & (s["date"] <= f["end_date"])]

    if f["order_type"]:
        s = s[s["order_type"] == _normalize_str(f["order_type"])]

    if f["daypart"]:
        s = s[s["daypart"] == f["daypart"]]

    if f["cashier"]:
        s = s[s["staff_name"].str.contains(f["cashier"], case=False, na=False)]

    # Join items for category filter or item-level calcs
    if f["category"]:
        i = items[items["category"].str.contains(f["category"], case=False, na=False)]
        s = s.merge(i[["sale_id"]].drop_duplicates(), on="sale_id", how="inner")

    return s

def compute_kpis(filtered_sales, items):
    # Net sales: exclude VOIDED (0), subtract REFUNDED totals
    valid = filtered_sales[~filtered_sales["voided"]].copy()
    net_sales = valid.loc[~valid["refunded"], "total"].sum()

    orders = (~filtered_sales["voided"]).sum()  # count non-voided orders
    aov = (valid["total"].mean()) if orders > 0 else 0.0

    # Items per ticket: join with items table
    joined = items.merge(valid[["sale_id"]], on="sale_id", how="inner")
    items_per_ticket = (joined.groupby("sale_id")["qty"].sum().mean()) if not joined.empty else 0.0

    discount_rate = (valid["discount"].sum() / valid["subtotal"].sum() * 100.0) if valid["subtotal"].sum() else 0.0

    return {
        "net_sales": net_sales,
        "orders": int(orders),
        "aov": aov,
        "items_per_ticket": items_per_ticket,
        "discount_rate": discount_rate
    }

# ---------- UI ----------
st.title("🌿 GreenGrowth – POS Manager Dashboard (By Puja Pagadakal)")
st.caption("Loads mock POS CSVs from `sample_data/`, cleans them, and shows KPIs & charts with filters.")

sales, items = load_all_csvs()
st.success("✅ Data loaded from sample_data/")

# Filters row
min_d, max_d = sales["date"].min(), sales["date"].max()
col1, col2, col3, col4, col5, col6 = st.columns(6)
start_date = col1.date_input("Start date", value=min_d if pd.notna(min_d) else date.today())
end_date   = col2.date_input("End date", value=max_d if pd.notna(max_d) else date.today())
locations  = col3.multiselect("Location(s)", options=sorted(sales["location"].unique()), default=list(sorted(sales["location"].unique())))
order_type = col4.selectbox("Order type", options=["", "in_store", "delivery"])
daypart    = col5.selectbox("Daypart", options=["", "open–noon", "noon–5", "5–close"])
category_q = col6.text_input("Category (contains)", "")

cashier_q = st.text_input("Cashier (contains)", "")

filters = {
    "start_date": start_date,
    "end_date": end_date,
    "locations": locations,
    "order_type": order_type if order_type else None,
    "daypart": daypart if daypart else None,
    "category": category_q.strip() or None,
    "cashier": cashier_q.strip() or None,
}

filtered_sales = apply_filters(sales, items, filters)

# KPIs
k = compute_kpis(filtered_sales, items)
st.divider()
k1, k2, k3, k4, k5 = st.columns(5)
k1.metric("💵 Net Sales", f"${k['net_sales']:,.2f}")
k2.metric("🧾 Orders", f"{k['orders']}")
k3.metric("🧺 AOV", f"${k['aov']:,.2f}")
k4.metric("🧩 Items/Ticket", f"{k['items_per_ticket']:.2f}")
k5.metric("🏷️ Discount Rate", f"{k['discount_rate']:.1f}%")

# Top SKUs by sales
st.subheader("🏆 Top 10 SKUs by Net Sales")
joined = items.merge(filtered_sales[["sale_id","voided","refunded"]], on="sale_id", how="inner")
joined = joined[(~joined["voided"]) & (~joined["refunded"])]
sku_sales = joined.groupby(["product_name"], as_index=False)["line_total"].sum().sort_values("line_total", ascending=False).head(10)
if sku_sales.empty:
    st.info("No sales match the filters.")
else:
    fig = px.bar(sku_sales, x="product_name", y="line_total", title="Top SKUs by Sales ($)")
    fig.update_layout(xaxis_title="", yaxis_title="Sales ($)", height=380)
    st.plotly_chart(fig, use_container_width=True)

# Category contribution (Pareto-ish view)
st.subheader("📦 Category Contribution")
cat = joined.groupby("category", as_index=False)["line_total"].sum().sort_values("line_total", ascending=False)
if not cat.empty:
    fig2 = px.pie(cat, names="category", values="line_total", title="Share of Sales by Category")
    st.plotly_chart(fig2, use_container_width=True)
else:
    st.info("No category data for current filters.")

# Heatmap by hour (orders/discount/void activity)
st.subheader("⏰ Heatmap by Hour (Orders)")
if not filtered_sales.empty:
    hourly = filtered_sales.groupby(filtered_sales["ts"].dt.hour).agg(orders=("sale_id", "count")).reset_index().rename(columns={"ts":"hour","index":"hour"})
    hourly["hour"] = hourly["ts"] if "ts" in hourly.columns else hourly["hour"]
    fig3 = px.density_heatmap(filtered_sales.assign(hour=filtered_sales["ts"].dt.hour, day=filtered_sales["ts"].dt.date),
                              x="hour", y="day", z=None, nbinsx=24, color_continuous_scale="Blues", title="Orders by Hour & Day")
    st.plotly_chart(fig3, use_container_width=True)
else:
    st.info("No rows to plot for current filters.")

# Notes box
st.subheader("📝 Notes for Today")
st.text_area("Write action items here:", placeholder="e.g., Coach evening shift on void spikes; push Promo A in Cincinnati; audit tax mismatch on SKU-123")


st.caption("Built by Puja Pagadakal — Voids excluded from net sales; refunds reduce net sales. Timestamps converted to Eastern Time; dayparts derived from hour.")
