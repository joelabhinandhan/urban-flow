import requests
from datetime import datetime
from config import WEATHER_KEY, DUBLIN_LAT, DUBLIN_LON

def get_current_weather():
    """
    Gets the CURRENT weather in Dublin right now.
    Like checking outside the window but more accurate!
    """
    try:
        # This is the API call to OpenWeather
        # We send our key and Dublin coordinates
        # units=metric means we get Celsius not Fahrenheit
        url = f"https://api.openweathermap.org/data/2.5/weather"
        params = {
            'lat': DUBLIN_LAT,
            'lon': DUBLIN_LON,
            'appid': WEATHER_KEY,
            'units': 'metric'
        }
        
        response = requests.get(url, params=params)
        data = response.json()
        
        # Extract the data we need from the response
        temp = round(data['main']['temp'])
        feels_like = round(data['main']['feels_like'])
        description = data['weather'][0]['description']
        wind_speed = round(data['wind']['speed'])
        humidity = data['main']['humidity']
        
        # Rain is optional - not always raining in Dublin!
        # (well... sometimes it feels like it is!)
        rain = 0
        if 'rain' in data:
            rain = data['rain'].get('1h', 0)
        
        # Get weather ID - used to pick the right emoji
        weather_id = data['weather'][0]['id']
        
        return {
            'temp': temp,
            'feels_like': feels_like,
            'description': description,
            'wind_speed': wind_speed,
            'humidity': humidity,
            'rain': rain,
            'weather_id': weather_id,
            'emoji': get_weather_emoji(weather_id),
            'clothing': get_clothing_advice(temp, description, rain, wind_speed)
        }
        
    except Exception as e:
        print(f"Weather error: {e}")
        # If something goes wrong return default values
        return {
            'temp': 'N/A',
            'feels_like': 'N/A', 
            'description': 'Unable to fetch weather',
            'wind_speed': 0,
            'humidity': 0,
            'rain': 0,
            'weather_id': 800,
            'emoji': 'N/A',
            'clothing': 'Check weather manually today!'
        }


def get_forecast_weather(target_date):
    """
    Gets weather FORECAST for a specific future date.
    Used to show weather for each shift day in your schedule.
    
    target_date = a Python datetime object for the day you want
    """
    try:
        url = "https://api.openweathermap.org/data/2.5/forecast"
        params = {
            'lat': DUBLIN_LAT,
            'lon': DUBLIN_LON,
            'appid': WEATHER_KEY,
            'units': 'metric'
        }
        
        response = requests.get(url, params=params)
        data = response.json()
        
        # The forecast gives us weather every 3 hours for 5 days
        # We need to find the closest one to our target date
        best_match = None
        best_diff = float('inf')
        
        for item in data['list']:
            # Convert the timestamp to a datetime object
            from datetime import datetime
            item_date = datetime.fromtimestamp(item['dt'])
            
            # Calculate how far this forecast is from our target date
            diff = abs((item_date - target_date).total_seconds())
            
            if diff < best_diff:
                best_diff = diff
                best_match = item
        
        if not best_match:
            return get_current_weather()
        
        temp = round(best_match['main']['temp'])
        description = best_match['weather'][0]['description']
        weather_id = best_match['weather'][0]['id']
        wind_speed = round(best_match['wind']['speed'])
        rain = 0
        if 'rain' in best_match:
            rain = best_match['rain'].get('3h', 0)
        
        return {
            'temp': temp,
            'feels_like': round(best_match['main']['feels_like']),
            'description': description,
            'wind_speed': wind_speed,
            'humidity': best_match['main']['humidity'],
            'rain': rain,
            'weather_id': weather_id,
            'emoji': get_weather_emoji(weather_id),
            'clothing': get_clothing_advice(temp, description, rain, wind_speed)
        }
        
    except Exception as e:
        print(f"Forecast error: {e}")
        return get_current_weather()


