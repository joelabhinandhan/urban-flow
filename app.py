import os
import json
import socket
import calendar
from datetime import datetime, date, timedelta
from flask import Flask, render_template, request, jsonify, session
from flask_socketio import SocketIO, emit
from werkzeug.utils import secure_filename
from config import (
    DASHBOARD_PORT, YOUR_NAME, WORKPLACE, HOURLY_RATE, RELEVANT_BUS_ROUTES
)

from services.weather_service import get_current_weather, get_hourly_forecast
from services.bus_service import get_live_buses, should_leave_now
from services.claude_service import read_roster_image, calculate_bus_times
from services.maps_service import get_live_journey_time
from services.calendar_service import (
    add_week_to_calendar, get_upcoming_shifts, get_todays_shift,
    get_shifts_for_month, delete_shift_from_calendar
)
from services.sheets_service import (
    add_week_to_sheets, get_monthly_summary, get_spreadsheet_link,
    get_shifts_in_range, get_summary_for_month, get_all_shift_rows
)
from services.tax_service import estimate_net_pay
from services.shift_utils import correct_stale_shift_start
from services.sports_service import (
    get_sports_ticker, get_f1_next_race, get_fifa_world_cup_status, get_world_cup_fixtures
)
from journey_store import save_journey_times, get_todays_journey
from settings_store import save_settings, load_settings

app = Flask(__name__)
app.secret_key = os.urandom(24)
socketio = SocketIO(app, cors_allowed_origins="*")


@app.after_request
def add_ngrok_header(response):
    response.headers['ngrok-skip-browser-warning'] = 'true'
    return response

UPLOAD_FOLDER = 'uploads'
STATIC_FOLDER = 'static'
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(STATIC_FOLDER, exist_ok=True)

NGROK_URL_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ngrok_url.json')
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024

ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}


def get_weather_icon(desc):
    if not desc: return '🌤️'
    d = desc.lower()
    if 'thunder' in d: return '⛈️'
    if 'drizzle' in d: return '🌦️'
    if 'rain' in d: return '🌧️'
    if 'snow' in d: return '❄️'
    if 'mist' in d or 'fog' in d: return '🌫️'
    if 'clear' in d: return '☀️'
    if 'few clouds' in d: return '🌤️'
    if 'scattered' in d: return '⛅'
    if 'broken' in d or 'overcast' in d: return '☁️'
    if 'cloud' in d: return '⛅'
    return '🌤️'

app.jinja_env.globals['get_weather_icon'] = get_weather_icon


