"""Poll Supabase control table and apply commands via a provided handler.

Design:
- Frontend or admin writes rows into a control table (e.g., `fog_control`).
- Row fields: id, timestamp, command, payload (json), processed_at (nullable), processed_by (nullable).
- Fog node polls for unprocessed rows, calls a handler function for each, then marks the row processed.

This avoids exposing the fog node control API to the public web: the frontend writes commands to Supabase (secure), and the fog node securely polls Supabase.
"""
import threading
import time
import traceback
from datetime import datetime
import socket
from typing import Callable, Any


def start_polling(supabase_client, control_table: str = "fog_control", handler: Callable[[dict], bool] = None, interval: int = 5, node_id: str = None):
    """Start a background thread that polls `control_table` for unprocessed commands.

    handler(row) should apply the command and return True if processing succeeded.
    """
    if node_id is None:
        node_id = socket.gethostname()

    def _poll_loop():
        while True:
            try:
                # fetch unprocessed rows (processed_at is null)
                # Avoid using client-side order() which has inconsistent signatures across versions.
                # Instead fetch a page and sort locally by timestamp if present.
                res = supabase_client.table(control_table).select("*").is_("processed_at", None).limit(50).execute()
                rows = None
                if hasattr(res, "data"):
                    rows = res.data
                elif isinstance(res, dict):
                    rows = res.get("data", [])
                else:
                    rows = []

                # sort rows by timestamp or id to process oldest first
                try:
                    rows = sorted(rows, key=lambda r: (r.get("timestamp") or r.get("id")))
                except Exception:
                    pass

                for row in rows:
                    try:
                        ok = False
                        if handler:
                            ok = bool(handler(row))
                        # mark processed regardless to avoid reprocessing loops; include success flag
                        processed_at = datetime.utcnow().isoformat() + "Z"
                        update_payload = {"processed_at": processed_at, "processed_by": node_id, "processed_ok": bool(ok)}
                        supabase_client.table(control_table).update(update_payload).eq("id", row.get("id")).execute()
                    except Exception:
                        traceback.print_exc()
                # sleep before next poll
            except Exception:
                traceback.print_exc()
            time.sleep(interval)

    t = threading.Thread(target=_poll_loop, daemon=True)
    t.start()
    return t
