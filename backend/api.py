import asyncio
import logging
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
    allow_origins=["*"],  # 🔒 In production, restrict to frontend origin
    allow_methods=["*"],
    allow_headers=["*"],
)

# ============================================================
# 🧾 LOGGING CONFIGURATION
# ============================================================
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("quant_backend")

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
    return json.loads(df.replace([np.inf, -np.inf, np.nan], None).to_json(orient="records"))


# ============================================================
# ⚙️ STARTUP TASKS
# ============================================================
@app.on_event("startup")
async def startup_event():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("✅ Database tables created or verified")

    asyncio.create_task(run_ingestion())
    logger.info("🚀 Binance ingestion started")

@app.on_event("startup")
async def start_resampler():
    """Periodic tick resampling for analytics (1m candle aggregation)."""
    async def loop():
        while True:
            await resample_ticks("1 minute")
            logger.info("⏱️ Resampled 1m tick data")
            await asyncio.sleep(10)
    asyncio.create_task(loop())


# ============================================================
# 📡 BASIC ENDPOINTS
# ============================================================
@app.get("/health")
async def health_check():
    logger.debug("Health check called")
    return {"status": "ok"}


@app.get("/ticks")
async def get_ticks(symbol: str = Query(...), n: int = 100):
    logger.info(f"📡 Fetching last {n} ticks for {symbol}")
    data = await get_recent_ticks(symbol, n)
    if not data:
        logger.warning(f"No tick data found for {symbol}")
        return {"message": f"No data found for {symbol}"}
    logger.info(f"✅ Retrieved {len(data)} ticks for {symbol}")
    return data


