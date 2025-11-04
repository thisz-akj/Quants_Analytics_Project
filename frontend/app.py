# frontend/app.py — Quant Analytics Dashboard (Live Trading Mode)
import streamlit as st
import pandas as pd
import numpy as np
import requests
import plotly.graph_objects as go
import plotly.express as px
from datetime import datetime
import time

# ======================================
# ⚙️ Streamlit Config
# ======================================
st.set_page_config(
    page_title="📈 Quant Analytics Dashboard",
    layout="wide",
    initial_sidebar_state="expanded"
)

BACKEND_URL = "http://backend:8000"

# ======================================
# ⚡ Utility
# ======================================
def safe_fmt(val, fmt=".3f", default="N/A"):
    try:
        if val is None or (isinstance(val, float) and np.isnan(val)):
            return default
        return format(float(val), fmt)
    except Exception:
        return default


# ======================================
# 🧭 Sidebar Controls
# ======================================
st.sidebar.header("⚙️ Dashboard Settings")
symbol_x = st.sidebar.text_input("Symbol X", "btcusdt").lower()
symbol_y = st.sidebar.text_input("Symbol Y", "ethusdt").lower()
window = st.sidebar.slider("Rolling Window", 20, 300, 100)
refresh_interval = st.sidebar.number_input("⏱️ Auto Refresh (sec)", 5, 30, 10)
alert_threshold = st.sidebar.number_input("⚠️ Z-Score Alert", 0.5, 5.0, 2.0, step=0.1)
auto_refresh = st.sidebar.toggle("🔄 Enable Live Updates", True)


# ======================================
# 📡 Fetch Live Data
# ======================================
@st.cache_data(ttl=3)  # refresh every 3 seconds
def fetch_data(symbol_x, symbol_y, window):
    try:
        r = requests.get(
            f"{BACKEND_URL}/analytics",
            params={"symbol_x": symbol_x, "symbol_y": symbol_y, "window": window},
            timeout=10,
        )
        return r.json()
    except Exception as e:
        return {"error": str(e)}

data = fetch_data(symbol_x, symbol_y, window)

# ======================================
# 🧮 Fallback Mock Data
# ======================================
if not data or "error" in data or not data.get("data"):
    st.warning("⚠️ Using mock data — backend may not be streaming yet.")
    t = pd.date_range(datetime.now(), periods=300, freq="s")
    df = pd.DataFrame({
        "timestamp": t,
        "price_x": 70000 + np.cumsum(np.random.randn(300)),
        "price_y": 3700 + np.cumsum(np.random.randn(300)),
        "spread": np.random.randn(300) * 50,
        "zscore": np.random.randn(300),
        "pnl": np.cumsum(np.random.randn(300)),
        "rolling_beta": np.random.randn(300),
        "rolling_corr": np.random.uniform(-1, 1, 300),
        "volatility": np.abs(np.random.randn(300)) / 100,
        "position": np.random.choice([-1, 0, 1], size=300)
    })
    data = {"pair": f"{symbol_x}-{symbol_y}", "beta": 1.25, "volatility": 0.012,
            "rolling_corr": 0.42, "half_life": 3.2, "adf": {"p_value": 0.045},
            "hurst": None, "window_used": window}
else:
    df = pd.DataFrame(data.get("data", []))

# ======================================
# 🧹 Clean Data
# ======================================
if "timestamp" not in df.columns:
    st.error("Backend returned invalid data structure.")
    st.stop()

df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True, errors="coerce")
df = df.dropna(subset=["timestamp"]).sort_values("timestamp").drop_duplicates("timestamp", keep="last")
df = df.reset_index(drop=True)

# Fill missing cols
for col in ["price_x", "price_y", "spread", "zscore", "pnl", "rolling_beta", "rolling_corr", "volatility", "position"]:
    if col not in df.columns:
        df[col] = np.nan

# Make timestamps unique for resampling
df = df.set_index("timestamp").resample("1s").ffill().reset_index()

# ======================================
# 🧾 Raw Data View
# ======================================
with st.expander("📋 Live Raw Data (last 30 rows)", expanded=False):
    st.dataframe(df.tail(30))
    st.caption(f"🕒 Latest tick: {df['timestamp'].max()}")

# ======================================
# 🎛️ Key Metrics
# ======================================
col1, col2, col3, col4, col5 = st.columns(5)
col1.metric("β Hedge Ratio", safe_fmt(data.get("beta")))
col2.metric("Volatility", safe_fmt(data.get("volatility"), fmt=".4f"))
col3.metric("ρ Correlation", safe_fmt(data.get("rolling_corr")))
col4.metric("Half-Life", safe_fmt(data.get("half_life"), fmt=".1f"))
col5.metric("ADF p-value", safe_fmt(data.get("adf", {}).get("p_value"), fmt=".4f"))

