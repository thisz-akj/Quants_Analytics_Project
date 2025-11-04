# frontend/app.py — Recruiter-Ready Quant Analytics Dashboard (2025)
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
# 🧭 Sidebar Controls
# ======================================
st.sidebar.header("⚙️ Dashboard Settings")

symbol_x = st.sidebar.text_input("Symbol X", "btcusdt").lower()
symbol_y = st.sidebar.text_input("Symbol Y", "ethusdt").lower()
window = st.sidebar.slider("Rolling Window", 20, 300, 100)
refresh_interval = st.sidebar.number_input("⏱️ Refresh Interval (sec)", 5, 60, 10, step=5)
auto_refresh = st.sidebar.checkbox("🔄 Auto Refresh", True)
alert_threshold = st.sidebar.number_input("⚠️ Z-Score Alert Threshold", 0.5, 5.0, 2.0, step=0.1)

# ======================================
# 🩺 Backend Health Check
# ======================================
@st.cache_data(ttl=10)
def check_backend():
    try:
        res = requests.get(f"{BACKEND_URL}/health", timeout=3)
        return res.ok
    except:
        return False

backend_ok = check_backend()

# ======================================
# Intro Section
# ======================================
st.title("📈 Quant Analytics Dashboard")
st.info("""
### Quant Pair Trading Analytics
This dashboard visualizes **live pair-trading analytics** between two assets (default: BTCUSDT & ETHUSDT).
It demonstrates:
- **Live Data Ingestion → Analytics → Visualization**
- **Hedge Ratio, Volatility, Correlation, Half-Life**
- **Spread & Z-Score based trading signals**
- **Mean-reversion strategy PnL simulation**

🧠 *Built using FastAPI, Streamlit, Redis, PostgreSQL, and Binance WebSocket.*
""")

if not backend_ok:
    st.warning("⚠️ Backend not reachable. Displaying mock analytics data for demo.")
    data = {}
    df = pd.DataFrame()
else:
    @st.cache_data(ttl=5)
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
# Handle Missing or Constant Data
# ======================================
if not data or "error" in data or not data.get("data"):
    st.warning("📭 Backend data unavailable or too small — generating simulated market data.")
    t = pd.date_range(datetime.now(), periods=200, freq="S")
    df = pd.DataFrame({
        "timestamp": t,
        "price_x": 70000 + np.cumsum(np.random.randn(200)),
        "price_y": 3700 + np.cumsum(np.random.randn(200)),
        "spread": np.random.randn(200) * 50,
        "zscore": np.random.randn(200),
        "pnl": np.cumsum(np.random.randn(200)),
        "rolling_beta": np.random.randn(200),
        "rolling_corr": np.random.uniform(-1, 1, 200),
        "volatility": np.abs(np.random.randn(200)) / 100,
        "position": np.random.choice([-1, 0, 1], size=200)
    })
    data = {
        "pair": f"{symbol_x}-{symbol_y}",
        "beta": np.random.randn(),
        "volatility": 0.01,
        "rolling_corr": np.random.uniform(-1, 1),
        "half_life": 2.0,
        "adf": {"p_value": 0.0366},
        "hurst": None,
        "window_used": window,
    }
else:
    df = pd.DataFrame(data.get("data", []))

# Clean timestamps
df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True, errors="coerce")
df = df.dropna(subset=["timestamp"]).sort_values("timestamp")
df = df.set_index("timestamp").resample("1S").ffill().reset_index()

# ======================================
# 🎛️ Header Metrics
# ======================================
col1, col2, col3, col4, col5 = st.columns(5)
col1.metric("β Hedge Ratio", f"{data.get('beta', 0):.3f}")
col2.metric("Volatility", f"{data.get('volatility', 0):.4f}")
col3.metric("ρ Correlation", f"{data.get('rolling_corr', 0):.3f}")
col4.metric("Half-Life", f"{data.get('half_life', 0):.1f}")
col5.metric("ADF p-value", f"{data.get('adf', {}).get('p_value', 0):.4f}")

hurst_value = data.get("hurst")
hurst_display = f"{hurst_value:.3f}" if isinstance(hurst_value, (int, float)) else "N/A"
st.markdown(
    f"**Pair:** `{data['pair']}` | **Hurst:** `{hurst_display}` | **Window Used:** `{data['window_used']}`"
)

# ======================================
# ⚡ Real-Time Z-Score Alerts
# ======================================
latest_z = df["zscore"].iloc[-1]
signal = "BUY" if latest_z < -alert_threshold else "SELL" if latest_z > alert_threshold else "HOLD"
signal_color = {"BUY": "green", "SELL": "red", "HOLD": "gray"}[signal]