def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def get_local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('8.8.8.8', 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except:
        return 'localhost'

def get_ngrok_url():
    """Reads the public ngrok URL written by run.py's tunnel thread, if any."""
    try:
        with open(NGROK_URL_FILE) as f:
            return json.load(f).get('url')
    except Exception:
        return None


# ════════════════════════════════════════
# NEW: Helper functions for new features
# ════════════════════════════════════════

def get_next_shift_countdown():
    """
    Gets the next upcoming shift and calculates countdown.
    Returns days, hours, minutes until next shift.
    """
    try:
        upcoming = get_upcoming_shifts()
        if not upcoming:
            return None

        now = datetime.now()
        for event in upcoming:
            start_str = event.get('start', '')
            end_str = event.get('end', '')
            if len(start_str) >= 16:
                try:
                    # Parse datetime like '2026-05-14T09:00:00+01:00'
                    # Remove timezone offset for simple parsing
                    clean = start_str[:19]
                    shift_dt = datetime.fromisoformat(clean)

                    if len(end_str) >= 16:
                        end_dt = datetime.fromisoformat(end_str[:19])
                        shift_dt = correct_stale_shift_start(shift_dt, end_dt)

                    if shift_dt > now:
                        diff = shift_dt - now
                        total_seconds = int(diff.total_seconds())
                        days = diff.days
                        hours = (total_seconds % 86400) // 3600
                        minutes = (total_seconds % 3600) // 60

                        return {
                            'date': shift_dt.strftime('%A %d %B'),
                            'time': shift_dt.strftime('%H:%M'),
                            'days': days,
                            'hours': hours,
                            'minutes': minutes,
                            'total_hours': round(total_seconds / 3600, 1)
                        }
                except:
                    continue
        return None
    except Exception as e:
        print(f"Next shift countdown error: {e}")
        return None


def get_weekly_hours_data():
    """
    Gets hours worked per day for the last 4 weeks from Sheets.
    Used for the hours chart.
    """
    try:
        from services.sheets_service import get_spreadsheet_id, get_sheets_service
        service = get_sheets_service()
        if not service:
            return []

        spreadsheet_id = get_spreadsheet_id()
        if not spreadsheet_id:
            return []

        result = service.spreadsheets().values().get(
            spreadsheetId=spreadsheet_id,
            range='Shifts!A:C'
        ).execute()

        rows = result.get('values', [])
        if len(rows) <= 1:
            return []

        # Get last 8 shifts
        data = []
        seen = set()
        for row in rows[1:]:
            if len(row) >= 3:
                try:
                    date_str = row[0]
                    shift = row[1] if len(row) > 1 else ''
                    hours = float(row[2]) if row[2] else 0
                    key = f"{date_str}_{shift}"
                    if key not in seen:
                        seen.add(key)
                        # Parse date
                        parts = date_str.split('/')
                        if len(parts) >= 3:
                            day = int(parts[0])
                            month = int(parts[1])
                            label = f"{day:02d}/{month:02d}"
                            data.append({'date': label, 'hours': hours})
                except:
                    continue

        return data[-8:]  # Last 8 shifts

    except Exception as e:
        print(f"Weekly hours data error: {e}")
        return []


def get_earnings_tracker():
    """
    Gets this month's earnings vs a monthly goal.
    Goal defaults to 40 hours * hourly rate.
    """
    try:
        summary = get_monthly_summary()
        settings = load_settings()

        monthly_goal_hours = settings.get('monthly_goal_hours', 80)
        goal_pay = round(monthly_goal_hours * HOURLY_RATE, 2)

        earned = summary.get('total_pay', 0)
        hours_worked = summary.get('total_hours', 0)
        hours_remaining = max(0, monthly_goal_hours - hours_worked)
        progress_pct = min(100, round((hours_worked / monthly_goal_hours) * 100)) if monthly_goal_hours > 0 else 0

        return {
            'earned': earned,
            'goal_pay': goal_pay,
            'hours_worked': hours_worked,
            'hours_goal': monthly_goal_hours,
            'hours_remaining': hours_remaining,
            'progress_pct': progress_pct,
            'month': summary.get('month', '')
        }
    except Exception as e:
        print(f"Earnings tracker error: {e}")
        return {
            'earned': 0,
            'goal_pay': round(80 * HOURLY_RATE, 2),
            'hours_worked': 0,
            'hours_goal': 80,
            'hours_remaining': 80,
            'progress_pct': 0,
            'month': datetime.now().strftime('%B %Y')
        }


def get_payday_countdown():
    """
    Works out the next payday (based on settings: payday_reference + pay_frequency),
    how much has been earned so far this pay period, and how much is
    still scheduled to be earned before payday.
    """
    settings = load_settings()
    ref_str = settings.get('payday_reference')
    frequency = settings.get('pay_frequency', 'weekly')

    if not ref_str:
        return {'configured': False, 'pay_frequency': frequency}

    try:
        today = date.today()
        ref = datetime.strptime(ref_str, '%Y-%m-%d').date()

        if frequency in ('weekly', 'fortnightly'):
            step = 7 if frequency == 'weekly' else 14
            days_since = (today - ref).days
            cycles = days_since // step
            next_payday = ref + timedelta(days=(cycles + 1) * step)
            if next_payday < today:
                next_payday += timedelta(days=step)
            period_start = next_payday - timedelta(days=step)
        else:  # monthly — anchor on ref's day-of-month
            anchor_day = ref.day
            y, m = today.year, today.month
            last_day = calendar.monthrange(y, m)[1]
            this_month_payday = date(y, m, min(anchor_day, last_day))
            if this_month_payday >= today:
                next_payday = this_month_payday
                py, pm = (y - 1, 12) if m == 1 else (y, m - 1)
            else:
                py, pm = y, m
                ny, nm = (y + 1, 1) if m == 12 else (y, m + 1)
                last_day_next = calendar.monthrange(ny, nm)[1]
                next_payday = date(ny, nm, min(anchor_day, last_day_next))
            last_day_prev = calendar.monthrange(py, pm)[1]
            period_start = date(py, pm, min(anchor_day, last_day_prev))

        days_until = (next_payday - today).days

        period_length = (next_payday - period_start).days
        elapsed = (today - period_start).days
        period_progress_pct = round(min(100, max(0, (elapsed / period_length) * 100))) if period_length > 0 else 0

        earned_so_far = sum(r['pay'] for r in get_shifts_in_range(period_start, today))

        scheduled_pay = 0
        for shift in get_upcoming_shifts():
            shift_date = datetime.fromisoformat(shift['start']).date()
            if today < shift_date <= next_payday:
                start_dt = datetime.fromisoformat(shift['start'])
                end_dt = datetime.fromisoformat(shift['end'])
                hours = (end_dt - start_dt).total_seconds() / 3600
                scheduled_pay += hours * HOURLY_RATE

        return {
            'configured': True,
            'next_payday': next_payday.isoformat(),
            'days_until': days_until,
            'period_start': period_start.isoformat(),
            'period_progress_pct': period_progress_pct,
            'pay_frequency': frequency,
            'earned_so_far': round(earned_so_far, 2),
            'scheduled_pay': round(scheduled_pay, 2),
            'projected_gross': round(earned_so_far + scheduled_pay, 2)
        }
    except Exception as e:
        print(f"Payday countdown error: {e}")
        return {'configured': False, 'pay_frequency': frequency}


def get_weekly_pace_data():
    """
    Compares hours worked so far this ISO week against the weekly goal,
    and projects the final weekly total using scheduled upcoming shifts.
    """
    try:
        settings = load_settings()
        weekly_goal = settings.get('weekly_goal_hours', 20)

        today = date.today()
        monday = today - timedelta(days=today.isoweekday() - 1)
        sunday = monday + timedelta(days=6)

        hours_so_far = sum(r['hours'] for r in get_shifts_in_range(monday, today))

        scheduled_hours = 0
        for shift in get_upcoming_shifts():
            shift_date = datetime.fromisoformat(shift['start']).date()
            if today < shift_date <= sunday:
                start_dt = datetime.fromisoformat(shift['start'])
                end_dt = datetime.fromisoformat(shift['end'])
                scheduled_hours += (end_dt - start_dt).total_seconds() / 3600

        projected_hours = hours_so_far + scheduled_hours
        pace_pct = round(min(100, (hours_so_far / weekly_goal) * 100)) if weekly_goal else 0
        projected_pct = round(min(100, (projected_hours / weekly_goal) * 100)) if weekly_goal else 0

        return {
            'weekly_goal_hours': weekly_goal,
            'hours_so_far': round(hours_so_far, 1),
            'scheduled_hours': round(scheduled_hours, 1),
            'projected_hours': round(projected_hours, 1),
            'pace_pct': pace_pct,
            'projected_pct': projected_pct,
            'week_start': monday.isoformat(),
            'week_end': sunday.isoformat()
        }
    except Exception as e:
        print(f"Weekly pace error: {e}")
        return {
            'weekly_goal_hours': 20, 'hours_so_far': 0, 'scheduled_hours': 0,
            'projected_hours': 0, 'pace_pct': 0, 'projected_pct': 0,
            'week_start': '', 'week_end': ''
        }


def get_streak_data():
    """
    Looks back over the past 8 completed ISO weeks and counts how many
    consecutive weeks (most recent first) met the weekly goal hours.
    """
    try:
        settings = load_settings()
        weekly_goal = settings.get('weekly_goal_hours', 20)

        today = date.today()
        this_monday = today - timedelta(days=today.isoweekday() - 1)

        history = []
        for i in range(1, 9):  # past 8 completed ISO weeks, most-recent first
            week_start = this_monday - timedelta(days=7 * i)
            week_end = week_start + timedelta(days=6)
            week_hours = sum(r['hours'] for r in get_shifts_in_range(week_start, week_end))
            history.append({
                'week_start': week_start.isoformat(),
                'hours': round(week_hours, 1),
                'met_goal': week_hours > 0 and week_hours >= weekly_goal
            })

        current_streak = 0
        for entry in history:
            if entry['met_goal']:
                current_streak += 1
            else:
                break

        history.reverse()  # oldest -> newest for charting
        return {
            'current_streak': current_streak,
            'weekly_goal_hours': weekly_goal,
            'history': history
        }
    except Exception as e:
        print(f"Streak data error: {e}")
        return {'current_streak': 0, 'weekly_goal_hours': 20, 'history': []}


def get_month_comparison():
    """Compares this month's hours/pay so far against last month's."""
    try:
        now = datetime.now()
        current = get_summary_for_month(now.year, now.month)
        py, pm = (now.year - 1, 12) if now.month == 1 else (now.year, now.month - 1)
        previous = get_summary_for_month(py, pm)

        def pct_change(curr, prev):
            if prev == 0:
                return 100 if curr > 0 else 0
            return round(((curr - prev) / prev) * 100)

        return {
            'current_hours': current['total_hours'],
            'previous_hours': previous['total_hours'],
            'hours_change_pct': pct_change(current['total_hours'], previous['total_hours']),
            'current_pay': current['total_pay'],
            'previous_pay': previous['total_pay'],
            'pay_change_pct': pct_change(current['total_pay'], previous['total_pay']),
            'current_month_label': current['month'],
            'previous_month_label': previous['month']
        }
    except Exception as e:
        print(f"Month comparison error: {e}")
        return {
            'current_hours': 0, 'previous_hours': 0, 'hours_change_pct': 0,
            'current_pay': 0, 'previous_pay': 0, 'pay_change_pct': 0,
            'current_month_label': '', 'previous_month_label': ''
        }


def get_net_pay_estimate(payday_data):
    """Wraps estimate_net_pay() using the projected gross from get_payday_countdown()."""
    if not payday_data.get('configured') or payday_data.get('projected_gross', 0) <= 0:
        return None
    return estimate_net_pay(payday_data['projected_gross'], payday_data.get('pay_frequency', 'weekly'))


def get_week_summary_stats(upcoming):
    """
    This week's (Mon-Sun) scheduled hours, estimated earnings and shift
    count, from upcoming shifts.
    """
    try:
        today = date.today()
        monday = today - timedelta(days=today.isoweekday() - 1)
        sunday = monday + timedelta(days=6)

        total_hours = 0
        shift_count = 0
        for shift in (upcoming or []):
            shift_date = datetime.fromisoformat(shift['start']).date()
            if monday <= shift_date <= sunday:
                start_dt = datetime.fromisoformat(shift['start'])
                end_dt = datetime.fromisoformat(shift['end'])
                total_hours += (end_dt - start_dt).total_seconds() / 3600
                shift_count += 1

        return {
            'hours': round(total_hours, 1),
            'earnings': round(total_hours * HOURLY_RATE, 2),
            'shift_count': shift_count
        }
    except Exception as e:
        print(f"Week summary stats error: {e}")
        return {'hours': 0, 'earnings': 0, 'shift_count': 0}


def get_month_summary_stats():
    """
    This month's actual days worked, hours worked and amount earned,
    from completed shifts logged in Sheets.
    """
    try:
        today = date.today()
        month_start = today.replace(day=1)
        rows = get_shifts_in_range(month_start, today)

        days_worked = len({r['date'].date() for r in rows})
        total_hours = sum(r['hours'] for r in rows)
        total_pay = sum(r['pay'] for r in rows)

        return {
            'days_worked': days_worked,
            'hours': round(total_hours, 1),
            'earned': round(total_pay, 2)
        }
    except Exception as e:
        print(f"Month summary stats error: {e}")
        return {'days_worked': 0, 'hours': 0, 'earned': 0}


def get_today_in_sport():
    """Today in Sport feed for the Today's Prep rest-day card: F1, FIFA status, and up to 2 World Cup fixtures."""
    items = []
    try:
        items.append({'text': get_f1_next_race(), 'time': ''})
    except Exception as e:
        print(f"Today in sport F1 error: {e}")

    try:
        items.append({'text': get_fifa_world_cup_status(), 'time': ''})
    except Exception as e:
        print(f"Today in sport FIFA error: {e}")

    try:
        for fixture in get_world_cup_fixtures(2):
            items.append({
                'text': f"⚽ {fixture['home']} vs {fixture['away']}",
                'time': f"{fixture['date_label']} {fixture['time_label']}"
            })
    except Exception as e:
        print(f"Today in sport fixtures error: {e}")

    return items


def get_week_earned_so_far():
    """Sum of pay for COMPLETED shifts from this week's Monday through today."""
    try:
        today = date.today()
        monday = today - timedelta(days=today.isoweekday() - 1)
        rows = get_shifts_in_range(monday, today)
        return round(sum(r['pay'] for r in rows), 2)
    except Exception as e:
        print(f"Week earned so far error: {e}")
        return 0


SPARKLINE_W = 96
SPARKLINE_H = 40


def get_monthly_hours_sparkline():
    """Last 4 ISO weeks (Mon-Sun) of worked hours, as bar geometry for the Hours This Month sparkline."""
    try:
        today = date.today()
        this_monday = today - timedelta(days=today.isoweekday() - 1)

        weekly_hours = []
        for i in range(3, -1, -1):
            week_start = this_monday - timedelta(days=7 * i)
            week_end = week_start + timedelta(days=6)
            rows = get_shifts_in_range(week_start, week_end)
            weekly_hours.append(round(sum(r['hours'] for r in rows), 1))

        max_hours = max(weekly_hours) or 1
        bar_w = SPARKLINE_W / len(weekly_hours)
        bars = []
        for i, hours in enumerate(weekly_hours):
            height = max(round((hours / max_hours) * SPARKLINE_H, 1), 2) if hours > 0 else 2
            bars.append({
                'x': round(i * bar_w + 2, 1),
                'width': round(bar_w - 4, 1),
                'height': height,
                'y': round(SPARKLINE_H - height, 1),
                'hours': hours
            })

        return {'bars': bars, 'width': SPARKLINE_W, 'height': SPARKLINE_H}
    except Exception as e:
        print(f"Monthly hours sparkline error: {e}")
        return {'bars': [], 'width': SPARKLINE_W, 'height': SPARKLINE_H}


IRISH_BANK_HOLIDAYS_2026 = {
    date(2026, 1, 1): "New Year's Day",
    date(2026, 2, 3): "St. Brigid's Day",
    date(2026, 3, 17): "St. Patrick's Day",
    date(2026, 4, 6): "Easter Monday",
    date(2026, 5, 4): "May Bank Holiday",
    date(2026, 6, 1): "June Bank Holiday",
    date(2026, 8, 3): "August Bank Holiday",
    date(2026, 10, 26): "October Bank Holiday",
    date(2026, 12, 25): "Christmas Day",
    date(2026, 12, 26): "St. Stephen's Day",
}


def get_bank_holiday_alert():
    """Checks if any shift in the next 30 days falls on an Irish bank holiday."""
    try:
        for shift in get_upcoming_shifts(days=30):
            shift_date = datetime.fromisoformat(shift['start']).date()
            if shift_date in IRISH_BANK_HOLIDAYS_2026:
                return {
                    'has_alert': True,
                    'date': shift_date.strftime('%a %d %b'),
                    'holiday_name': IRISH_BANK_HOLIDAYS_2026[shift_date]
                }
        return {'has_alert': False}
    except Exception as e:
        print(f"Bank holiday alert error: {e}")
        return {'has_alert': False}


def build_calendar_month(year, month):
    """
    Builds the per-day data for the shift calendar: upcoming shifts (from
    Google Calendar), completed shifts (from Sheets), and Irish bank
    holidays for the given month.
    """
    try:
        days = {}

        for shift in get_shifts_for_month(year, month):
            start_dt = datetime.fromisoformat(shift['start'][:19])
            end_dt = datetime.fromisoformat(shift['end'][:19])
            start_dt = correct_stale_shift_start(start_dt, end_dt)
            date_key = start_dt.strftime('%Y-%m-%d')
            hours = round((end_dt - start_dt).total_seconds() / 3600, 1)
            days.setdefault(date_key, {})['upcoming'] = {
                'id': shift['id'],
                'start_time': start_dt.strftime('%H:%M'),
                'end_time': end_dt.strftime('%H:%M'),
                'hours': hours,
                'pay': round(hours * HOURLY_RATE, 2)
            }

        last_day = calendar.monthrange(year, month)[1]
        for r in get_shifts_in_range(date(year, month, 1), date(year, month, last_day)):
            date_key = r['date'].strftime('%Y-%m-%d')
            days.setdefault(date_key, {})['completed'] = {
                'hours': r['hours'],
                'pay': r['pay']
            }

        for hd, holiday_name in IRISH_BANK_HOLIDAYS_2026.items():
            if hd.year == year and hd.month == month:
                date_key = hd.strftime('%Y-%m-%d')
                days.setdefault(date_key, {})['holiday'] = holiday_name

        return {
            'year': year,
            'month': month,
            'month_label': f"{calendar.month_name[month]} {year}",
            'days': days
        }
    except Exception as e:
        print(f"Build calendar month error: {e}")
        return {'year': year, 'month': month, 'month_label': '', 'days': {}}


def get_recent_shifts(limit=3):
    """Last `limit` completed shifts (before today), most recent first."""
    try:
        today = date.today()
        rows = [r for r in get_all_shift_rows() if r['date'].date() < today]
        rows.sort(key=lambda r: r['date'], reverse=True)
        return [
            {
                'label': f"{r['date'].strftime('%a')} {r['date'].day} {r['date'].strftime('%b')}",
                'hours': r['hours'],
                'pay': r['pay']
            }
            for r in rows[:limit]
        ]
    except Exception as e:
        print(f"Recent shifts error: {e}")
        return []


def get_upcoming_shift_cards(upcoming):
    """Formats up to 5 upcoming shifts for the Upcoming Shifts card row."""
    cards = []
    for event in (upcoming or [])[:5]:
        try:
            start_dt = datetime.fromisoformat(event['start'])
            end_dt = datetime.fromisoformat(event['end'])

            start_dt = correct_stale_shift_start(start_dt, end_dt)
            start_hour, start_min = start_dt.hour, start_dt.minute
            end_hour, end_min = end_dt.hour, end_dt.minute

            cards.append({
                'id': event.get('id', ''),
                'date_label': start_dt.strftime('%b %d'),
                'day_name': start_dt.strftime('%A'),
                'time_label': f"{start_hour:02d}:{start_min:02d} - {end_hour:02d}:{end_min:02d}"
            })
        except Exception:
            continue
    return cards


WEEKLY_PROGRESS_CHART_DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
WEEKLY_PROGRESS_CHART_W = 700
WEEKLY_PROGRESS_CHART_H = 180
WEEKLY_PROGRESS_PAD_X = 40
WEEKLY_PROGRESS_PAD_TOP = 16
WEEKLY_PROGRESS_PLOT_H = WEEKLY_PROGRESS_CHART_H - WEEKLY_PROGRESS_PAD_TOP - 20
WEEKLY_PROGRESS_MAX_HOURS = 12


def _empty_weekly_progress():
    baseline = WEEKLY_PROGRESS_PAD_TOP + WEEKLY_PROGRESS_PLOT_H
    return {
        'days': [
            {'label': l, 'date': '', 'hours': 0, 'earnings': 0, 'is_today': False, 'cx': 0, 'cy': baseline}
            for l in WEEKLY_PROGRESS_CHART_DAYS
        ],
        'target_per_day': 0,
        'target_y': baseline,
        'y_gridlines': [],
        'line_d': '',
        'area_d': '',
        'width': WEEKLY_PROGRESS_CHART_W,
        'height': WEEKLY_PROGRESS_CHART_H,
        'baseline': baseline,
        'pad_x': WEEKLY_PROGRESS_PAD_X
    }


def get_weekly_progress_chart_data(upcoming):
    """
    Builds the data + SVG path geometry for the Weekly Progress area chart:
    hours worked (or scheduled) per day this ISO week (Mon-Sun), plus a
    dashed reference line for the daily target (weekly goal / 7).
    """
    try:
        settings = load_settings()
        weekly_goal = settings.get('weekly_goal_hours', 20)
        target_per_day = round(weekly_goal / 7, 1)

        today = date.today()
        monday = today - timedelta(days=today.isoweekday() - 1)

        worked_by_date = {}
        for r in get_shifts_in_range(monday, today):
            d = r['date'].date()
            worked_by_date[d] = worked_by_date.get(d, 0) + r['hours']

        scheduled_by_date = {}
        for shift in (upcoming or []):
            shift_date = datetime.fromisoformat(shift['start']).date()
            start_dt = datetime.fromisoformat(shift['start'])
            end_dt = datetime.fromisoformat(shift['end'])
            scheduled_by_date[shift_date] = scheduled_by_date.get(shift_date, 0) + (end_dt - start_dt).total_seconds() / 3600

        def y_for(hours):
            clamped = max(0, min(hours, WEEKLY_PROGRESS_MAX_HOURS))
            return WEEKLY_PROGRESS_PAD_TOP + WEEKLY_PROGRESS_PLOT_H - (clamped / WEEKLY_PROGRESS_MAX_HOURS) * WEEKLY_PROGRESS_PLOT_H

        days = []
        points = []
        for i, label in enumerate(WEEKLY_PROGRESS_CHART_DAYS):
            d = monday + timedelta(days=i)
            hours = worked_by_date.get(d, scheduled_by_date.get(d, 0))
            x = WEEKLY_PROGRESS_PAD_X + (i / 6) * (WEEKLY_PROGRESS_CHART_W - WEEKLY_PROGRESS_PAD_X)
            y = y_for(hours)
            days.append({
                'label': label,
                'date': d.strftime('%d/%m'),
                'hours': round(hours, 1),
                'earnings': round(hours * HOURLY_RATE, 2),
                'is_today': d == today
            })
            points.append((x, y))

        # Smooth the line with a Catmull-Rom -> cubic Bezier spline
        line_d = f"M {points[0][0]:.1f} {points[0][1]:.1f}"
        for i in range(len(points) - 1):
            p0 = points[i - 1] if i > 0 else points[i]
            p1 = points[i]
            p2 = points[i + 1]
            p3 = points[i + 2] if i + 2 < len(points) else points[i + 1]
            cp1x = p1[0] + (p2[0] - p0[0]) / 6
            cp1y = p1[1] + (p2[1] - p0[1]) / 6
            cp2x = p2[0] - (p3[0] - p1[0]) / 6
            cp2y = p2[1] - (p3[1] - p1[1]) / 6
            line_d += f" C {cp1x:.1f} {cp1y:.1f}, {cp2x:.1f} {cp2y:.1f}, {p2[0]:.1f} {p2[1]:.1f}"

        baseline = WEEKLY_PROGRESS_PAD_TOP + WEEKLY_PROGRESS_PLOT_H
        area_d = f"{line_d} L {points[-1][0]:.1f} {baseline} L {points[0][0]:.1f} {baseline} Z"

        for i, day in enumerate(days):
            day['cx'] = round(points[i][0], 1)
            day['cy'] = round(points[i][1], 1)

        y_gridlines = [{'hours': h, 'y': round(y_for(h), 1)} for h in (0, 3, 6, 9, 12)]

        return {
            'days': days,
            'target_per_day': target_per_day,
            'target_y': round(y_for(target_per_day), 1),
            'y_gridlines': y_gridlines,
            'line_d': line_d,
            'area_d': area_d,
            'width': WEEKLY_PROGRESS_CHART_W,
            'height': WEEKLY_PROGRESS_CHART_H,
            'baseline': baseline,
            'pad_x': WEEKLY_PROGRESS_PAD_X
        }
    except Exception as e:
        print(f"Weekly progress chart error: {e}")
        return _empty_weekly_progress()


# ════════════════════════════════════════
# MAIN ROUTE
# ════════════════════════════════════════

@app.route('/')
def index():
    try:
        weather = get_current_weather()
        buses = get_live_buses()
        upcoming = get_upcoming_shifts()
        for event in upcoming:
            if event.get('start') and event.get('end') and len(event['start']) >= 16 and len(event['end']) >= 16:
                start_dt = datetime.fromisoformat(event['start'][:19])
                end_dt = datetime.fromisoformat(event['end'][:19])
                start_dt = correct_stale_shift_start(start_dt, end_dt)
                event['start_time_display'] = start_dt.strftime('%H:%M')
        summary = get_monthly_summary()
        sports_ticker = get_sports_ticker()
        today_shift = get_todays_shift()
        today_journey = get_todays_journey()
        settings = load_settings()

        # New features data
        next_shift = get_next_shift_countdown()
        weekly_hours = get_weekly_hours_data()
        earnings = get_earnings_tracker()
        payday = get_payday_countdown()
        net_pay = get_net_pay_estimate(payday)
        weekly_pace = get_weekly_pace_data()
        streaks = get_streak_data()
        month_comparison = get_month_comparison()
        week_stats = get_week_summary_stats(upcoming)
        month_stats = get_month_summary_stats()
        weekly_progress = get_weekly_progress_chart_data(upcoming)
        upcoming_cards = get_upcoming_shift_cards(upcoming)
        monthly_sparkline = get_monthly_hours_sparkline()
        bank_holiday = get_bank_holiday_alert()
        today_in_sport = get_today_in_sport()
        week_earned_so_far = get_week_earned_so_far()
        hourly_weather = get_hourly_forecast()
        calendar_data = build_calendar_month(date.today().year, date.today().month)
        recent_shifts = get_recent_shifts()

        today = datetime.now()
        today_str = today.strftime('%A %d %B %Y')
        hour = today.hour
        if hour < 12:
            greeting = f"Good morning, {YOUR_NAME}!"
        elif hour < 17:
            greeting = f"Good afternoon, {YOUR_NAME}!"
        else:
            greeting = f"Good evening, {YOUR_NAME}!"

        local_ip = get_local_ip()
        dashboard_url = f"http://{local_ip}:{DASHBOARD_PORT}"
        ngrok_url = get_ngrok_url()

        return render_template(
            'dashboard.html',
            greeting=greeting,
            today=today_str,
            weather=weather,
            buses=buses,
            upcoming=upcoming,
            summary=summary,
            sports_ticker=sports_ticker,
            dashboard_url=dashboard_url,
            ngrok_url=ngrok_url,
            name=YOUR_NAME,
            workplace=WORKPLACE,
            hourly_rate=HOURLY_RATE,
            sheets_link=get_spreadsheet_link(),
            today_shift=today_shift,
            today_journey=today_journey,
            settings=settings,
            next_shift=next_shift,
            weekly_hours=weekly_hours,
            earnings=earnings,
            payday=payday,
            net_pay=net_pay,
            weekly_pace=weekly_pace,
            streaks=streaks,
            month_comparison=month_comparison,
            week_stats=week_stats,
            month_stats=month_stats,
            weekly_progress=weekly_progress,
            upcoming_cards=upcoming_cards,
            monthly_sparkline=monthly_sparkline,
            bank_holiday=bank_holiday,
            today_in_sport=today_in_sport,
            week_earned_so_far=week_earned_so_far,
            hourly_weather=hourly_weather,
            calendar_data=calendar_data,
            recent_shifts=recent_shifts,
            maps_key=os.getenv('MAPS_KEY', '')
        )

    except Exception as e:
        print(f"Dashboard error: {e}")
        return render_template(
            'dashboard.html',
            greeting=f"Hello {YOUR_NAME}!",
            today=datetime.now().strftime('%A %d %B %Y'),
            error=str(e),
            name=YOUR_NAME,
            workplace=WORKPLACE,
            hourly_rate=HOURLY_RATE,
            today_shift=None,
            today_journey=None,
            settings=load_settings(),
            summary=None,
            weather=None,
            buses=None,
            upcoming=[],
            sports_ticker=get_sports_ticker(),
            dashboard_url=f"http://localhost:{DASHBOARD_PORT}",
            ngrok_url=None,
            sheets_link=None,
            next_shift=None,
            weekly_hours=[],
            earnings={'earned':0,'goal_pay':0,'hours_worked':0,'hours_goal':80,'hours_remaining':80,'progress_pct':0,'month':''},
            payday={'configured': False, 'pay_frequency': 'weekly'},
            net_pay=None,
            weekly_pace={'weekly_goal_hours':20,'hours_so_far':0,'scheduled_hours':0,'projected_hours':0,'pace_pct':0,'projected_pct':0,'week_start':'','week_end':''},
            streaks={'current_streak':0,'weekly_goal_hours':20,'history':[]},
            month_comparison={'current_hours':0,'previous_hours':0,'hours_change_pct':0,'current_pay':0,'previous_pay':0,'pay_change_pct':0,'current_month_label':'','previous_month_label':''},
            week_stats={'hours':0,'earnings':0,'shift_count':0},
            month_stats={'days_worked':0,'hours':0,'earned':0},
            weekly_progress=_empty_weekly_progress(),
            upcoming_cards=[],
            monthly_sparkline={'bars': [], 'width': SPARKLINE_W, 'height': SPARKLINE_H},
            bank_holiday={'has_alert': False},
            today_in_sport=[],
            week_earned_so_far=0,
            hourly_weather={'current': None, 'hourly': [], 'daily': []},
            calendar_data={'year': date.today().year, 'month': date.today().month, 'month_label': '', 'days': {}},
            recent_shifts=[],
            maps_key=''
        )


# ════════════════════════════════════════
# API ROUTES
# ════════════════════════════════════════

@app.route('/api/weather')
def api_weather():
    try:
        return jsonify({'success': True, 'data': get_current_weather()})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})


