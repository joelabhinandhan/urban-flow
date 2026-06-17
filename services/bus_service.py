import requests
from config import BUS_STOP_ID, RELEVANT_BUS_ROUTES

def get_live_buses():
    """
    Gets live bus times from Stop 833.
    
    This uses the TFI (Transport for Ireland) real-time API.
    It's completely FREE - no API key needed!
    
    Think of it like the board at the bus stop
    but on your phone/dashboard instead.
    """
    try:
        # TFI Real Time Passenger Information API
        # stopid=833 is your bus stop at Aldi Hamilton Gardens
        url = "https://data.smartdublin.ie/cgi-bin/rtpi/realtimebusinformation"
        params = {
            'stopid': BUS_STOP_ID,
            'format': 'json'
        }
        
        response = requests.get(url, params=params, timeout=10)

        # Guard against non-200 responses or non-JSON bodies (the RTPI API
        # sometimes returns an HTML error page instead of JSON)
        if response.status_code != 200:
            return get_no_buses_response()

        try:
            data = response.json()
        except ValueError:
            return get_no_buses_response()

        # Check if we got results back
        if data.get('errorcode') != '0' or not data.get('results'):
            return get_no_buses_response()
        
        all_buses = data['results']
        
        # Filter only the buses we care about
        # We only want 122, 38, 38A, 39A
        relevant_buses = []
        for bus in all_buses:
            if bus.get('route') in RELEVANT_BUS_ROUTES:
                relevant_buses.append(bus)
        
        # Sort by due time so earliest bus is first
        relevant_buses.sort(key=lambda x: int(x.get('duetime', 999)))
        
        # Take only the next 5 buses
        relevant_buses = relevant_buses[:5]
        
        if not relevant_buses:
            return get_no_buses_response()
        
        # Format the bus data nicely
        formatted_buses = []
        for bus in relevant_buses:
            due_time = bus.get('duetime', '0')
            
            # Format the due time nicely
            if due_time == '0':
                due_display = 'Due now!'
                due_mins = 0
            else:
                due_display = f"{due_time} mins"
                due_mins = int(due_time)
            
            # Check if this is real time or scheduled
            # monitored=true means it is using GPS tracking
            is_live = bus.get('monitored', 'false') == 'true'
            
            formatted_buses.append({
                'route': bus.get('route', '?'),
                'destination': bus.get('destination', 'Unknown'),
                'due_display': due_display,
                'due_mins': due_mins,
                'is_live': is_live,
                'live_label': 'Live' if is_live else 'Scheduled'
            })
        
        return {
            'success': True,
            'buses': formatted_buses,
            'stop_id': BUS_STOP_ID,
            'stop_name': 'Aldi Hamilton Gardens (Stop 833)'
        }
        
    except requests.exceptions.Timeout:
        # Bus API took too long to respond
        return {
            'success': False,
            'buses': [],
            'error': 'Bus data timed out - check again in a moment',
            'stop_name': 'Aldi Hamilton Gardens (Stop 833)'
        }
    except Exception as e:
        print(f"Bus service error: {e}")
        return {
            'success': False,
            'buses': [],
            'error': 'Live bus data unavailable right now',
            'stop_name': 'Aldi Hamilton Gardens (Stop 833)'
        }


def get_no_buses_response():
    """
    Returns a friendly message when no relevant buses are found.
    This might happen late at night or very early morning.
    """
    return {
        'success': True,
        'buses': [],
        'message': 'No buses due soon at Stop 833',
        'stop_name': 'Aldi Hamilton Gardens (Stop 833)'
    }


def get_next_bus_for_route(route_number):
    """
    Gets the next bus for a specific route.
    
    Example: get_next_bus_for_route('122')
    Returns the next 122 bus coming to your stop.
    
    Useful for planning - 'when is the next 122?'
    """
    try:
        bus_data = get_live_buses()
        
        if not bus_data['success']:
            return None
        
        for bus in bus_data['buses']:
            if bus['route'] == str(route_number):
                return bus
        
        return None
        
    except Exception as e:
        print(f"Error getting next bus for route {route_number}: {e}")
        return None


def should_leave_now(shift_start_time, current_time=None):
    """
    Calculates if you should leave home NOW based on:
    - Your shift start time
    - Current live bus times
    - Normal journey time (70 mins)
    
    This is like having a smart alarm that checks
    real bus times before telling you to leave!
    
    shift_start_time = 'HH:MM' string like '09:00'
    """
    try:
        from datetime import datetime, timedelta
        
        if current_time is None:
            current_time = datetime.now()
        
        # Parse shift start time
        shift_hour, shift_min = map(int, shift_start_time.split(':'))
        
        # Create datetime for shift start today
        shift_start = current_time.replace(
            hour=shift_hour,
            minute=shift_min,
            second=0,
            microsecond=0
        )
        
        # Calculate when you should leave home
        # 70 mins before shift = normal leave time
        normal_leave_time = shift_start - timedelta(minutes=70)
        
        # Get live bus data
        bus_data = get_live_buses()
        
        # Calculate minutes until you need to leave
        mins_until_leave = (normal_leave_time - current_time).total_seconds() / 60
        
        # Check if any bus will get you there on time
        if bus_data['success'] and bus_data['buses']:
            next_bus_mins = bus_data['buses'][0]['due_mins']
            
            # If next bus comes after you need to leave
            # suggest leaving earlier
            if next_bus_mins > mins_until_leave + 5:
                return {
                    'should_leave': True,
                    'reason': f'Next bus in {next_bus_mins} mins - leave soon!',
                    'urgency': 'high'
                }
        
        if mins_until_leave <= 10:
            return {
                'should_leave': True,
                'reason': 'Time to leave now!',
                'urgency': 'high'
            }
        elif mins_until_leave <= 20:
            return {
                'should_leave': False,
                'reason': f'Leave in {round(mins_until_leave)} mins',
                'urgency': 'medium'
            }
        else:
            return {
                'should_leave': False,
                'reason': f'Leave in {round(mins_until_leave)} mins',
                'urgency': 'low'
            }
            
    except Exception as e:
        print(f"Should leave error: {e}")
        return {
            'should_leave': False,
            'reason': 'Check your journey time manually',
            'urgency': 'low'
        }