import os
from datetime import datetime, timedelta
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from config import (
    GOOGLE_SCOPES,
    TOKEN_FILE,
    CREDENTIALS_FILE,
    YOUR_NAME,
    WORKPLACE
)
from services.shift_utils import parse_shift_hours


def get_google_credentials():
    creds = None
    if os.path.exists(TOKEN_FILE):
        creds = Credentials.from_authorized_user_file(TOKEN_FILE, GOOGLE_SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            print("Refreshing Google token...")
            creds.refresh(Request())
        else:
            print("Opening Google login in browser...")
            flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_FILE, GOOGLE_SCOPES)
            creds = flow.run_local_server(port=8080)
        with open(TOKEN_FILE, 'w') as token:
            token.write(creds.to_json())
        print("Google login saved!")
    return creds


def get_calendar_service():
    try:
        creds = get_google_credentials()
        service = build('calendar', 'v3', credentials=creds)
        return service
    except Exception as e:
        print(f"Calendar connection error: {e}")
        return None


def shift_already_exists(service, date_str, shift_str):
    """
    ✅ FIX: Checks if a shift already exists in Google Calendar
    for this exact date and shift time before adding it.

    Prevents duplicates when roster is uploaded multiple times
    or when the app is restarted.

    Returns True if shift already exists, False if safe to add.
    """
    try:
        day, month = map(int, date_str.split('/'))
        year = datetime.now().year
        current_month = datetime.now().month
        if month < current_month - 1:
            year += 1

        check_date = datetime(year, month, day)
        start_of_day = check_date.replace(hour=0, minute=0, second=0).isoformat() + 'Z'
        end_of_day = check_date.replace(hour=23, minute=59, second=59).isoformat() + 'Z'

        events_result = service.events().list(
            calendarId='primary',
            timeMin=start_of_day,
            timeMax=end_of_day,
            singleEvents=True,
            q=f'Work - {WORKPLACE}'
        ).execute()

        existing = events_result.get('items', [])

        for event in existing:
            desc = event.get('description', '')
            if f'Shift: {shift_str}' in desc:
                print(f"Shift already exists: {date_str} {shift_str} - skipping")
                return True

        return False

    except Exception as e:
        print(f"Duplicate check error: {e}")
        return False


def add_shift_to_calendar(date_str, shift_str, hours):
    """
    Adds ONE work shift to Google Calendar.
    Includes duplicate check - will skip if shift already exists!
    """
    try:
        service = get_calendar_service()
        if not service:
            return {'success': False, 'error': 'Could not connect to Google Calendar'}

        # ✅ FIX: Skip if shift already exists on this date
        if shift_already_exists(service, date_str, shift_str):
            return {
                'success': True,
                'skipped': True,
                'date': date_str,
                'shift': shift_str,
                'message': 'Shift already exists - skipped'
            }

        day, month = map(int, date_str.split('/'))
        year = datetime.now().year
        current_month = datetime.now().month
        if month < current_month - 1:
            year += 1

        start_hour, end_hour = parse_shift_hours(shift_str)

        shift_date = datetime(year, month, day)
        start_time = shift_date.replace(hour=start_hour, minute=0, second=0)

        if end_hour <= start_hour:
            end_time = (shift_date + timedelta(days=1)).replace(hour=end_hour, minute=0, second=0)
        else:
            end_time = shift_date.replace(hour=end_hour, minute=0, second=0)

        leave_home = start_time - timedelta(minutes=70)
        get_ready = leave_home - timedelta(minutes=60)

        event = {
            'summary': f'Work - {WORKPLACE}',
            'location': 'The Point, Dublin 1, Ireland',
            'description': f"""Shift for {YOUR_NAME}
Shift: {shift_str} ({hours} hours)

Journey Plan:
Get ready: {get_ready.strftime('%H:%M')}
Leave home: {leave_home.strftime('%H:%M')}
Bus from Aldi Hamilton Gardens
Luas from Abbey St (Red Line to The Point)
Arrive work: {start_time.strftime('%H:%M')}

Added automatically by Urban Flow""",
            'start': {
                'dateTime': start_time.isoformat(),
                'timeZone': 'Europe/Dublin',
            },
            'end': {
                'dateTime': end_time.isoformat(),
                'timeZone': 'Europe/Dublin',
            },
            'colorId': '2',
            'reminders': {
                'useDefault': False,
                'overrides': [
                    {'method': 'popup', 'minutes': 90},
                    {'method': 'popup', 'minutes': 480},
                ],
            },
        }

        created_event = service.events().insert(
            calendarId='primary',
            body=event
        ).execute()

        print(f"Calendar event created: {created_event.get('htmlLink')}")

        return {
            'success': True,
            'event_id': created_event['id'],
            'event_link': created_event.get('htmlLink'),
            'date': date_str,
            'shift': shift_str
        }

    except HttpError as e:
        print(f"Google Calendar HTTP error: {e}")
        return {'success': False, 'error': f'Calendar error: {str(e)}'}
    except Exception as e:
        print(f"Calendar error: {e}")
        return {'success': False, 'error': str(e)}


