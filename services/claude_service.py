import anthropic
import base64
import json
import re
from config import CLAUDE_KEY, CLAUDE_MODEL, YOUR_NAME
from services.shift_utils import parse_shift_hours

# Create the Claude AI client
# This is like opening a phone line to Claude
client = anthropic.Anthropic(api_key=CLAUDE_KEY)


def read_roster_image(image_path):
    """
    This is the MAIN function of the whole project!
    
    It takes a roster image file and asks Claude AI to read it.
    Claude looks at the image and finds all YOUR shifts.
    
    Think of it like this:
    - You take a photo of your roster
    - You send it to a very smart friend
    - That friend reads it and texts you back your shifts
    - But the friend is Claude AI!
    
    image_path = path to the image file on your computer
    Returns = list of your work shifts this week
    """
    try:
        print(f"Reading roster image: {image_path}")
        
        # Step 1 - Read the image file from your computer
        with open(image_path, 'rb') as image_file:
            image_data = image_file.read()
        
        # Step 2 - Convert image to base64
        # Base64 is a way to send image data as text
        # Think of it like translating a picture into words
        # so we can send it through the internet
        base64_image = base64.b64encode(image_data).decode('utf-8')
        
        # Step 3 - Figure out image type (jpeg or png)
        # We check the first few bytes of the file
        if image_data[:3] == b'\xff\xd8\xff':
            media_type = 'image/jpeg'
        elif image_data[:8] == b'\x89PNG\r\n\x1a\n':
            media_type = 'image/png'
        else:
            media_type = 'image/jpeg'
        
        print(f"Image type detected: {media_type}")
        
        # Step 4 - Send to Claude AI with instructions
        # This is like writing a very detailed question to a smart friend
        response = client.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=1024,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            # This is the image we are sending
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": media_type,
                                "data": base64_image
                            }
                        },
                        {
                            # This is our question/instruction to Claude
                            "type": "text",
                            "text": f"""Look at this work roster image very carefully.

1. Find the Shop section in the roster
2. Read ALL 7 date column headers from LEFT to RIGHT
3. Find the row for {YOUR_NAME} in the Shop section
4. Scan {YOUR_NAME}'s ENTIRE row from LEFT to RIGHT
5. For EVERY column where {YOUR_NAME} has a shift time, include it
6. Only SKIP cells that say: empty, hol, off, bh, tr, al
7. Match each shift to the exact date column above it
8. Calculate hours for each shift (end time minus start time)
9. Add all hours for total weekly hours

Reply in EXACTLY this JSON format and nothing else:
{{
  "workDays": [
    {{"date": "DD/MM", "shift": "H-H", "hours": X}}
  ],
  "totalHours": X
}}"""
                        }
                    ]
                }
            ]
        )
        
        # Step 5 - Get Claude's response
        raw_result = response.content[0].text
        print(f"Claude response: {raw_result}")
        
        # Step 6 - Extract the JSON from Claude's response
        # Claude might add some extra text so we find just the JSON part
        json_match = re.search(r'\{[\s\S]*\}', raw_result)
        
        if not json_match:
            print("Could not find JSON in Claude response")
            return get_error_response("Could not read roster - please try again")
        
        # Step 7 - Parse the JSON into Python data
        schedule_data = json.loads(json_match.group())
        
        print(f"Successfully read {len(schedule_data['workDays'])} work days")
        
        return {
            'success': True,
            'workDays': schedule_data['workDays'],
            'totalHours': schedule_data['totalHours'],
            'raw_response': raw_result
        }
        
    except json.JSONDecodeError as e:
        print(f"JSON parsing error: {e}")
        return get_error_response("Could not understand the roster format")
        
    except anthropic.AuthenticationError:
        print("Claude API key is invalid!")
        return get_error_response("Claude API key error - check your .env file")
        
    except anthropic.RateLimitError:
        print("Claude API rate limit hit!")
        return get_error_response("Too many requests - try again in a moment")
        
    except FileNotFoundError:
        print(f"Image file not found: {image_path}")
        return get_error_response("Image file not found")
        
    except Exception as e:
        print(f"Claude service error: {e}")
        return get_error_response(f"Error reading roster: {str(e)}")


