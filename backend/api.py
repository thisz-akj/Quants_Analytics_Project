# backend/api.py
import asyncio
import numpy as np
import pandas as pd
import json
from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select
from backend.models import Base, engine, OHLC, SessionLocal
from backend.storage import get_recent_ticks, resample_ticks
from backend.ingest_binance import run_ingestion
from backend.analytics import (
    compute_zscore, compute_hedge_ratio, compute_spread,
    compute_rolling_corr, compute_rolling_beta,
    compute_volatility, compute_half_life, compute_hurst, adf_test
)

# ============================================================
# 🌐 FASTAPI SETUP
# ============================================================
app = FastAPI(title="Quant Analytics Backend")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 🔒 In prod, limit to ["http://localhost:8501"]
    allow_methods=["*"],
    allow_headers=["*"],
)

# ============================================================
# 🧹 SAFETY HELPERS
# ============================================================
def safe_float(value):
    """Convert NaN/inf values to None for JSON safety."""
    try:
        if value is None or (isinstance(value, float) and (np.isnan(value) or np.isinf(value))):
            return None
        return float(value)
    except Exception:
        return None


def sanitize_dataframe(df: pd.DataFrame):
    """Replace NaN/inf in DataFrame to None before JSON serialization."""
    return json.loads(
        df.replace([np.inf, -np.inf, np.nan], None).to_json(orient="records")
    )


# ============================================================
# ⚙️ STARTUP TASKS
# ============================================================
@app.on_event("startup")
async def startup_event():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    print("✅ Database tables created or verified")

    asyncio.create_task(run_ingestion())
    print("🚀 Binance ingestion started")


@app.on_event("startup")
async def start_resampler():
    """Periodic tick resampling for analytics (1m candle aggregation)."""
    async def loop():
        while True:
            await resample_ticks("1 minute")
            print("⏱️ Resampled 1m tick data")
            await asyncio.sleep(60)
    asyncio.create_task(loop())


# ============================================================
# 📡 BASIC ENDPOINTS
# ============================================================
@app.get("/health")
async def health_check():
    return {"status": "ok"}


@app.get("/ticks")
async def get_ticks(symbol: str = Query(...), n: int = 100):
    data = await get_recent_ticks(symbol, n)
    if not data:
        return {"message": f"No data found for {symbol}"}
    return data


@app.get("/ohlc")
async def get_ohlc(symbol: str = Query(...), tf: str = Query("1m"), limit: int = 200):
    async with SessionLocal() as session:
        result = await session.execute(
            select(OHLC)
            .where(OHLC.symbol == symbol, OHLC.timeframe == tf)
            .order_by(OHLC.ts_start.desc())
            .limit(limit)
        )
        rows = result.scalars().all()

        return [
            {
                "timestamp": row.ts_start,
                "open": row.open,
                "high": row.high,
                "low": row.low,
                "close": row.close,
                "volume": row.volume,
            }
            for row in rows[::-1]
        ]


# ============================================================
# 📈 ANALYTICS ENDPOINT
# ============================================================
@app.get("/analytics")
async def get_analytics(symbol_x: str, symbol_y: str, window: int = 100):
    """
    Compute quantitative analytics between two symbols.
    Auto-adjusts for smaller datasets (demo-safe).
    """

    # ------------------ 1️⃣ Fetch tick data ------------------
    df_x = await get_recent_ticks(symbol_x, 500)
    df_y = await get_recent_ticks(symbol_y, 500)

    if not df_x or not df_y:
        return {"error": "No tick data available for one or both symbols."}

    df_x, df_y = pd.DataFrame(df_x), pd.DataFrame(df_y)
    df_x["timestamp"] = pd.to_datetime(df_x["timestamp"], errors="coerce")
    df_y["timestamp"] = pd.to_datetime(df_y["timestamp"], errors="coerce")

    df_x = df_x.dropna(subset=["timestamp", "price"]).sort_values("timestamp")
    df_y = df_y.dropna(subset=["timestamp", "price"]).sort_values("timestamp")

    # ------------------ 2️⃣ Align timestamps ------------------
    df = pd.merge_asof(
        df_x,
        df_y,
        on="timestamp",
        direction="nearest",
        tolerance=pd.Timedelta("30s"),
        suffixes=("_x", "_y"),
    ).dropna(subset=["price_x", "price_y"]).drop_duplicates(subset=["timestamp"])

    df.reset_index(drop=True, inplace=True)

    if len(df) == 0:
        return {"error": "No aligned data available."}

    # ------------------ 3️⃣ Adjust window ------------------
    if len(df) < window:
        print(f"⚠️ Only {len(df)} valid points — reducing window to {max(20, len(df)//2)}")
        window = max(20, len(df) // 2)

    # ------------------ 4️⃣ Compute analytics ------------------
    try:
        x, y = df["price_x"].astype(float), df["price_y"].astype(float)
        hedge_ratio = compute_hedge_ratio(x, y)
        spread = compute_spread(x, y, hedge_ratio)
        zscore = compute_zscore(spread)
        rolling_corr = compute_rolling_corr(x, y, window)
        rolling_beta = compute_rolling_beta(x, y, window)
        volatility = compute_volatility(spread, window)
        half_life = compute_half_life(spread)
        hurst = compute_hurst(spread)
        adf_stat, adf_p = adf_test(spread)
    except Exception as e:
        print(f"❌ Analytics computation error: {e}")
        return {"error": f"Analytics computation failed: {e}"}

    # ------------------ 5️⃣ Build enhanced dataframe ------------------
    df["spread"] = spread
    df["zscore"] = zscore
    df["rolling_corr"] = rolling_corr
    df["rolling_beta"] = rolling_beta
    df["volatility"] = volatility

    # Generate positions & PnL
    df["position"] = np.select(
        [df["zscore"] > 2, df["zscore"] < -2],
        [-1, 1],
        default=0,
    )
    df["pnl"] = (df["spread"].diff() * df["position"].shift(1)).fillna(0).cumsum()

    # Log data integrity (professional touch)
    nan_count = df.isna().sum().sum()
    if nan_count > 0:
        print(f"⚠️ Cleaned {nan_count} NaN/inf values in analytics for {symbol_x}-{symbol_y}")

    print(f"📊 Analytics OK: {symbol_x}-{symbol_y}, n={len(df)}, β={hedge_ratio:.3f}")

    # ------------------ 6️⃣ Safe JSON Response ------------------
    return {
        "pair": f"{symbol_x}-{symbol_y}",
        "beta": safe_float(hedge_ratio),
        "volatility": safe_float(df["volatility"].iloc[-1]) if "volatility" in df else None,
        "rolling_corr": safe_float(df["rolling_corr"].iloc[-1]) if "rolling_corr" in df else None,
        "half_life": safe_float(half_life),
        "hurst": safe_float(hurst),
        "adf": {"statistic": safe_float(adf_stat), "p_value": safe_float(adf_p)},
        "window_used": window,
        "data": sanitize_dataframe(df.tail(300)),
    }