@app.route('/api/buses')
def api_buses():
    try:
        return jsonify({'success': True, 'data': get_live_buses()})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})


@app.route('/api/summary')
def api_summary():
    try:
        return jsonify({'success': True, 'data': get_monthly_summary()})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})


@app.route('/api/upcoming')
def api_upcoming():
    try:
        return jsonify({'success': True, 'data': get_upcoming_shifts()})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})


@app.route('/api/today-shift')
def api_today_shift():
    try:
        return jsonify({'success': True, 'data': get_todays_shift()})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})


@app.route('/api/today-journey')
def api_today_journey():
    try:
        return jsonify({'success': True, 'data': get_todays_journey()})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})


@app.route('/api/next-shift')
def api_next_shift():
    try:
        return jsonify({'success': True, 'data': get_next_shift_countdown()})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})


@app.route('/api/weekly-hours')
def api_weekly_hours():
    try:
        return jsonify({'success': True, 'data': get_weekly_hours_data()})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})


@app.route('/api/earnings')
def api_earnings():
    try:
        return jsonify({'success': True, 'data': get_earnings_tracker()})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})


@app.route('/api/payday')
def api_payday():
    try:
        payday = get_payday_countdown()
        payday['net_pay'] = get_net_pay_estimate(payday)
        return jsonify({'success': True, 'data': payday})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})


