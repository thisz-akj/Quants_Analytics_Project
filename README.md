# 📈 Quant Analytics Dashboard

A full-stack **real-time quantitative trading analytics platform** built with  
**FastAPI**, **Streamlit**, **PostgreSQL**, and **Redis**.

It ingests live tick data from **Binance WebSocket**, computes key statistical arbitrage metrics,  
and visualizes them in an interactive dashboard for traders and researchers.

---

## 🚀 Architecture Overview

![Architecture](quant_architecture.png)

**Flow:**
1. **Binance WebSocket** streams live tick data for selected symbols.
2. **Ingestion Layer** (async Python + websockets) stores data in Redis (for live cache) and PostgreSQL (for persistence).
3. **Analytics Engine (FastAPI)** computes:
   - Hedge Ratio (β)
   - Spread & Z-Score
   - Rolling Correlation & Beta
   - Volatility, Half-Life, Hurst Exponent
   - ADF Stationarity Test
4. **Frontend (Streamlit)** visualizes all metrics in near real-time with Plotly charts and alerting.

---

## 🧰 Tech Stack

| Layer | Tools |
|-------|-------|
| **Data Source** | Binance WebSocket |
| **Ingestion** | Python asyncio, websockets |
| **Storage** | PostgreSQL + Redis |
| **Backend API** | FastAPI |
| **Analytics** | NumPy, Pandas, Statsmodels |
| **Frontend** | Streamlit + Plotly |
| **Deployment** | Docker Compose (optional) |

---

## 🧠 Features

✅ Real-time data ingestion  
✅ Quantitative analytics (β, Volatility, Correlation, ADF, etc.)  
✅ Mean-reversion PnL simulation  
✅ Interactive Plotly visualizations  
✅ Z-score alerting system  
✅ CSV export functionality  
✅ Robust error handling and auto-refresh  

---

## ⚙️ How to Run Locally

### 1️⃣ Clone the Repo
```bash
git clone https://github.com/<your-username>/quant-analytics-dashboard.git
cd quant-analytics-dashboard
