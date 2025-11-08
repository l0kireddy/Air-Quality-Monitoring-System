"""Lightweight rolling mean filter with outlier replacement.

Usage:
    f = RollingFilter(window=5, threshold=3.0)
    out = f.filter(value)

Behavior:
 - Maintains a sliding window of recent values.
 - Calculates mean and std for the window.
 - If a new value deviates from the mean by more than threshold*std, it is considered an outlier
   and replaced by the current window mean (if enough samples exist). Otherwise it is returned unchanged.
"""
from collections import deque
import math
import numpy as np


class RollingFilter:
    def __init__(self, window: int = 5, threshold: float = 3.0):
        if window < 1:
            raise ValueError("window must be >= 1")
        self.window = window
        self.threshold = float(threshold)
        self.buf = deque(maxlen=window)

    def _stats(self):
        arr = np.array(self.buf, dtype=float)
        mean = float(arr.mean())
        std = float(arr.std(ddof=0))  # population std, small windows
        return mean, std

    def filter(self, value: float) -> float:
        """Add value and return filtered value (possibly replaced by rolling mean).

        If not enough samples yet (len < window), just append and return raw value.
        """
        try:
            v = float(value)
        except Exception:
            raise

        if len(self.buf) < self.window:
            # Not enough samples to decide; add and pass through
            self.buf.append(v)
            return v

        mean, std = self._stats()
        # if std is zero (flat window), any deviance is significant: treat accordingly
        dev = abs(v - mean)
        if std == 0:
            outlier = dev > 0
        else:
            outlier = dev > (self.threshold * std)

        if outlier:
            # replace with mean (do not append the outlier into the window)
            corrected = mean
            # but we append the corrected value to keep rolling behavior stable
            self.buf.append(corrected)
            return corrected
        else:
            self.buf.append(v)
            return v


if __name__ == "__main__":
    # quick self-test
    f = RollingFilter(window=3, threshold=2.0)
    data = [10, 11, 12, 200, 13, 11]
    for x in data:
        print(x, '->', f.filter(x))
