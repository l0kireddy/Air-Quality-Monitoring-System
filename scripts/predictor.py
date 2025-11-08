"""Prediction utilities.

This module implements tiny, CPU-friendly predictors suitable for a fog node.
Options implemented:
- mean: simple mean of the history
- ewma: exponential weighted moving average (one-step ahead)
- holt: Holt's linear method (double exponential smoothing) for trend
- linreg: simple linear regression on recent samples and project forward

All methods are deterministic, zero-dependency (pure Python), and fast.
They are designed for short-history, short-horizon predictions (1-step by default).
"""
from typing import List, Optional
import math


def predict_next_mean(history: List[float]) -> float:
    """Predict next value as the mean of history (fallback predictor)."""
    if not history:
        return 0.0
    return sum(history) / len(history)


def predict_next_ewma(history: List[float], alpha: float = 0.3) -> float:
    """Simple EWMA one-step forecast. alpha in (0,1]."""
    if not history:
        return 0.0
    s = history[0]
    for x in history[1:]:
        s = alpha * x + (1 - alpha) * s
    # forecast next value equals last EWMA
    return s


def predict_next_holt(history: List[float], alpha: float = 0.4, beta: float = 0.2, horizon: int = 1) -> float:
    """Holt's linear method: level and trend. Returns forecast at given horizon."""
    n = len(history)
    if n == 0:
        return 0.0
    if n == 1:
        return history[0]
    # initialize level and trend
    l = history[0]
    b = history[1] - history[0]
    for i in range(1, n):
        x = history[i]
        last_l = l
        l = alpha * x + (1 - alpha) * (l + b)
        b = beta * (l - last_l) + (1 - beta) * b
    return l + b * horizon


def predict_next_linreg(history: List[float], horizon: int = 1) -> float:
    """Simple linear regression (least-squares) on index->value. Projects horizon steps ahead."""
    n = len(history)
    if n == 0:
        return 0.0
    if n == 1:
        return history[0]
    xs = list(range(n))
    ys = history
    x_mean = sum(xs) / n
    y_mean = sum(ys) / n
    num = sum((xs[i] - x_mean) * (ys[i] - y_mean) for i in range(n))
    den = sum((xs[i] - x_mean) ** 2 for i in range(n))
    if den == 0:
        slope = 0.0
    else:
        slope = num / den
    intercept = y_mean - slope * x_mean
    return intercept + slope * (n - 1 + horizon)


def predict_next(values: List[float], method: str = "holt", horizon: int = 1, **kwargs) -> Optional[float]:
    """Generic predictor interface.

    Args:
        values: recent history (oldest -> newest)
        method: 'mean'|'ewma'|'holt'|'linreg'
        horizon: steps ahead to predict (integer)
        kwargs: method-specific params (alpha, beta, etc.)
    Returns:
        predicted value (float) or None if unknown method
    """
    if method == "mean":
        return predict_next_mean(values)
    if method == "ewma":
        return predict_next_ewma(values, alpha=kwargs.get("alpha", 0.3))
    if method == "holt":
        return predict_next_holt(values, alpha=kwargs.get("alpha", 0.4), beta=kwargs.get("beta", 0.2), horizon=horizon)
    if method == "linreg":
        return predict_next_linreg(values, horizon=horizon)
    raise ValueError(f"Unknown prediction method: {method}")


if __name__ == "__main__":
    # tiny self-test
    seq = [1, 1.1, 1.2, 1.15, 1.18, 1.2]
    print('mean', predict_next(seq, method='mean'))
    print('ewma', predict_next(seq, method='ewma'))
    print('holt', predict_next(seq, method='holt'))
    print('linreg', predict_next(seq, method='linreg'))
