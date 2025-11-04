# backend/config.py
import os
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # PostgreSQL
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL",
        "postgresql+asyncpg://quantuser:quantpass@localhost:5432/quantdb"
    )

    # Redis
    REDIS_URL: str = os.getenv("REDIS_URL", "redis://localhost:6379")

    # Binance WebSocket endpoint
    BINANCE_WS_BASE: str = "wss://fstream.binance.com/ws"

    # Default symbols to stream
    SYMBOLS: list[str] = ["btcusdt", "ethusdt"]

    # Sampling intervals (1s, 1m, 5m)
    RESAMPLE_INTERVALS: list[str] = ["1s", "1m", "5m"]

settings = Settings()
