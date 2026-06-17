import os
from datetime import datetime
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from config import (
    GOOGLE_SCOPES,
    TOKEN_FILE,
    CREDENTIALS_FILE,
    YOUR_NAME,
    WORKPLACE,
    HOURLY_RATE
)


def get_sheets_service():
    try:
        creds = None
        if os.path.exists(TOKEN_FILE):
            creds = Credentials.from_authorized_user_file(TOKEN_FILE, GOOGLE_SCOPES)
        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_FILE, GOOGLE_SCOPES)
                creds = flow.run_local_server(port=8080)
            with open(TOKEN_FILE, 'w') as token:
                token.write(creds.to_json())
        service = build('sheets', 'v4', credentials=creds)
        return service
    except Exception as e:
        print(f"Sheets connection error: {e}")
        return None


def create_urban_flow_spreadsheet():
    try:
        service = get_sheets_service()
        if not service:
            return None

        spreadsheet = {
            'properties': {'title': f'Urban Flow - {YOUR_NAME} Work Tracker'},
            'sheets': [
                {
                    'properties': {
                        'title': 'Shifts',
                        'gridProperties': {'rowCount': 1000, 'columnCount': 15}
                    }
                },
                {
                    'properties': {
                        'title': 'Summary',
                        'gridProperties': {'rowCount': 100, 'columnCount': 10}
                    }
                }
            ]
        }

        result = service.spreadsheets().create(body=spreadsheet).execute()
        spreadsheet_id = result['spreadsheetId']
        print(f"Spreadsheet created: {spreadsheet_id}")

        headers = [[
            'Date', 'Shift', 'Hours', f'Pay (€{HOURLY_RATE}/hr)',
            'Get Ready', 'Leave Home', 'Bus Time', 'Luas Time',
            'Arrive Work', 'Weather', 'Temperature', 'Notes', 'Added On'
        ]]

        service.spreadsheets().values().update(
            spreadsheetId=spreadsheet_id,
            range='Shifts!A1:M1',
            valueInputOption='RAW',
            body={'values': headers}
        ).execute()

        requests = [{
            'repeatCell': {
                'range': {'sheetId': 0, 'startRowIndex': 0, 'endRowIndex': 1},
                'cell': {
                    'userEnteredFormat': {
                        'textFormat': {'bold': True},
                        'backgroundColor': {'red': 0.2, 'green': 0.6, 'blue': 0.4}
                    }
                },
                'fields': 'userEnteredFormat(textFormat,backgroundColor)'
            }
        }]

        service.spreadsheets().batchUpdate(
            spreadsheetId=spreadsheet_id,
            body={'requests': requests}
        ).execute()

        print(f"Headers added to spreadsheet")
        save_spreadsheet_id(spreadsheet_id)
        return spreadsheet_id

    except Exception as e:
        print(f"Create spreadsheet error: {e}")
        return None


def save_spreadsheet_id(spreadsheet_id):
    """Saves spreadsheet ID without BOM encoding issues"""
    with open('spreadsheet_id.txt', 'w', encoding='utf-8') as f:
        f.write(spreadsheet_id)
    print(f"Spreadsheet ID saved: {spreadsheet_id}")


def get_spreadsheet_id():
    """Gets saved spreadsheet ID, strips any BOM characters"""
    if os.path.exists('spreadsheet_id.txt'):
        with open('spreadsheet_id.txt', 'r', encoding='utf-8-sig') as f:
            # utf-8-sig automatically strips BOM if present
            return f.read().strip()
    print("No spreadsheet found - creating new one...")
    return create_urban_flow_spreadsheet()