@app.route('/api/weekly-pace')
def api_weekly_pace():
    try:
        return jsonify({'success': True, 'data': get_weekly_pace_data()})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})


@app.route('/api/streaks')
def api_streaks():
    try:
        return jsonify({'success': True, 'data': get_streak_data()})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})


@app.route('/api/month-comparison')
def api_month_comparison():
    try:
        return jsonify({'success': True, 'data': get_month_comparison()})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})


@app.route('/api/set-goal', methods=['POST'])
def set_goal():
    """Update monthly hours goal"""
    try:
        data = request.get_json()
        goal = int(data.get('hours', 80))
        settings = load_settings()
        settings['monthly_goal_hours'] = goal
        save_settings(settings)
        return jsonify({'success': True, 'message': f'Goal set to {goal} hours!'})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})


# ════════════════════════════════════════
# PHOTO UPLOAD ROUTES
# ════════════════════════════════════════

@app.route('/api/upload-profile-photo', methods=['POST'])
def upload_profile_photo():
    try:
        if 'photo' not in request.files:
            return jsonify({'success': False, 'error': 'No file'})
        file = request.files['photo']
        if not file or not allowed_file(file.filename):
            return jsonify({'success': False, 'error': 'Invalid file type'})
        save_path = os.path.join(STATIC_FOLDER, 'profile.jpg')
        file.save(save_path)
        print(f"Profile photo saved: {save_path}")
        return jsonify({'success': True, 'message': 'Profile photo saved!', 'path': '/static/profile.jpg'})
    except Exception as e:
        print(f"Profile photo upload error: {e}")
        return jsonify({'success': False, 'error': str(e)})


