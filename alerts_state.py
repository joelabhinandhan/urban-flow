import json
import os
from datetime import datetime, timedelta

ALERTS_FILE = 'alerts_state.json'


def _load():
    if os.path.exists(ALERTS_FILE):
        try:
            with open(ALERTS_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception:
            return {}
    return {}


def _save(state):
    try:
        with open(ALERTS_FILE, 'w', encoding='utf-8') as f:
            json.dump(state, f)
    except Exception as e:
        print(f"Save alerts state error: {e}")


def was_sent(date_str, alert_type):
    state = _load()
    return state.get(date_str, {}).get(alert_type, False)


def mark_sent(date_str, alert_type):
    state = _load()
    state.setdefault(date_str, {})[alert_type] = True
    # prune entries older than 7 days
    cutoff = (datetime.now() - timedelta(days=7)).strftime('%Y-%m-%d')
    state = {d: v for d, v in state.items() if d >= cutoff}
    _save(state)
