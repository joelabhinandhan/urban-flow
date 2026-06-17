import requests
from datetime import datetime
from config import MAPS_KEY, JOURNEY_ORIGIN, JOURNEY_DESTINATION

def get_live_journey_time():
    """
    Gets the LIVE journey time from your home bus stop
    to Circle K The Point right now.
    
    Think of it like asking Google Maps:
    'How long will it take me to get to work RIGHT NOW?'
    
    It checks real traffic and transit times!
    Normal journey = 70 mins
    With delays = could be more!
    """
    try:
        # Google Maps Directions API
        # mode=transit means public transport (bus + Luas)
        # departure_time=now means check current conditions
        url = "https://maps.googleapis.com/maps/api/directions/json"
        params = {
            'origin': JOURNEY_ORIGIN,
            'destination': JOURNEY_DESTINATION,
            'mode': 'transit',
            'departure_time': 'now',
            'key': MAPS_KEY
        }
        
        response = requests.get(url, params=params, timeout=10)
        data = response.json()
        
        # Check if Google Maps returned a valid route
        if data.get('status') != 'OK':
            print(f"Maps API error: {data.get('status')}")
            return get_default_journey()
        
        if not data.get('routes'):
            print("No routes found")
            return get_default_journey()
        
        # Get the first (best) route
        route = data['routes'][0]['legs'][0]
        
        # Get journey duration in minutes
        # duration_in_traffic is more accurate but
        # not always available for transit
        if 'duration_in_traffic' in route:
            live_mins = round(route['duration_in_traffic']['value'] / 60)
        else:
            live_mins = round(route['duration']['value'] / 60)
        
        # Normal journey time without delays
        normal_mins = round(route['duration']['value'] / 60)
        
        # Calculate if there are delays
        # If live time is 10+ mins more than normal = delays!
        delay_mins = max(0, live_mins - normal_mins)
        has_delays = delay_mins >= 10
        
        # Calculate status
        if has_delays:
            status = f"Delays - {delay_mins} mins extra"
            status_type = 'delayed'
        else:
            status = 'On time'
            status_type = 'normal'
        
        # Calculate what time you need to leave
        # based on current live journey time
        leave_recommendation = calculate_leave_time(live_mins)
        
        # Get the route steps (what bus/Luas to take)
        steps = get_journey_steps(route)
        
        return {
            'success': True,
            'live_mins': live_mins,
            'normal_mins': normal_mins,
            'delay_mins': delay_mins,
            'has_delays': has_delays,
            'status': status,
            'status_type': status_type,
            'distance': route['distance']['text'],
            'leave_recommendation': leave_recommendation,
            'steps': steps,
            'origin': JOURNEY_ORIGIN,
            'destination': JOURNEY_DESTINATION
        }
        
    except requests.exceptions.Timeout:
        print("Maps API timed out")
        return get_default_journey()
        
    except Exception as e:
        print(f"Maps service error: {e}")
        return get_default_journey()


def get_journey_steps(route):
    """
    Extracts the step by step journey from Google Maps.
    
    This tells you:
    - Which bus to take
    - Where to board
    - Which Luas stop
    - How long each part takes
    
    Think of it like the turn by turn
    directions but for public transport!
    """
    try:
        steps = []
        
        for step in route.get('steps', []):
            travel_mode = step.get('travel_mode', '')
            
            if travel_mode == 'WALKING':
                steps.append({
                    'type': 'walk',
                    'instruction': step.get('html_instructions', 'Walk'),
                    'duration': step['duration']['text'],
                    'distance': step['distance']['text']
                })
                
            elif travel_mode == 'TRANSIT':
                transit = step.get('transit_details', {})
                line = transit.get('line', {})
                
                steps.append({
                    'type': 'transit',
                    'vehicle': line.get('vehicle', {}).get('type', 'BUS'),
                    'line_name': line.get('short_name', '?'),
                    'departure_stop': transit.get(
                        'departure_stop', {}
                    ).get('name', '?'),
                    'arrival_stop': transit.get(
                        'arrival_stop', {}
                    ).get('name', '?'),
                    'num_stops': transit.get('num_stops', '?'),
                    'duration': step['duration']['text']
                })
        
        return steps
        
    except Exception as e:
        print(f"Error getting journey steps: {e}")
        return []