@app.route('/api/upload-workplace-photo', methods=['POST'])
def upload_workplace_photo():
    try:
        if 'photo' not in request.files:
            return jsonify({'success': False, 'error': 'No file'})
        file = request.files['photo']
        if not file or not allowed_file(file.filename):
            return jsonify({'success': False, 'error': 'Invalid file type'})
        save_path_jpg = os.path.join(STATIC_FOLDER, 'workplace.jpg')
        file.seek(0)
        file.save(save_path_jpg)
        save_path_png = os.path.join(STATIC_FOLDER, 'workplace.png')
        file.seek(0)
        file.save(save_path_png)
        print(f"Workplace photo saved: {save_path_jpg}")
        return jsonify({'success': True, 'message': 'Workplace photo saved!', 'path': '/static/workplace.jpg'})
    except Exception as e:
        print(f"Workplace photo upload error: {e}")
        return jsonify({'success': False, 'error': str(e)})


# ════════════════════════════════════════
# SETTINGS
# ════════════════════════════════════════

@app.route('/api/settings', methods=['POST'])
def save_settings_route():
    try:
        settings = request.get_json()
        save_settings(settings)
        return jsonify({'success': True, 'message': 'Settings saved!'})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})


@app.route('/api/settings', methods=['GET'])
def get_settings_route():
    return jsonify({'success': True, 'data': load_settings()})