hurst_value = data.get("hurst")
hurst_display = safe_fmt(hurst_value, fmt=".3f") if hurst_value else "N/A"
st.markdown(f"**Pair:** `{data.get('pair', 'N/A')}` | **Hurst:** `{hurst_display}` | **Window:** `{data.get('window_used', 'N/A')}`")

# ======================================
# ⚡ Live Z-Score Alerts
# ======================================
latest_z = float(df["zscore"].dropna().iloc[-1]) if not df["zscore"].dropna().empty else 0
signal = "BUY" if latest_z < -alert_threshold else "SELL" if latest_z > alert_threshold else "HOLD"
signal_color = {"BUY": "green", "SELL": "red", "HOLD": "gray"}[signal]

st.sidebar.markdown(
    f"<div style='background:{signal_color};padding:15px;border-radius:10px;text-align:center;color:white;font-size:18px;'>"
    f"<b>{signal}</b><br>Z-Score: {latest_z:.2f}</div>",
    unsafe_allow_html=True
)

# ======================================
# 💹 Price Chart
# ======================================
st.subheader("💹 Price Movement (BTCUSDT vs ETHUSDT)")
fig_price = go.Figure()
fig_price.add_trace(go.Scatter(x=df["timestamp"], y=df["price_x"], mode="lines", name=symbol_x.upper(),
                               line=dict(width=2, shape="spline", color="#00CC96")))
fig_price.add_trace(go.Scatter(x=df["timestamp"], y=df["price_y"], mode="lines", name=symbol_y.upper(),
                               line=dict(width=2, dash="dot", color="#636EFA")))
fig_price.update_layout(template="plotly_dark", height=400,
                        xaxis_title="Time (UTC)", yaxis_title="Price (USDT)",
                        legend=dict(orientation="h", yanchor="bottom", y=-0.3, xanchor="center", x=0.5))
st.plotly_chart(fig_price, width="stretch")

# ======================================
# 📈 Spread & Z-Score
# ======================================
st.subheader("📈 Spread & Z-Score (Trading Signal Zones)")
fig_spread = go.Figure()
fig_spread.add_trace(go.Scatter(x=df["timestamp"], y=df["spread"], mode="lines", name="Spread",
                                line=dict(width=2, shape="spline", color="#FFA15A")))
fig_spread.add_trace(go.Scatter(x=df["timestamp"], y=df["zscore"], mode="lines", name="Z-Score",
                                line=dict(width=2, dash="dot", color="#19D3F3")))
fig_spread.add_hrect(y0=2, y1=3, fillcolor="red", opacity=0.15)
fig_spread.add_hrect(y0=-3, y1=-2, fillcolor="green", opacity=0.15)
fig_spread.update_layout(template="plotly_dark", height=350)
st.plotly_chart(fig_spread, width="stretch")

# ======================================
# 💰 PnL
# ======================================
st.subheader("💰 Mean-Reversion Strategy PnL")
fig_pnl = go.Figure()
fig_pnl.add_trace(go.Scatter(x=df["timestamp"], y=df["pnl"], name="Cumulative PnL",
                             fill="tozeroy", line=dict(shape="spline", width=2, color="#00CC96")))
st.plotly_chart(fig_pnl, width="stretch")

# ======================================
# 🔁 Rolling Metrics
# ======================================
col1, col2 = st.columns(2)
with col1:
    fig_beta = px.line(df, x="timestamp", y="rolling_beta", template="plotly_dark", title="📐 Rolling Beta")
    fig_beta.update_traces(line=dict(shape="spline", width=2, color="#AB63FA"))
    st.plotly_chart(fig_beta, width="stretch")

with col2:
    fig_corr = px.line(df, x="timestamp", y="rolling_corr", template="plotly_dark", title="🔁 Rolling Correlation")
    fig_corr.update_traces(line=dict(shape="spline", width=2, color="#19D3F3"))
    st.plotly_chart(fig_corr, width="stretch")

# ======================================
# 📊 Volatility
# ======================================
fig_vol = px.line(df, x="timestamp", y="volatility", template="plotly_dark", title="📊 Rolling Volatility")
fig_vol.update_traces(line=dict(shape="spline", width=2, color="#FFA15A"))
st.plotly_chart(fig_vol, width="stretch")

# ======================================
# 💾 Download
# ======================================
csv_data = df.to_csv(index=False).encode("utf-8")
st.download_button("📥 Download Analytics Data", csv_data,
                   file_name=f"{symbol_x}_{symbol_y}_analytics.csv", mime="text/csv")

# ======================================
# 🔄 Live Refresh Loop
# ======================================
if auto_refresh:
    with st.empty():
        for i in range(refresh_interval, 0, -1):
            st.info(f"🔄 Updating in {i}s ...")
            time.sleep(1)
    st.cache_data.clear()
    st.rerun()

# ======================================
# 📡 Footer
# ======================================
st.caption(f"📡 Last update: {datetime.utcnow().strftime('%H:%M:%S')} UTC | Rows: {len(df)} | Built with ❤️ FastAPI + Streamlit + Plotly")