def get_daily_quote(weather_info, shift_info=None):
    """
    Asks Claude to generate a Rajinikanth quote for today!
    
    Claude generates a unique motivational quote every day
    based on your weather and shift situation.
    
    Think of it like:
    - Rajinikanth knows your weather
    - He knows if you have a shift today
    - He gives you the perfect motivational quote!
    """
    try:
        # Build context for Claude
        weather_context = f"""
Weather today: {weather_info.get('temp', 'N/A')}C, 
{weather_info.get('description', 'unknown')},
wind {weather_info.get('wind_speed', 0)} m/s
"""
        
        if shift_info:
            work_context = f"Joel has a shift today: {shift_info}"
            day_type = "work day"
        else:
            work_context = "Joel has no shift today - it is a rest day!"
            day_type = "rest day"
        
        response = client.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=200,
            messages=[
                {
                    "role": "user",
                    "content": f"""You are generating a daily message for Joel who works at Circle K Dublin.
Joel loves Rajinikanth movies and Tamil cinema.
Today is a {day_type}.

{weather_context}
{work_context}

Generate TWO things:

QUOTE: A short Rajinikanth style motivational quote. 
Max 12 words. Mix Tamil movie dialogue with motivation.
Examples:
- "Mind it - today we conquer! Thalaivar style!"
- "En vazhi thani vazhi - your path your rules!"
- "Kabali Da! Show up and show out!"

ADVICE: One friendly sentence of smart advice for today.
If work day mention the weather or journey.
If rest day mention relaxing or recharging.

Reply in EXACTLY this format:
QUOTE: your quote here
ADVICE: your advice here"""
                }
            ]
        )
        
        text = response.content[0].text
        
        # Extract quote and advice
        quote_match = re.search(r'QUOTE: (.+)', text)
        advice_match = re.search(r'ADVICE: (.+)', text)
        
        quote = quote_match.group(1) if quote_match else "Mind it - today we conquer!"
        advice = advice_match.group(1) if advice_match else "Have a great day Joel!"
        
        return {
            'success': True,
            'quote': quote,
            'advice': advice
        }
        
    except Exception as e:
        print(f"Quote generation error: {e}")
        return {
            'success': False,
            'quote': "Mind it - today we conquer!",
            'advice': "Have a wonderful day Joel!"
        }


def calculate_bus_times(shift_time):
    """
    Calculates what time you need to leave home
    based on your shift start time.
    
    This is pure maths - no API needed!
    
    Example:
    Shift = 09:00
    Work backwards:
    09:00 - arrive at work
    08:45 - leave Luas (15 min walk)
    08:25 - take Luas from Abbey St (20 min ride)
    08:20 - arrive Abbey St
    07:45 - take bus from Aldi (35 min ride)
    07:45 - leave home = bus departure time
    06:45 - start getting ready (60 mins before leaving)
    """
    try:
        # Parse the shift time (roster format like "6-2" or "2-10")
        start_hour, _ = parse_shift_hours(shift_time)

        # Convert shift start to minutes since midnight
        shift_minutes = start_hour * 60
        
        # Calculate all the times by working backwards
        # Leave home 70 mins before shift
        leave_home_mins = shift_minutes - 70
        
        # Start getting ready 60 mins before leaving
        get_ready_mins = leave_home_mins - 60
        
        # Bus leaves at same time you leave home
        bus_departure_mins = leave_home_mins
        
        # Arrive Abbey St 35 mins after bus
        abbey_arrival_mins = bus_departure_mins + 35
        
        # Take Luas 5 mins after arriving Abbey St
        luas_departure_mins = abbey_arrival_mins + 5
        
        # Arrive work 20 mins after Luas
        work_arrival_mins = luas_departure_mins + 20
        
        def format_time(mins):
            """Converts minutes to HH:MM format"""
            # Handle times that go past midnight or before midnight
            normalized = ((mins % 1440) + 1440) % 1440
            hours = normalized // 60
            minutes = normalized % 60
            return f"{hours:02d}:{minutes:02d}"
        
        return {
            'get_ready': format_time(get_ready_mins),
            'leave_home': format_time(leave_home_mins),
            'bus_departure': format_time(bus_departure_mins),
            'luas_departure': format_time(luas_departure_mins),
            'work_arrival': format_time(work_arrival_mins)
        }
        
    except Exception as e:
        print(f"Bus time calculation error: {e}")
        return {
            'get_ready': 'N/A',
            'leave_home': 'N/A',
            'bus_departure': 'N/A',
            'luas_departure': 'N/A',
            'work_arrival': 'N/A'
        }


def get_error_response(message):
    """Returns a standard error response"""
    return {
        'success': False,
        'workDays': [],
        'totalHours': 0,
        'error': message
    }