def add_week_to_calendar(work_days):
    """
    Adds ALL shifts for the week to Google Calendar.
    Skips any that already exist - no more duplicates!
    """
    results = []
    success_count = 0

    print(f"Adding {len(work_days)} shifts to Google Calendar...")

    for day in work_days:
        result = add_shift_to_calendar(day['date'], day['shift'], day['hours'])
        results.append(result)

        if result['success']:
            success_count += 1
            if result.get('skipped'):
                print(f"Skipped (already exists): {day['date']} - {day['shift']}")
            else:
                print(f"Added: {day['date']} - {day['shift']}")
        else:
            print(f"Failed: {day['date']} - {result.get('error')}")

    return {
        'success': success_count > 0,
        'total': len(work_days),
        'added': success_count,
        'failed': len(work_days) - success_count,
        'results': results
    }


def delete_shift_from_calendar(event_id):
    """Deletes a shift from Google Calendar."""
    try:
        service = get_calendar_service()
        if not service:
            return {'success': False, 'error': 'Could not connect to calendar'}
        service.events().delete(calendarId='primary', eventId=event_id).execute()
        print(f"Event deleted: {event_id}")
        return {'success': True}
    except Exception as e:
        print(f"Delete event error: {e}")
        return {'success': False, 'error': str(e)}


def get_todays_shift():
    """
    Checks if there is a work shift scheduled TODAY only.
    Returns None if no shift today (shows rest day on dashboard).
    """
    try:
        service = get_calendar_service()
        if not service:
            return None

        today = datetime.now()
        start_of_day = today.replace(hour=0, minute=0, second=0, microsecond=0).isoformat() + 'Z'
        end_of_day = today.replace(hour=23, minute=59, second=59, microsecond=0).isoformat() + 'Z'

        events_result = service.events().list(
            calendarId='primary',
            timeMin=start_of_day,
            timeMax=end_of_day,
            singleEvents=True,
            orderBy='startTime',
            q=f'Work - {WORKPLACE}'
        ).execute()

        events = events_result.get('items', [])
        if not events:
            return None

        event = events[0]
        start = event['start'].get('dateTime', event['start'].get('date'))
        end = event['end'].get('dateTime', event['end'].get('date'))

        return {
            'id': event['id'],
            'title': event.get('summary', 'Work'),
            'start': start,
            'end': end,
            'link': event.get('htmlLink', '')
        }

    except Exception as e:
        print(f"Get today shift error: {e}")
        return None


def get_shifts_for_month(year, month):
    """
    Gets all work shifts in a given calendar month (any past/present/future
    month), deduplicated by date. Used to build the shift calendar.
    """
    try:
        service = get_calendar_service()
        if not service:
            return []

        start = datetime(year, month, 1)
        if month == 12:
            end = datetime(year + 1, 1, 1)
        else:
            end = datetime(year, month + 1, 1)

        events_result = service.events().list(
            calendarId='primary',
            timeMin=start.isoformat() + 'Z',
            timeMax=end.isoformat() + 'Z',
            singleEvents=True,
            orderBy='startTime',
            q=f'Work - {WORKPLACE}'
        ).execute()

        events = events_result.get('items', [])

        seen_dates = set()
        formatted_events = []
        for event in events:
            start_dt_str = event['start'].get('dateTime', event['start'].get('date'))
            end_dt_str = event['end'].get('dateTime', event['end'].get('date'))
            date_key = start_dt_str[:10]

            if date_key not in seen_dates:
                seen_dates.add(date_key)
                formatted_events.append({
                    'id': event['id'],
                    'title': event.get('summary', 'Work'),
                    'start': start_dt_str,
                    'end': end_dt_str
                })

        return formatted_events

    except Exception as e:
        print(f"Get shifts for month error: {e}")
        return []


def get_upcoming_shifts(days=7):
    """
    Gets upcoming work shifts for the next N days (default 7).
    ✅ FIX: Deduplicates by date so each date only shows once in week view.
    """
    try:
        service = get_calendar_service()
        if not service:
            return []

        now = datetime.utcnow().isoformat() + 'Z'
        time_max = (datetime.utcnow() + timedelta(days=days)).isoformat() + 'Z'

        events_result = service.events().list(
            calendarId='primary',
            timeMin=now,
            timeMax=time_max,
            singleEvents=True,
            orderBy='startTime',
            q=f'Work - {WORKPLACE}'
        ).execute()

        events = events_result.get('items', [])

        # Deduplicate - only show each date once
        seen_dates = set()
        formatted_events = []
        for event in events:
            start = event['start'].get('dateTime', event['start'].get('date'))
            end = event['end'].get('dateTime', event['end'].get('date'))
            date_key = start[:10]  # e.g. '2026-05-14'

            if date_key not in seen_dates:
                seen_dates.add(date_key)
                formatted_events.append({
                    'id': event['id'],
                    'title': event.get('summary', 'Work'),
                    'start': start,
                    'end': end,
                    'link': event.get('htmlLink', '')
                })

        return formatted_events

    except Exception as e:
        print(f"Get upcoming shifts error: {e}")
        return []