# ════════════════════════════════════════
# ROSTER UPLOAD
# ════════════════════════════════════════

@app.route('/upload', methods=['POST'])
def upload_roster():
    try:
        if 'file' not in request.files:
            return jsonify({'success': False, 'error': 'No file uploaded'})
        file = request.files['file']
        if file.filename == '':
            return jsonify({'success': False, 'error': 'No file selected'})
        if not allowed_file(file.filename):
            return jsonify({'success': False, 'error': 'Please upload a JPG or PNG image'})
        filename = secure_filename(f"roster_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg")
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(filepath)
        roster_data = read_roster_image(filepath)
        if os.path.exists(filepath):
            os.remove(filepath)
        if not roster_data['success']:
            return jsonify({'success': False, 'error': roster_data.get('error', 'Could not read roster')})
        work_days = roster_data['workDays']
        if not work_days:
            return jsonify({'success': False, 'error': 'No shifts found in image'})
        processed_days = []
        journey_data = {}
        weather_data = {}
        from services.weather_service import get_weather_for_date_string
        for day in work_days:
            bus_times = calculate_bus_times(day['shift'])
            weather = get_weather_for_date_string(day['date'])
            journey_data[day['date']] = bus_times
            weather_data[day['date']] = weather
            processed_days.append({**day, **bus_times, 'weather': weather['description'], 'temp': weather['temp'], 'clothing': weather['clothing']})
        save_journey_times(work_days, journey_data)
        calendar_result = add_week_to_calendar(work_days)
        sheets_result = add_week_to_sheets(work_days, journey_data, weather_data)
        socketio.emit('roster_updated', {'days': processed_days, 'total_hours': roster_data['totalHours']})
        return jsonify({
            'success': True,
            'work_days': processed_days,
            'total_hours': roster_data['totalHours'],
            'total_pay': sheets_result.get('total_pay', 0),
            'calendar_added': calendar_result.get('added', 0),
            'sheets_added': sheets_result.get('added', 0),
            'message': f"Found {len(work_days)} shifts!"
        })
    except Exception as e:
        print(f"Upload error: {e}")
        return jsonify({'success': False, 'error': f'Upload failed: {str(e)}'})