def shift_already_in_sheets(service, spreadsheet_id, date_str, shift_str):
    """
    ✅ FIX: Checks if a shift already exists in Google Sheets
    before adding it. Prevents duplicate rows.

    Returns True if shift already exists, False if safe to add.
    """
    try:
        # Format date the same way as when saving
        try:
            day, month = map(int, date_str.split('/'))
            year = datetime.now().year
            full_date = f"{day:02d}/{month:02d}/{year}"
        except:
            full_date = date_str

        result = service.spreadsheets().values().get(
            spreadsheetId=spreadsheet_id,
            range='Shifts!A:B'
        ).execute()

        rows = result.get('values', [])

        # Skip header row and check each row
        for row in rows[1:]:
            if len(row) >= 2:
                existing_date = row[0].strip()
                existing_shift = row[1].strip()
                if existing_date == full_date and existing_shift == shift_str:
                    print(f"Shift already in Sheets: {full_date} {shift_str} - skipping")
                    return True

        return False

    except Exception as e:
        print(f"Sheets duplicate check error: {e}")
        return False  # If check fails, allow adding


def add_shift_to_sheets(shift_data):
    """
    Adds ONE shift row to Google Sheets.
    ✅ FIX: Now checks for duplicates before adding!
    """
    try:
        service = get_sheets_service()
        if not service:
            return {'success': False, 'error': 'Could not connect to Sheets'}

        spreadsheet_id = get_spreadsheet_id()
        if not spreadsheet_id:
            return {'success': False, 'error': 'Could not find spreadsheet'}

        # Format the date
        date_str = shift_data.get('date', '')
        shift_str = shift_data.get('shift', '')
        try:
            day, month = map(int, date_str.split('/'))
            year = datetime.now().year
            full_date = f"{day:02d}/{month:02d}/{year}"
        except:
            full_date = date_str

        # ✅ FIX: Check for duplicate before adding
        if shift_already_in_sheets(service, spreadsheet_id, date_str, shift_str):
            return {
                'success': True,
                'skipped': True,
                'date': full_date,
                'shift': shift_str,
                'message': 'Shift already exists in Sheets - skipped'
            }

        # Calculate pay
        hours = float(shift_data.get('hours', 0))
        pay = round(hours * HOURLY_RATE, 2)

        row = [[
            full_date,
            shift_str,
            hours,
            pay,
            shift_data.get('get_ready', ''),
            shift_data.get('leave_home', ''),
            shift_data.get('bus_time', ''),
            shift_data.get('luas_time', ''),
            shift_data.get('work_arrival', ''),
            shift_data.get('weather', ''),
            f"{shift_data.get('temp', '')}C",
            shift_data.get('notes', ''),
            datetime.now().strftime('%d/%m/%Y %H:%M')
        ]]

        service.spreadsheets().values().append(
            spreadsheetId=spreadsheet_id,
            range='Shifts!A:M',
            valueInputOption='USER_ENTERED',
            insertDataOption='INSERT_ROWS',
            body={'values': row}
        ).execute()

        print(f"Row added to sheets: {full_date} - {shift_str}")

        return {
            'success': True,
            'date': full_date,
            'shift': shift_str,
            'hours': hours,
            'pay': pay,
            'spreadsheet_id': spreadsheet_id
        }

    except HttpError as e:
        print(f"Sheets HTTP error: {e}")
        return {'success': False, 'error': str(e)}
    except Exception as e:
        print(f"Sheets error: {e}")
        return {'success': False, 'error': str(e)}


def add_week_to_sheets(work_days, journey_data=None, weather_data=None):
    """
    Adds ALL shifts for the week to Google Sheets.
    Skips any that already exist - no more duplicates!
    """
    results = []
    success_count = 0
    total_hours = 0
    total_pay = 0

    print(f"Adding {len(work_days)} shifts to Google Sheets...")

    for day in work_days:
        shift_data = {
            'date': day['date'],
            'shift': day['shift'],
            'hours': day['hours'],
            'notes': ''
        }

        if journey_data and day['date'] in journey_data:
            journey = journey_data[day['date']]
            shift_data.update({
                'get_ready': journey.get('get_ready', ''),
                'leave_home': journey.get('leave_home', ''),
                'bus_time': journey.get('bus_time', ''),
                'luas_time': journey.get('luas_time', ''),
                'work_arrival': journey.get('work_arrival', '')
            })

        if weather_data and day['date'] in weather_data:
            weather = weather_data[day['date']]
            shift_data.update({
                'weather': weather.get('description', ''),
                'temp': weather.get('temp', '')
            })

        result = add_shift_to_sheets(shift_data)
        results.append(result)

        if result['success']:
            success_count += 1
            if result.get('skipped'):
                print(f"Skipped (already exists): {day['date']} - {day['shift']}")
            else:
                total_hours += float(day['hours'])
                total_pay += result.get('pay', 0)

    return {
        'success': success_count > 0,
        'total': len(work_days),
        'added': success_count,
        'total_hours': total_hours,
        'total_pay': round(total_pay, 2),
        'results': results
    }


