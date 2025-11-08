"""Runtime controller singleton for fog node settings.

Holds toggles that the control API can update and the serial reader reads.
"""
from dataclasses import dataclass, field
from threading import Lock
from typing import Optional


@dataclass
class ControllerState:
    lock: Lock = field(default_factory=Lock, repr=False)
    enable_filter: bool = True
    enable_supabase: bool = True
    rolling_window: Optional[int] = None
    threshold: float = 3.0
    alert_webhook: Optional[str] = None

    def set_filter(self, enabled: bool):
        with self.lock:
            self.enable_filter = bool(enabled)

    def set_supabase(self, enabled: bool):
        with self.lock:
            self.enable_supabase = bool(enabled)

    def set_rolling_window(self, window: Optional[int]):
        with self.lock:
            self.rolling_window = int(window) if window is not None else None

    def set_threshold(self, thr: float):
        with self.lock:
            self.threshold = float(thr)


# module-level singleton
CONTROLLER = ControllerState()