# ════════════════════════════════════════
# MANUAL SHIFT
# ════════════════════════════════════════

@app.route('/api/add-shift', methods=['POST'])
def add_manual_shift():
    try:
        data = request.get_json()
        date_str = data.get('date')
        start_time = data.get('start_time')
        end_time = data.get('end_time')
        note = data.get('note', 'Manually added')
        if not all([date_str, start_time, end_time]):
            return jsonify({'success': False, 'error': 'Date and times are required'})
        date_obj = datetime.strptime(date_str, '%Y-%m-%d')
        formatted_date = date_obj.strftime('%d/%m')
        start_h, start_m = map(int, start_time.split(':'))
        end_h, end_m = map(int, end_time.split(':'))
        start_total = start_h * 60 + start_m
        end_total = end_h * 60 + end_m
        if end_total < start_total:
            end_total += 1440
        hours = round((end_total - start_total) / 60, 1)
        shift_str = f"{start_h}-{end_h}"
        shift = {'date': formatted_date, 'shift': shift_str, 'hours': hours}
        bus_times = calculate_bus_times(shift_str)
        save_journey_times([shift], {formatted_date: bus_times})
        from services.calendar_service import add_shift_to_calendar
        calendar_result = add_shift_to_calendar(formatted_date, shift_str, hours)
        from services.sheets_service import add_shift_to_sheets
        sheets_result = add_shift_to_sheets({**shift, **bus_times, 'notes': note})
        return jsonify({
            'success': True, 'shift': shift, 'bus_times': bus_times,
            'hours': hours, 'pay': round(hours * HOURLY_RATE, 2),
            'calendar': calendar_result['success'], 'sheets': sheets_result['success'],
            'message': f'Shift added for {formatted_date}!'
        })
    except Exception as e:
        print(f"Add shift error: {e}")
        return jsonify({'success': False, 'error': str(e)})


