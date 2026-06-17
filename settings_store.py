import json
import os

SETTINGS_FILE = 'dashboard_settings.json'

DEFAULT_SETTINGS = {
    'theme': 'green',
    'dark_mode': False,
    'quote_style': 'rajinikanth',
    'weekly_goal_hours': 20,
    'payday_reference': None,
    'pay_frequency': 'weekly',
    'alerts_enabled': {
        'morning': True,
        'leave_now': True,
        'rain': True
    }
}


def save_settings(settings):
    """Saves dashboard settings to a file so they survive restarts."""
    try:
        with open(SETTINGS_FILE, 'w', encoding='utf-8') as f:
            json.dump(settings, f)
        return True
    except Exception as e:
        print(f"Save settings error: {e}")
        return False


def load_settings():
    """Loads saved dashboard settings. Returns defaults if no file exists."""
    try:
        if os.path.exists(SETTINGS_FILE):
            with open(SETTINGS_FILE, 'r', encoding='utf-8') as f:
                saved = json.load(f)
                # Merge with defaults in case new settings were added
                return {**DEFAULT_SETTINGS, **saved}
        return DEFAULT_SETTINGS.copy()
    except Exception as e:
        print(f"Load settings error: {e}")
        return DEFAULT_SETTINGS.copy()