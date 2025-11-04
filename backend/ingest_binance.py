# backend/ingest_binance.py
import asyncio
import json
import datetime
import websockets
import traceback
from backend.config import settings
from backend.storage import save_tick, cache_tick


async def stream_symbol(symbol):
    """
    Connects to Binance WebSocket stream for a given symbol and ingests trades.
    Includes automatic reconnection and detailed logging.
    """
    url = f"{settings.BINANCE_WS_BASE}/{symbol}@trade"

    while True:  # keep retrying forever
        try:
            #print(f"🌐 Connecting to Binance stream for {symbol} at {url} ...")
            async with websockets.connect(url, ping_interval=20, ping_timeout=20) as ws:
                #print(f"✅ Connected to Binance for {symbol}")

                async for message in ws:
                    data = json.loads(message)
                    if data.get("e") != "trade":
                        continue

                    tick = {
                        "symbol": symbol,
                        "timestamp": datetime.datetime.utcfromtimestamp(data["T"] / 1000),
                        "price": float(data["p"]),
                        "qty": float(data["q"]),
                    }

                    # Log tick info to stdout
                    #print(f"[{symbol.upper()}] {tick['timestamp']} | Price: {tick['price']} | Qty: {tick['qty']}")

                    # Store in Redis + Postgres
                    try:
                        await cache_tick(tick)
                        await save_tick(tick)
                        #print(f"💾 Tick cached + saved for {symbol}")
                    except Exception as db_err:
                        #print(f"❌ [DB ERROR] Failed to save tick for {symbol}: {db_err}")
                        traceback.print_exc()

        except websockets.ConnectionClosed:
            #print(f"⚠️  WebSocket closed for {symbol}, reconnecting in 5s...")
            await asyncio.sleep(5)

        except Exception as e:
            #print(f"❌ [ERROR] {symbol} stream crashed: {e}")
            traceback.print_exc()
            await asyncio.sleep(5)


async def run_ingestion():
    """
    Launch concurrent Binance streams for all symbols.
    """
    #print(f"🚀 Starting ingestion for symbols: {settings.SYMBOLS}")
    tasks = [asyncio.create_task(stream_symbol(s)) for s in settings.SYMBOLS]
    await asyncio.gather(*tasks)


if __name__ == "__main__":
    asyncio.run(run_ingestion())