@app.route('/api/calendar-month')
def api_calendar_month():
    year = request.args.get('year', type=int)
    month = request.args.get('month', type=int)
    if not year or not month:
        today = date.today()
        year, month = today.year, today.month
    return jsonify(build_calendar_month(year, month))


@app.route('/api/delete-shift', methods=['POST'])
def api_delete_shift():
    data = request.get_json()
    event_id = data.get('event_id') if data else None
    if not event_id:
        return jsonify({'success': False, 'error': 'event_id required'})
    result = delete_shift_from_calendar(event_id)
    return jsonify(result)


# ════════════════════════════════════════
# SOCKETIO
# ════════════════════════════════════════

@socketio.on('connect')
def handle_connect():
    print("Dashboard connected!")
    emit('connected', {'message': 'Connected to Urban Flow!'})


@socketio.on('request_update')
def handle_update_request():
    try:
        buses = get_live_buses()
        weather = get_current_weather()
        emit('live_update', {
            'buses': buses,
            'weather': weather,
            'time': datetime.now().strftime('%H:%M:%S')
        })
    except Exception as e:
        print(f"Update error: {e}")


# ════════════════════════════════════════
# STARTUP
# ════════════════════════════════════════

def run_app():
    local_ip = get_local_ip()
    print(f"\n{'='*50}")
    print(f"  URBAN FLOW — Starting up!")
    print(f"{'='*50}")
    print(f"  http://localhost:{DASHBOARD_PORT}")
    print(f"  http://{local_ip}:{DASHBOARD_PORT}")
    print(f"{'='*50}\n")
    socketio.run(app, host='0.0.0.0', port=DASHBOARD_PORT, debug=False, allow_unsafe_werkzeug=True)


if __name__ == '__main__':
    run_app()