def get_all_shift_rows():
    """
    Reads & parses every row from the Shifts sheet once.
    Returns a list of {date, date_str, shift, hours, pay} dicts,
    deduplicated by date+shift (matches the dedup logic used elsewhere).
    """
    try:
        service = get_sheets_service()
        if not service:
            return []

        spreadsheet_id = get_spreadsheet_id()
        if not spreadsheet_id:
            return []

        result = service.spreadsheets().values().get(
            spreadsheetId=spreadsheet_id,
            range='Shifts!A:M'
        ).execute()

        rows = result.get('values', [])
        if len(rows) <= 1:
            return []

        seen = set()
        parsed = []
        for row in rows[1:]:
            if len(row) < 4:
                continue
            try:
                date_str = row[0]
                shift_str = row[1] if len(row) > 1 else ''
                key = f"{date_str}_{shift_str}"
                if key in seen:
                    continue
                seen.add(key)
                parsed.append({
                    'date': datetime.strptime(date_str, '%d/%m/%Y'),
                    'date_str': date_str,
                    'shift': shift_str,
                    'hours': float(row[2]) if row[2] else 0,
                    'pay': float(row[3]) if row[3] else 0,
                })
            except:
                continue

        return parsed

    except Exception as e:
        print(f"Get all shift rows error: {e}")
        return []


def get_shifts_in_range(start_date, end_date):
    """
    Returns shift rows where start_date <= date <= end_date (inclusive),
    sorted ascending by date. start_date/end_date are date or datetime objects.
    """
    rows = get_all_shift_rows()
    lo = datetime(start_date.year, start_date.month, start_date.day)
    hi = datetime(end_date.year, end_date.month, end_date.day, 23, 59, 59)
    filtered = [r for r in rows if lo <= r['date'] <= hi]
    return sorted(filtered, key=lambda r: r['date'])


def get_summary_for_month(year, month):
    """Gets summary of a specific month's shifts from Sheets."""
    rows = get_all_shift_rows()
    month_rows = [r for r in rows if r['date'].year == year and r['date'].month == month]

    return {
        'success': True,
        'month': datetime(year, month, 1).strftime('%B %Y'),
        'total_hours': round(sum(r['hours'] for r in month_rows), 1),
        'total_pay': round(sum(r['pay'] for r in month_rows), 2),
        'shift_count': len(month_rows),
        'hourly_rate': HOURLY_RATE
    }


def get_empty_summary_for(year, month):
    return {
        'success': False,
        'month': datetime(year, month, 1).strftime('%B %Y'),
        'total_hours': 0,
        'total_pay': 0,
        'shift_count': 0,
        'hourly_rate': HOURLY_RATE
    }


def get_monthly_summary():
    """Gets summary of this month's shifts from Sheets."""
    now = datetime.now()
    try:
        rows = get_all_shift_rows()
        if not rows:
            return get_empty_summary_for(now.year, now.month)
        return get_summary_for_month(now.year, now.month)
    except Exception as e:
        print(f"Monthly summary error: {e}")
        return get_empty_summary_for(now.year, now.month)


def get_empty_summary():
    now = datetime.now()
    return get_empty_summary_for(now.year, now.month)


def get_spreadsheet_link():
    spreadsheet_id = get_spreadsheet_id()
    if spreadsheet_id:
        return f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}"
    return None