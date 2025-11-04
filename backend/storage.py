# backend/storage.py
import json
import asyncio
from datetime import datetime
import redis.asyncio as aioredis
from sqlalchemy import select, text, func
from backend.models import Tick, OHLC, SessionLocal
from backend.config import settings

redis = None


# -----------------------------------------------------------------------------
# 🔹 Redis connection
# -----------------------------------------------------------------------------
async def get_redis():
    """Initialize global Redis client."""
    global redis
    if not redis:
        redis = await aioredis.from_url(settings.REDIS_URL, decode_responses=True)
    return redis


# -----------------------------------------------------------------------------
# 🔹 Save incoming tick to Postgres
# -----------------------------------------------------------------------------
async def save_tick(tick_data):
    async with SessionLocal() as session:
        tick = Tick(
            symbol=tick_data["symbol"],
            timestamp=tick_data["timestamp"],
            price=tick_data["price"],
            qty=tick_data["qty"],
        )
        session.add(tick)
        await session.commit()


# -----------------------------------------------------------------------------
# 🔹 Cache tick data in Redis (for faster live retrieval)
# -----------------------------------------------------------------------------
async def cache_tick(tick_data):
    redis_client = await get_redis()
    key = f"ticks:{tick_data['symbol']}"

    safe_tick = tick_data.copy()
    if isinstance(safe_tick.get("timestamp"), datetime):
        safe_tick["timestamp"] = safe_tick["timestamp"].isoformat()

    await redis_client.lpush(key, json.dumps(safe_tick))
    await redis_client.ltrim(key, 0, 999)  # keep last 1000 ticks


# -----------------------------------------------------------------------------
# 🔹 Retrieve recent ticks from Redis
# -----------------------------------------------------------------------------
async def get_recent_ticks(symbol, n=100):
    """Fetch last n ticks for a symbol from Redis."""
    redis_client = await get_redis()
    key = f"ticks:{symbol}"
    ticks = await redis_client.lrange(key, 0, n - 1)
    return [json.loads(t) for t in ticks]


# -----------------------------------------------------------------------------
# 🔹 Resample ticks into OHLC candles
# -----------------------------------------------------------------------------
# backend/storage.py


from backend.models import OHLC, SessionLocal

# backend/storage.py
from sqlalchemy import text

async def resample_ticks(timeframe="1m"):
    """
    Aggregate tick data into OHLC for given timeframe.
    """

    # Map timeframe to PostgreSQL valid units
    tf_map = {
        "1s": "second",
        "1m": "minute",
        "5m": "minute",  # we'll handle grouping separately if you want 5m candles
        "1h": "hour",
        "1d": "day"
    }
    unit = tf_map.get(timeframe, "minute")

    async with SessionLocal() as session:
        # SQL text query for aggregation
        query = text(f"""
            SELECT
                symbol,
                date_trunc(:unit, timestamp) AS bucket,
                (ARRAY_AGG(price ORDER BY timestamp ASC))[1] AS open,
                MAX(price) AS high,
                MIN(price) AS low,
                (ARRAY_AGG(price ORDER BY timestamp DESC))[1] AS close,
                SUM(qty) AS volume
            FROM ticks
            GROUP BY symbol, bucket
            ORDER BY bucket;
        """)

        result = await session.execute(query, {"unit": unit})
        rows = result.fetchall()

        for row in rows:
            ohlc = OHLC(
                symbol=row.symbol,
                timeframe=timeframe,
                ts_start=row.bucket,
                open=row.open,
                high=row.high,
                low=row.low,
                close=row.close,
                volume=row.volume,
            )
            session.add(ohlc)

        await session.commit()
        print(f"[AGG] ✅ {len(rows)} candles aggregated for {timeframe}")