def calculate_leave_time(journey_mins, shift_time=None):
    """
    Calculates what time you need to leave home
    based on the LIVE journey time.
    
    If journey is taking longer than normal
    it tells you to leave EARLIER!
    
    Example:
    Normal journey = 70 mins
    Live journey = 85 mins (delays!)
    Shift = 09:00
    
    Normal leave = 07:50
    Adjusted leave = 07:35 (15 mins earlier!)
    """
    try:
        now = datetime.now()
        
        # Add a 10 minute buffer just in case!
        total_mins_needed = journey_mins + 10
        
        if shift_time:
            # Calculate based on specific shift time
            hour, minute = map(int, shift_time.split(':'))
            shift_dt = now.replace(
                hour=hour,
                minute=minute,
                second=0,
                microsecond=0
            )
            from datetime import timedelta
            leave_time = shift_dt - timedelta(minutes=total_mins_needed)
            return leave_time.strftime('%H:%M')
        else:
            return f"{total_mins_needed} mins before shift"
            
    except Exception as e:
        print(f"Leave time calculation error: {e}")
        return "Check manually"


def get_journey_for_shift(shift_time):
    """
    Gets the complete journey plan for a specific shift.
    
    Combines:
    - Live journey time from Google Maps
    - Calculated departure times
    - Status (on time or delayed)
    
    shift_time = '09:00' or '14:00' etc
    
    This is what powers the journey plan
    card on your dashboard!
    """
    try:
        # Get live journey data
        journey = get_live_journey_time()
        
        if not journey['success']:
            return get_default_journey_for_shift(shift_time)
        
        # Parse shift time
        shift_hour, shift_min = map(int, shift_time.split(':'))
        
        # Work backwards from shift time
        from datetime import timedelta
        shift_dt = datetime.now().replace(
            hour=shift_hour,
            minute=shift_min,
            second=0,
            microsecond=0
        )
        
        # Use live journey time + 10 min buffer
        journey_with_buffer = journey['live_mins'] + 10
        
        leave_home = shift_dt - timedelta(minutes=journey_with_buffer)
        get_ready = leave_home - timedelta(minutes=60)
        bus_time = leave_home
        abbey_st = bus_time + timedelta(minutes=35)
        luas_time = abbey_st + timedelta(minutes=5)
        work_arrival = luas_time + timedelta(minutes=20)
        
        def fmt(dt):
            return dt.strftime('%H:%M')
        
        return {
            'success': True,
            'shift_time': shift_time,
            'get_ready': fmt(get_ready),
            'leave_home': fmt(leave_home),
            'bus_time': fmt(bus_time),
            'abbey_st_arrival': fmt(abbey_st),
            'luas_time': fmt(luas_time),
            'work_arrival': fmt(work_arrival),
            'journey_mins': journey['live_mins'],
            'status': journey['status'],
            'status_type': journey['status_type'],
            'has_delays': journey['has_delays'],
            'delay_mins': journey['delay_mins']
        }
        
    except Exception as e:
        print(f"Journey for shift error: {e}")
        return get_default_journey_for_shift(shift_time)


def get_default_journey():
    """
    Returns default journey data when
    Google Maps API is unavailable.
    Uses the standard 70 minute journey time.
    """
    return {
        'success': False,
        'live_mins': 70,
        'normal_mins': 70,
        'delay_mins': 0,
        'has_delays': False,
        'status': 'Using standard journey time',
        'status_type': 'normal',
        'distance': 'approx 12 km',
        'leave_recommendation': '70 mins before shift',
        'steps': [],
        'origin': JOURNEY_ORIGIN,
        'destination': JOURNEY_DESTINATION
    }


def get_default_journey_for_shift(shift_time):
    """
    Returns default journey times for a shift
    when Google Maps is unavailable.
    Uses standard calculated times.
    """
    try:
        from claude_service import calculate_bus_times
        times = calculate_bus_times(
            shift_time.replace(':', '-').split('-')[0] +
            '-' +
            shift_time.replace(':', '-').split('-')[1]
            if '-' in shift_time
            else shift_time
        )
        times['success'] = False
        times['status'] = 'Standard journey time'
        times['status_type'] = 'normal'
        times['has_delays'] = False
        times['delay_mins'] = 0
        return times
    except:
        return {
            'success': False,
            'status': 'Could not calculate journey time',
            'status_type': 'unknown'
        }