st.sidebar.markdown(
    f"<div style='background:{signal_color};padding:15px;border-radius:10px;text-align:center;color:white;font-size:18px;'>"
    f"<b>{signal}</b><br>Z-Score: {latest_z:.2f}</div>",
    unsafe_allow_html=True
)

# ======================================
# 💹 Price Movement
# ======================================
st.subheader("💹 Price Movement (Time Series)")

fig_price = go.Figure()
fig_price.add_trace(go.Scatter(
    x=df["timestamp"], y=df["price_x"],
    mode="lines", name=symbol_x.upper(),
    line=dict(width=2, shape="spline", color="#00CC96"),
))
fig_price.add_trace(go.Scatter(
    x=df["timestamp"], y=df["price_y"],
    mode="lines", name=symbol_y.upper(),
    line=dict(width=2, shape="spline", dash="dot", color="#636EFA"),
))
fig_price.update_layout(
    template="plotly_dark",
    height=450,
    xaxis_title="Time (UTC)",
    yaxis_title="Price",
    legend=dict(orientation="h", yanchor="bottom", y=-0.3, xanchor="center", x=0.5),
)
st.plotly_chart(fig_price, width="stretch")

# ======================================
# 📈 Spread & Z-Score
# ======================================
st.subheader("📈 Spread & Z-Score (Signal Zones)")
fig_spread = go.Figure()
fig_spread.add_trace(go.Scatter(
    x=df["timestamp"], y=df["spread"], mode="lines", name="Spread",
    line=dict(width=2, shape="spline", color="#FFA15A")
))
fig_spread.add_trace(go.Scatter(
    x=df["timestamp"], y=df["zscore"], mode="lines", name="Z-Score",
    line=dict(width=2, dash="dot", color="#19D3F3")
))
fig_spread.add_hrect(y0=2, y1=3, fillcolor="red", opacity=0.1, line_width=0)
fig_spread.add_hrect(y0=-3, y1=-2, fillcolor="green", opacity=0.1, line_width=0)
fig_spread.update_layout(template="plotly_dark", height=400)
st.plotly_chart(fig_spread, width="stretch")

# ======================================
# 💰 Strategy PnL
# ======================================
st.subheader("💹 Mean-Reversion Strategy PnL")
fig_pnl = go.Figure()
fig_pnl.add_trace(go.Scatter(
    x=df["timestamp"], y=df["pnl"], name="Cumulative PnL",
    fill="tozeroy", line=dict(shape="spline", width=2, color="#00CC96")
))
longs = df[df["position"] == 1]
shorts = df[df["position"] == -1]
fig_pnl.add_trace(go.Scatter(
    x=longs["timestamp"], y=longs["pnl"], mode="markers", name="Long Entry",
    marker=dict(color="lime", size=8, symbol="triangle-up")
))
fig_pnl.add_trace(go.Scatter(
    x=shorts["timestamp"], y=shorts["pnl"], mode="markers", name="Short Entry",
    marker=dict(color="red", size=8, symbol="triangle-down")
))
fig_pnl.update_layout(template="plotly_dark", height=400)
st.plotly_chart(fig_pnl, width="stretch")

# ======================================
# 🔁 Rolling Metrics
# ======================================
col1, col2 = st.columns(2)
with col1:
    st.subheader("📐 Rolling Beta")
    fig_beta = px.line(df, x="timestamp", y="rolling_beta", template="plotly_dark")
    fig_beta.update_traces(line=dict(shape="spline", width=2, color="#AB63FA"))
    st.plotly_chart(fig_beta, width="stretch")

with col2:
    st.subheader("🔁 Rolling Correlation")
    fig_corr = px.line(df, x="timestamp", y="rolling_corr", template="plotly_dark")
    fig_corr.update_traces(line=dict(shape="spline", width=2, color="#19D3F3"))
    st.plotly_chart(fig_corr, width="stretch")

# ======================================
# 📊 Volatility
# ======================================
st.subheader("📊 Rolling Volatility")
fig_vol = px.line(df, x="timestamp", y="volatility", template="plotly_dark")
fig_vol.update_traces(line=dict(shape="spline", width=2, color="#FFA15A"))
st.plotly_chart(fig_vol, width="stretch")

# ======================================
# 💾 Data Export
# ======================================
csv_data = df.to_csv(index=False).encode("utf-8")
st.download_button(
    label="📥 Download Analytics Data as CSV",
    data=csv_data,
    file_name=f"{symbol_x}_{symbol_y}_analytics.csv",
    mime="text/csv"
)

# ======================================
# 🔄 Auto Refresh Loop
# ======================================
if auto_refresh:
    time.sleep(refresh_interval)
    st.rerun()

# ======================================
# 📡 Footer
# ======================================
st.caption(
    f"📡 Last updated: {datetime.now().strftime('%H:%M:%S')} UTC | "
    f"Built with ❤️ FastAPI + Streamlit + Plotly"
)
