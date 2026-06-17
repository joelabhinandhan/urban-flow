import os
import requests
from datetime import date, datetime

# Fallback F1 2026 calendar — used if the live Ergast API is unreachable.
F1_FALLBACK_CALENDAR_2026 = [
    {'name': 'Bahrain Grand Prix', 'date': date(2026, 3, 8), 'circuit': 'Bahrain International Circuit'},
    {'name': 'Saudi Arabian Grand Prix', 'date': date(2026, 3, 15), 'circuit': 'Jeddah Corniche Circuit'},
    {'name': 'Australian Grand Prix', 'date': date(2026, 3, 29), 'circuit': 'Albert Park Circuit'},
    {'name': 'Japanese Grand Prix', 'date': date(2026, 4, 12), 'circuit': 'Suzuka Circuit'},
    {'name': 'Chinese Grand Prix', 'date': date(2026, 4, 19), 'circuit': 'Shanghai International Circuit'},
    {'name': 'Miami Grand Prix', 'date': date(2026, 5, 3), 'circuit': 'Miami International Autodrome'},
    {'name': 'Canadian Grand Prix', 'date': date(2026, 5, 24), 'circuit': 'Circuit Gilles Villeneuve'},
    {'name': 'Monaco Grand Prix', 'date': date(2026, 6, 7), 'circuit': 'Circuit de Monaco'},
    {'name': 'Spanish Grand Prix', 'date': date(2026, 6, 14), 'circuit': 'Circuit de Barcelona-Catalunya'},
    {'name': 'Austrian Grand Prix', 'date': date(2026, 6, 28), 'circuit': 'Red Bull Ring'},
    {'name': 'British Grand Prix', 'date': date(2026, 7, 5), 'circuit': 'Silverstone Circuit'},
    {'name': 'Belgian Grand Prix', 'date': date(2026, 7, 19), 'circuit': 'Circuit de Spa-Francorchamps'},
    {'name': 'Hungarian Grand Prix', 'date': date(2026, 7, 26), 'circuit': 'Hungaroring'},
    {'name': 'Dutch Grand Prix', 'date': date(2026, 8, 23), 'circuit': 'Circuit Zandvoort'},
    {'name': 'Italian Grand Prix', 'date': date(2026, 9, 6), 'circuit': 'Autodromo Nazionale Monza'},
    {'name': 'Azerbaijan Grand Prix', 'date': date(2026, 9, 20), 'circuit': 'Baku City Circuit'},
    {'name': 'Singapore Grand Prix', 'date': date(2026, 10, 4), 'circuit': 'Marina Bay Street Circuit'},
    {'name': 'United States Grand Prix', 'date': date(2026, 10, 25), 'circuit': 'Circuit of the Americas'},
    {'name': 'Mexico City Grand Prix', 'date': date(2026, 11, 1), 'circuit': 'Autodromo Hermanos Rodriguez'},
    {'name': 'Sao Paulo Grand Prix', 'date': date(2026, 11, 8), 'circuit': 'Autodromo Jose Carlos Pace'},
    {'name': 'Las Vegas Grand Prix', 'date': date(2026, 11, 21), 'circuit': 'Las Vegas Strip Circuit'},
    {'name': 'Qatar Grand Prix', 'date': date(2026, 11, 29), 'circuit': 'Lusail International Circuit'},
    {'name': 'Abu Dhabi Grand Prix', 'date': date(2026, 12, 6), 'circuit': 'Yas Marina Circuit'},
]

FIFA_WORLD_CUP_START = date(2026, 6, 11)
FIFA_WORLD_CUP_END = date(2026, 7, 19)
FIFA_GROUP_STAGE_END_DAY = 17  # ~first 17 days of the tournament are group stage


def get_f1_next_race():
    try:
        response = requests.get('https://ergast.com/api/f1/current/next.json', timeout=5)
        data = response.json()
        race = data['MRData']['RaceTable']['Races'][0]
        race_date = datetime.strptime(race['date'], '%Y-%m-%d').strftime('%b %d')
        return f"🏎️ Next F1: {race['raceName']} — {race_date}, {race['Circuit']['circuitName']}"
    except Exception as e:
        print(f"F1 API error: {e}")
        today = date.today()
        for race in F1_FALLBACK_CALENDAR_2026:
            if race['date'] >= today:
                race_date = race['date'].strftime('%b %d')
                return f"🏎️ Next F1: {race['name']} — {race_date}, {race['circuit']}"
        return "🏎️ F1 2026 season has concluded"


def get_fifa_world_cup_status():
    today = date.today()
    if today < FIFA_WORLD_CUP_START:
        days_away = (FIFA_WORLD_CUP_START - today).days
        return f"⚽ FIFA World Cup 2026 starts June 11 — {days_away} day{'s' if days_away != 1 else ''} away"
    elif today > FIFA_WORLD_CUP_END:
        return "⚽ FIFA World Cup 2026 has concluded — see you in 2030!"
    else:
        day_num = (today - FIFA_WORLD_CUP_START).days + 1
        stage = f"Group Stage Day {day_num}" if day_num <= FIFA_GROUP_STAGE_END_DAY else f"Knockout Stage Day {day_num}"
        return f"⚽ FIFA World Cup 2026 — LIVE NOW! {stage}"


def get_world_cup_fixtures(limit=2):
    """
    Returns up to `limit` upcoming FIFA World Cup 2026 fixtures from
    football-data.org. Returns [] on any error so the UI can gracefully
    fall back to just the F1 + FIFA status rows.
    """
    try:
        headers = {}
        token = os.getenv('FOOTBALL_DATA_TOKEN')
        if token:
            headers['X-Auth-Token'] = token

        response = requests.get(
            'https://api.football-data.org/v4/competitions/WC/matches',
            headers=headers, timeout=5
        )
        if response.status_code != 200:
            return []

        data = response.json()
        matches = [m for m in data.get('matches', []) if m.get('status') in ('SCHEDULED', 'TIMED')]

        fixtures = []
        for match in matches[:limit]:
            home = match.get('homeTeam', {}).get('name') or 'TBD'
            away = match.get('awayTeam', {}).get('name') or 'TBD'
            kickoff = datetime.fromisoformat(match['utcDate'].replace('Z', '+00:00'))
            fixtures.append({
                'home': home,
                'away': away,
                'date_label': kickoff.strftime('%a %d %b'),
                'time_label': kickoff.strftime('%H:%M')
            })
        return fixtures
    except Exception as e:
        print(f"World Cup fixtures error: {e}")
        return []


def get_sports_ticker():
    """Returns a list of ticker strings (F1 + FIFA) for the dashboard's rotating sports ticker."""
    try:
        f1_text = get_f1_next_race()
    except Exception as e:
        print(f"Sports ticker F1 error: {e}")
        f1_text = "🏎️ F1 schedule unavailable"

    try:
        fifa_text = get_fifa_world_cup_status()
    except Exception as e:
        print(f"Sports ticker FIFA error: {e}")
        fifa_text = "⚽ FIFA World Cup 2026 — June 11 to July 19"

    return [f1_text, fifa_text]
