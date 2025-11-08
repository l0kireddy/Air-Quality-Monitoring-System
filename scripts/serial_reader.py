import argparse
# CSV logging removed; Supabase is the canonical sink
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

try:
    import serial
except Exception:
    serial = None

from dotenv import load_dotenv
import os

# load .env from workspace root (two levels up from this script)
# allow users to place a .env file in the project root with defaults
ROOT = Path(__file__).resolve().parents[1]
env_path = ROOT / '.env'
if env_path.exists():
    load_dotenv(env_path)

try:
    from supabase import create_client
except Exception:
    create_client = None

from rolling_filter import RollingFilter
from controller import CONTROLLER
from alerts import send_alert
from predictor import predict_next
from control_api import start_in_thread


LINE_RE = re.compile(
    r"LPG:\s*([0-9]+\.?[0-9]*)\s*ppm.*?Methane:\s*([0-9]+\.?[0-9]*)\s*ppm.*?Propane:\s*([0-9]+\.?[0-9]*)\s*ppm.*?Alcohol:\s*([0-9]+\.?[0-9]*)\s*ppm",
    re.IGNORECASE,
)


def parse_line(line: str):
    m = LINE_RE.search(line)
    if not m:
        return None
    return {
        "LPG": float(m.group(1)),
        "Methane": float(m.group(2)),
        "Propane": float(m.group(3)),
        "Alcohol": float(m.group(4)),
    }


def open_serial(port, baud, timeout=1):
    if serial is None:
        raise RuntimeError("pyserial not installed. See requirements.txt")
    return serial.Serial(port=port, baudrate=baud, timeout=timeout)


