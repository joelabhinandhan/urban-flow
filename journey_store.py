import json
import os
from datetime import datetime


JOURNEY_FILE = 'journey_times.json'


def save_journey_times(work_days, journey_data):
    """
    Saves journey times for all upcoming shifts to a JSON file.
    This lets the dashboard read them on load.

    work_days = list of shifts [{'date': '14/05', 'shift': '9-17', ...}]
    journey_data = dict of journey times keyed by date
    """
    try:
        data = {}
        for day in work_days:
            date_str = day['date']
            if date_str in journey_data:
                journey = journey_data[date_str]
                # Convert date to full format for comparison
                day_num, month_num = map(int, date_str.split('/'))
                year = datetime.now().year
                full_date = f"{day_num:02d}/{month_num:02d}/{year}"
                data[full_date] = {
                    'shift': day['shift'],
                    'get_ready': journey.get('get_ready', '--:--'),
                    'leave_home': journey.get('leave_home', '--:--'),
                    'bus_departure': journey.get('bus_departure', '--:--'),
                    'luas_departure': journey.get('luas_departure', '--:--'),
                    'work_arrival': journey.get('work_arrival', '--:--'),
                }

        with open(JOURNEY_FILE, 'w') as f:
            json.dump(data, f)

        print(f"Journey times saved for {len(data)} days")
        return True

    except Exception as e:
        print(f"Save journey times error: {e}")
        return False


def get_todays_journey():
    """
    Gets journey times for TODAY specifically.
    Returns None if no shift today or no data saved.
    """
    try:
        if not os.path.exists(JOURNEY_FILE):
            return None

        with open(JOURNEY_FILE, 'r') as f:
            data = json.load(f)

        # Get today's date in the same format
        today = datetime.now()
        today_key = today.strftime('%d/%m/%Y')

        if today_key in data:
            return data[today_key]

        return None

    except Exception as e:
        print(f"Get today journey error: {e}")
        return None


def get_journey_for_date(date_str):
    """
    Gets journey times for a specific date.
    date_str = 'DD/MM/YYYY' or 'DD/MM'
    """
    try:
        if not os.path.exists(JOURNEY_FILE):
            return None

        with open(JOURNEY_FILE, 'r') as f:
            data = json.load(f)

        # Try full date first
        if date_str in data:
            return data[date_str]

        # Try adding year
        if len(date_str) == 5:
            year = datetime.now().year
            full_date = f"{date_str}/{year}"
            if full_date in data:
                return data[full_date]

        return None

    except Exception as e:
        print(f"Get journey for date error: {e}")
        return None