def get_weather_emoji(weather_id):
    """
    Converts weather code to an emoji.
    OpenWeather uses number codes for weather types.
    
    Example:
    800 = clear sky = sunny emoji
    500-599 = rain = rain emoji
    """
    if weather_id >= 200 and weather_id < 300:
        return 'Thunderstorm'
    elif weather_id >= 300 and weather_id < 400:
        return 'Drizzle'
    elif weather_id >= 500 and weather_id < 600:
        return 'Rain'
    elif weather_id >= 600 and weather_id < 700:
        return 'Snow'
    elif weather_id == 800:
        return 'Clear sky'
    elif weather_id > 800:
        return 'Cloudy'
    else:
        return 'Cloudy'


def get_clothing_advice(temp, description, rain, wind_speed):
    """
    Gives you clothing advice based on the weather.
    No more going to work in a t-shirt when it is freezing!
    
    Think of this like your mum telling you what to wear
    before you leave the house!
    """
    advice = []
    
    # Temperature based advice
    if temp < 5:
        advice.append('Heavy coat essential - very cold today!')
    elif temp < 10:
        advice.append('Wear a warm coat')
    elif temp < 14:
        advice.append('Light jacket recommended')
    elif temp < 18:
        advice.append('Light layers should be fine')
    else:
        advice.append('Warm day - dress light!')
    
    # Rain advice
    if rain > 0 or 'rain' in description.lower():
        advice.append('Bring an umbrella!')
    
    # Wind advice  
    if wind_speed > 10:
        advice.append('Very windy today - hold onto your hat!')
    elif wind_speed > 7:
        advice.append('Quite windy outside')
    
    return ' | '.join(advice)


def get_wmo_emoji(code):
    """Maps an Open-Meteo WMO weather code to an emoji."""
    if code == 0:
        return '☀️'
    if code in (1, 2, 3):
        return '⛅'
    if code in (45, 48):
        return '🌫️'
    if 51 <= code <= 67:
        return '🌧️'
    if 71 <= code <= 77:
        return '❄️'
    if code in (80, 81, 82):
        return '🌦️'
    if 95 <= code <= 99:
        return '⛈️'
    return '⛅'


def get_wmo_description(code):
    """Maps an Open-Meteo WMO weather code to a short description."""
    if code == 0:
        return 'Clear'
    if code in (1, 2, 3):
        return 'Partly cloudy'
    if code in (45, 48):
        return 'Foggy'
    if 51 <= code <= 67:
        return 'Rain'
    if 71 <= code <= 77:
        return 'Snow'
    if code in (80, 81, 82):
        return 'Showers'
    if 95 <= code <= 99:
        return 'Thunderstorm'
    return 'Cloudy'


def _wcode_field(block):
    """Return whichever weather code key the API response is using."""
    if 'weather_code' in block:
        return 'weather_code'
    if 'weathercode' in block:
        return 'weathercode'
    return 'weathercode'