# No simulate mode or sample file support: live serial only


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--port", help="serial port (e.g., COM3). If omitted, PORT from .env or env will be used")
    p.add_argument("--baud", type=int, help="baud rate. If omitted, BAUD from .env or env will be used")
    p.add_argument("--rolling-window", type=int, default=0, help="enable rolling filter with given window size (N>1)")
    p.add_argument("--threshold", type=float, default=3.0, help="outlier threshold in std multiples")
    p.add_argument("--no-stdout", action="store_true", help="don't print JSON to stdout")
    p.add_argument("--supabase-url", help="Supabase URL (can be provided via SUPABASE_URL env var)")
    p.add_argument("--supabase-key", help="Supabase anon/service key (can be provided via SUPABASE_KEY env var)")
    p.add_argument("--supabase-table", default="air_quality", help="Supabase table name to insert into")
    args = p.parse_args()

    # determine serial port / baud: CLI -> env/.env -> error
    port = args.port or os.environ.get("PORT")
    baud = args.baud or int(os.environ.get("BAUD") or 9600)
    if not port:
        print("Error: serial port not specified. Set PORT in .env or pass --port", file=sys.stderr)
        sys.exit(2)
    ser = open_serial(port, baud)

    # start control API in background (reads/writes CONTROLLER)
    api_host = os.environ.get("CONTROL_HOST", "127.0.0.1")
    api_port = int(os.environ.get("CONTROL_PORT", "8000"))
    start_in_thread(api_host, api_port)
    print(f"Started control API on http://{api_host}:{api_port}")

    filters = {}
    gases = ["LPG", "Methane", "Propane", "Alcohol"]
    if args.rolling_window and args.rolling_window > 1:
        for g in gases:
            filters[g] = RollingFilter(window=args.rolling_window, threshold=args.threshold)
    else:
        filters = None

    # Supabase client (optional)
    supabase_url = args.supabase_url or os.environ.get("SUPABASE_URL")
    supabase_key = args.supabase_key or os.environ.get("SUPABASE_KEY")
    supabase_table = args.supabase_table or os.environ.get("SUPABASE_TABLE") or "air_quality"
    supabase_client = None
    if supabase_url and supabase_key:
        if create_client is None:
            print("Supabase client not installed. Please install packages from requirements.txt", file=sys.stderr)
        else:
            try:
                supabase_client = create_client(supabase_url, supabase_key)
            except Exception as e:
                print("Failed to create Supabase client:", e, file=sys.stderr)

    # start Supabase control polling (if supabase client available)
    control_table = os.environ.get("SUPABASE_CONTROL_TABLE") or "fog_control"
    if supabase_client is not None:
        from supabase_control import start_polling as start_supabase_poll

        def _handle_control(row: dict) -> bool:
            # expected row: {id, command, payload}
            cmd = row.get("command")
            payload = row.get("payload") or {}
            try:
                if cmd == "set_filter":
                    CONTROLLER.set_filter(bool(payload.get("enabled")))
                elif cmd == "set_supabase":
                    CONTROLLER.set_supabase(bool(payload.get("enabled")))
                elif cmd == "set_window":
                    CONTROLLER.set_rolling_window(int(payload.get("window")))
                elif cmd == "set_threshold":
                    CONTROLLER.set_threshold(float(payload.get("threshold")))
                else:
                    print(f"Unknown control command: {cmd}")
                    return False
                print(f"Applied control command: {cmd} -> {payload}")
                return True
            except Exception as e:
                print("Error applying control command:", e, file=sys.stderr)
                return False

        start_supabase_poll(supabase_client, control_table=control_table, handler=_handle_control, interval=int(os.environ.get("CONTROL_POLL_INTERVAL", "5")))
        print("Started Supabase control polling on table:", control_table)

    # CSV logging removed - data is pushed to Supabase (or printed to stdout)
    csv_file = None
    csv_writer = None

    # small in-memory history for each gas used by predictor
    history = {g: [] for g in gases}

    try:
        while True:
            try:
                raw = ser.readline().decode(errors="ignore").strip()
            except Exception as e:
                # fallback: small sleep, continue
                print("Serial read error:", e, file=sys.stderr)
                time.sleep(0.5)
                continue

            if not raw:
                continue

            parsed = parse_line(raw)
            if parsed is None:
                # ignore non-matching lines, but could print for debugging
                # print("unparsed:", raw, file=sys.stderr)
                continue

            ts = datetime.utcnow().isoformat() + "Z"

            # read controller state for filtering and thresholds
            if CONTROLLER.enable_filter and CONTROLLER.rolling_window:
                # if controller set a window, ensure filters reflect it
                if not filters or any(f.window != CONTROLLER.rolling_window for f in (filters.values() if filters else [])):
                    # rebuild filters with controller window
                    filters = {g: RollingFilter(window=CONTROLLER.rolling_window, threshold=CONTROLLER.threshold) for g in gases}
                cleaned = {g: filters[g].filter(parsed[g]) for g in gases}
            elif CONTROLLER.enable_filter and args.rolling_window and args.rolling_window > 1:
                cleaned = {g: filters[g].filter(parsed[g]) for g in gases}
            else:
                cleaned = parsed

            out = {"timestamp": ts, **cleaned}

            if not args.no_stdout:
                print(json.dumps(out), flush=True)

            # CSV logging removed - data is pushed to Supabase (or printed to stdout)

            # update history and run prediction + alert checks
            for g in gases:
                h = history[g]
                h.append(cleaned[g])
                # keep up to last 60 samples (one minute at 1 Hz)
                if len(h) > 120:
                    h.pop(0)

            # send to supabase if configured in controller
            if CONTROLLER.enable_supabase and supabase_client is not None:
                try:
                    payload = {
                        "timestamp": ts,
                        "lpg": cleaned["LPG"],
                        "methane": cleaned["Methane"],
                        "propane": cleaned["Propane"],
                        "alcohol": cleaned["Alcohol"],
                    }
                    res = supabase_client.table(supabase_table).insert(payload).execute()
                    if hasattr(res, "status_code") and res.status_code >= 400:
                        print(f"Supabase insert failed: {res}", file=sys.stderr)
                except Exception as e:
                    print("Supabase insert error:", e, file=sys.stderr)

            # threshold-based alerting on current readings
            for g in gases:
                thr = CONTROLLER.threshold
                if abs(cleaned[g]) > 0 and cleaned[g] > thr * (history[g][-2] if len(history[g])>=2 else 1e-6):
                    # simplistic check: if sudden increase relative to previous sample beyond threshold*prev
                    send_alert(f"{g} sudden increase", {"value": cleaned[g], "gas": g, "timestamp": ts})

            # 1-minute-ahead prediction (placeholder mean predictor)
            preds = {}
            for g in gases:
                # predict one step ahead (assumes ~1 sample/sec so horizon=1 -> next second)
                try:
                    preds[g] = predict_next(history[g][-60:], method=os.environ.get('PREDICTOR_METHOD', 'holt'), horizon=int(os.environ.get('PREDICTOR_HORIZON', '1')))
                except Exception:
                    # fallback to mean predictor if prediction fails
                    preds[g] = predict_next(history[g][-60:], method='mean')
            # simple predicted threshold alert
            for g in gases:
                if preds[g] is not None and preds[g] > CONTROLLER.threshold:
                    send_alert(f"{g} predicted to exceed threshold", {"predicted": preds[g], "gas": g, "timestamp": ts})
            # optional: write predictions to Supabase prediction table
            pred_table = os.environ.get('SUPABASE_PREDICTION_TABLE') or 'predictions'
            if CONTROLLER.enable_supabase and supabase_client is not None:
                try:
                    pred_payload = {
                        'timestamp': ts,
                        'predicted_lpg': preds.get('LPG'),
                        'predicted_methane': preds.get('Methane'),
                        'predicted_propane': preds.get('Propane'),
                        'predicted_alcohol': preds.get('Alcohol'),
                        'method': os.environ.get('PREDICTOR_METHOD', 'holt')
                    }
                    # attempt insert (older/newer supabase client variations)
                    try:
                        res = supabase_client.table(pred_table).insert(pred_payload).execute()
                        if hasattr(res, 'status_code') and res.status_code >= 400:
                            print(f"Supabase prediction insert failed: {res}", file=sys.stderr)
                    except Exception:
                        # some clients return the result directly
                        supabase_client.table(pred_table).insert(pred_payload)
                except Exception as e:
                    print('Supabase prediction insert error:', e, file=sys.stderr)

    except KeyboardInterrupt:
        print("Exiting...")
    finally:
        if ser:
            ser.close()


if __name__ == "__main__":
    main()