@app.get("/ohlc")
async def get_ohlc(symbol: str = Query(...), tf: str = Query("1m"), limit: int = 200):
    logger.info(f"📊 Fetching OHLC for {symbol} [{tf}] limit={limit}")
    async with SessionLocal() as session:
        result = await session.execute(
            select(OHLC)
            .where(OHLC.symbol == symbol, OHLC.timeframe == tf)
            .order_by(OHLC.ts_start.desc())
            .limit(limit)
        )
        rows = result.scalars().all()
        logger.info(f"✅ Retrieved {len(rows)} OHLC rows for {symbol}")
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
    """Compute quantitative analytics between two symbols."""
    logger.info(f"🔍 Starting analytics for {symbol_x}-{symbol_y} (window={window})")

    # ------------------ 1️⃣ Fetch tick data ------------------
    df_x = await get_recent_ticks(symbol_x, 500)
    df_y = await get_recent_ticks(symbol_y, 500)

    if not df_x or not df_y:
        logger.error(f"❌ No tick data for one or both symbols: {symbol_x}, {symbol_y}")
        return {"error": "No tick data available for one or both symbols."}

    df_x, df_y = pd.DataFrame(df_x), pd.DataFrame(df_y)

    # Ensure required columns exist
    for df_name, df_local in [("df_x", df_x), ("df_y", df_y)]:
        missing = [col for col in ["timestamp", "price"] if col not in df_local.columns]
        if missing:
            logger.error(f"🚨 {df_name} missing required columns: {missing}")
            return {"error": f"Tick data missing required columns: {missing}"}

    df_x["timestamp"] = pd.to_datetime(df_x["timestamp"], errors="coerce")
    df_y["timestamp"] = pd.to_datetime(df_y["timestamp"], errors="coerce")

    df_x = df_x.dropna(subset=["timestamp", "price"]).sort_values("timestamp")
    df_y = df_y.dropna(subset=["timestamp", "price"]).sort_values("timestamp")
    logger.info(f"📊 Tick counts — {symbol_x}: {len(df_x)}, {symbol_y}: {len(df_y)}")

    # ------------------ 🔍 Raw Data Diagnostics ------------------
    logger.info("🧾 Raw Data Sample (first 3 rows each):")
    logger.info(f"{symbol_x}:\n{df_x.head(3).to_string(index=False)}")
    logger.info(f"{symbol_y}:\n{df_y.head(3).to_string(index=False)}")

    # Sanity check for valid data
    if df_x["price"].std() == 0 or df_y["price"].std() == 0:
        logger.error("❌ Invalid data: one of the price series is constant or empty.")
        return {"error": "Invalid input, one of the price series is constant or missing."}

    # ------------------ 2️⃣ Align timestamps ------------------
    df = pd.merge_asof(
        df_x,
        df_y,
        on="timestamp",
        direction="nearest",
        tolerance=pd.Timedelta("2m"),  # relaxed tolerance for small datasets
        suffixes=("_x", "_y"),
    ).dropna(subset=["price_x", "price_y"]).drop_duplicates(subset=["timestamp"])

    logger.info(f"🧩 Aligned {len(df)} merged data points for {symbol_x}-{symbol_y}")

    # Check if alignment produced empty data
    if len(df) == 0:
        logger.warning("⚠️ No aligned data available after merge_asof")
        return {"error": "No aligned data available."}

    # ------------------ 3️⃣ Adjust window ------------------
    if len(df) < window:
        new_window = max(20, len(df) // 2)
        logger.warning(f"⚠️ Only {len(df)} valid points — reducing window to {new_window}")
        window = new_window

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
        logger.exception("❌ Analytics computation error")
        return {"error": f"Analytics computation failed: {e}"}

    # ------------------ 5️⃣ Build enhanced dataframe ------------------
    df["spread"] = spread
    df["zscore"] = zscore
    df["rolling_corr"] = rolling_corr
    df["rolling_beta"] = rolling_beta
    df["volatility"] = volatility

    df["position"] = np.select(
        [df["zscore"] > 2, df["zscore"] < -2],
        [-1, 1],
        default=0,
    )
    df["pnl"] = (df["spread"].diff() * df["position"].shift(1)).fillna(0).cumsum()

    nan_count = df.isna().sum().sum()
    if nan_count > 0:
        logger.warning(f"⚠️ Cleaned {nan_count} NaN/inf values for {symbol_x}-{symbol_y}")

    # ------------------ 🧠 Raw Analytics Diagnostics ------------------
    logger.info("🧠 Processed Data Sample (last 3 rows):")
    logger.info(df.tail(3).to_string(index=False))

    # Check for invalid timestamps or empty fields
    if df["timestamp"].isna().any():
        logger.warning("⚠️ Found NaT timestamps in merged dataframe.")
    if df["price_x"].isna().all() or df["price_y"].isna().all():
        logger.error("🚨 All price_x or price_y values are NaN after merge.")

    
    # ------------------ 6️⃣ Safe JSON Response ------------------
    def sanitize_dataframe(df: pd.DataFrame):
        """Convert NaN/inf to None and preserve timestamps for JSON."""
        clean_df = df.replace([np.inf, -np.inf], np.nan)
        for col in clean_df.columns:
            if clean_df[col].dtype.kind in "fiu":
                clean_df[col] = clean_df[col].astype(float).round(6)
        
        df = df.drop_duplicates(subset=["timestamp"]).sort_values("timestamp")

        return json.loads(clean_df.to_json(orient="records", date_format="iso"))

    response = {
        "pair": f"{symbol_x}-{symbol_y}",
        "beta": safe_float(hedge_ratio),
        "volatility": safe_float(df["volatility"].iloc[-1]) if "volatility" in df else None,
        "rolling_corr": safe_float(df["rolling_corr"].iloc[-1]) if "rolling_corr" in df else None,
        "half_life": safe_float(half_life),
        "hurst": safe_float(hurst),
        "adf": {"statistic": safe_float(adf_stat), "p_value": safe_float(adf_p)},
        "window_used": window,
        "n_points": len(df),
        "data": sanitize_dataframe(df.tail(300)),
    }

    logger.info(f"✅ /analytics response prepared — {len(response['data'])} records")
    return response
