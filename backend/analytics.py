# backend/analytics.py
import numpy as np
import pandas as pd
from statsmodels.regression.linear_model import OLS
from statsmodels.tsa.stattools import adfuller
from sklearn.linear_model import LinearRegression


def compute_hedge_ratio(x, y):
    """OLS hedge ratio between two price series."""
    x = np.array(x).reshape(-1, 1)
    y = np.array(y)
    model = LinearRegression().fit(x, y)
    return model.coef_[0]


def compute_spread(x, y, hedge_ratio):
    """Compute spread = y - beta * x."""
    return y - hedge_ratio * x


def compute_zscore(series):
    """Standardized z-score for mean reversion signals."""
    return (series - series.mean()) / series.std(ddof=0)


def compute_rolling_corr(x, y, window=60):
    """Rolling correlation to track co-movement over time."""
    return x.rolling(window).corr(y)


def compute_half_life(spread):
    """Estimate mean reversion half-life."""
    spread_lag = spread.shift(1).fillna(method="bfill")
    delta = spread - spread_lag
    beta = np.polyfit(spread_lag, delta, 1)[0]
    if beta == 0:
        return np.nan
    half_life = -np.log(2) / beta
    return abs(half_life)


def compute_rolling_beta(x, y, window=60):
    """Rolling regression beta."""
    betas = []
    for i in range(len(x)):
        if i < window:
            betas.append(np.nan)
            continue
        x_window = x[i-window:i].values.reshape(-1, 1)
        y_window = y[i-window:i].values
        model = LinearRegression().fit(x_window, y_window)
        betas.append(model.coef_[0])
    return pd.Series(betas, index=x.index)


def compute_volatility(series, window=60):
    """Rolling volatility (annualized)."""
    returns = series.pct_change()
    vol = returns.rolling(window).std() * np.sqrt(window)
    return vol


def compute_hurst(series):
    """Estimate Hurst exponent (market regime indicator)."""
    lags = range(2, 100)
    tau = [np.sqrt(np.std(np.subtract(series[lag:], series[:-lag]))) for lag in lags]
    reg = np.polyfit(np.log(lags), np.log(tau), 1)
    hurst = reg[0] * 2.0
    return hurst


def adf_test(series):
    """ADF test for stationarity (mean reversion check)."""
    result = adfuller(series.dropna())
    return result[0], result[1]  # stat, p-value