def get_hourly_forecast():
    """
    Gets current conditions, an 8-hour forecast strip, and a 3-day forecast
    from Open-Meteo. Returns empty dict on any error so the template shows
    a 'Weather unavailable' fallback.
    """
    import traceback
    empty = {'current': None, 'hourly': [], 'daily': []}
    try:
        # Use params dict so requests handles URL-encoding (e.g. Europe/Dublin → %2F)
        base_url = "https://api.open-meteo.com/v1/forecast"
        params = {
            'latitude': '53.3498',
            'longitude': '-6.2603',
            'hourly': 'temperature_2m,weather_code,precipitation_probability',
            'daily': 'temperature_2m_max,temperature_2m_min,weather_code',
            'current': 'temperature_2m,weather_code,wind_speed_10m,relative_humidity_2m',
            'timezone': 'Europe/Dublin',
            'forecast_days': '3',
        }

        # Build the prepared request so we can print the exact URL
        req = requests.Request('GET', base_url, params=params).prepare()
        print(f"[Weather] GET {req.url}")

        response = requests.get(base_url, params=params, timeout=8)
        print(f"[Weather] Status: {response.status_code}")

        if not response.ok:
            print(f"[Weather] Error body: {response.text[:600]}")
            return empty

        data = response.json()

        # ── Hourly data ──────────────────────────────────────────
        hourly_block = data.get('hourly', {})
        hourly_times  = hourly_block.get('time', [])
        hourly_temps  = hourly_block.get('temperature_2m', [])
        hourly_codes  = hourly_block.get(_wcode_field(hourly_block), [])
        hourly_precip = hourly_block.get('precipitation_probability', [])

        print(f"[Weather] hourly slots: {len(hourly_times)}, fields: {list(hourly_block.keys())}")

        # ── Find 'now' index (match on YYYY-MM-DDTHH prefix) ────
        current_block = data.get('current', {})
        current_time  = current_block.get('time', '')
        hour_prefix   = current_time[:13]   # "2025-06-16T14"
        now_index = next(
            (i for i, t in enumerate(hourly_times) if t[:13] == hour_prefix),
            0
        )
        print(f"[Weather] current_time={current_time!r}, now_index={now_index}")

        # ── Current conditions ───────────────────────────────────
        wk = _wcode_field(current_block)
        precip_now = (hourly_precip[now_index] if now_index < len(hourly_precip) else 0)
        current = {
            'temp':        round(current_block.get('temperature_2m', 0)),
            'emoji':       get_wmo_emoji(current_block.get(wk, 0)),
            'description': get_wmo_description(current_block.get(wk, 0)),
            'wind':        round(current_block.get('wind_speed_10m', 0)),
            'humidity':    round(current_block.get('relative_humidity_2m', 0)),
            'precip':      precip_now,
        }

        # ── 8-hour strip ─────────────────────────────────────────
        hourly = []
        for i in range(now_index, min(now_index + 10, len(hourly_times))):
            dt = datetime.fromisoformat(hourly_times[i])
            if i == now_index:
                label = 'Now'
            else:
                h12  = dt.hour % 12 or 12
                ampm = 'am' if dt.hour < 12 else 'pm'
                label = f"{h12}{ampm}"
            hourly.append({
                'label':  label,
                'emoji':  get_wmo_emoji(hourly_codes[i] if i < len(hourly_codes) else 0),
                'temp':   round(hourly_temps[i] if i < len(hourly_temps) else 0),
                'is_now': i == now_index,
            })

        # ── 3-day daily forecast ─────────────────────────────────
        daily_block = data.get('daily', {})
        daily_times = daily_block.get('time', [])
        daily_codes = daily_block.get(_wcode_field(daily_block), [])
        daily_max   = daily_block.get('temperature_2m_max', [])
        daily_min   = daily_block.get('temperature_2m_min', [])

        daily = []
        for i, day_str in enumerate(daily_times):
            d = datetime.strptime(day_str, '%Y-%m-%d')
            daily.append({
                'day':   d.strftime('%a'),
                'emoji': get_wmo_emoji(daily_codes[i] if i < len(daily_codes) else 0),
                'high':  round(daily_max[i] if i < len(daily_max) else 0),
                'low':   round(daily_min[i] if i < len(daily_min) else 0),
            })

        print(f"[Weather] OK — {current['temp']}°C, {len(hourly)} hourly, {len(daily)} daily")
        return {'current': current, 'hourly': hourly, 'daily': daily}

    except Exception as e:
        print(f"[Weather] EXCEPTION: {e}")
        print(traceback.format_exc())
        return empty


def get_weather_for_date_string(date_str):
    """
    Gets weather forecast for a date string like '12/05'
    This is used when reading shifts from roster.
    
    date_str = '12/05' means 12th of May
    """
    try:
        from datetime import datetime
        parts = date_str.split('/')
        day = int(parts[0])
        month = int(parts[1])
        year = datetime.now().year
        target = datetime(year, month, day, 9, 0)
        return get_forecast_weather(target)
    except:
        return get_current_weather()