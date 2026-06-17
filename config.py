import os
from dotenv import load_dotenv

# This line reads your .env file
# Think of it like opening a safe and taking out all the keys
load_dotenv()

# ── Telegram Settings ──
# Your bot token - like your bot's password
TELEGRAM_TOKEN = os.getenv('TELEGRAM_TOKEN')

# Your personal chat ID - tells the bot WHERE to send messages
TELEGRAM_CHAT_ID = os.getenv('TELEGRAM_CHAT_ID')

# ── Claude AI Settings ──
# Your Claude API key - lets you use Claude AI
CLAUDE_KEY = os.getenv('CLAUDE_KEY')

# Which Claude model to use
# claude-opus-4-5 is the smartest one - good for reading roster images
CLAUDE_MODEL = 'claude-opus-4-5'

# ── Weather Settings ──
# OpenWeather API key
WEATHER_KEY = os.getenv('WEATHER_KEY')

# Dublin coordinates - latitude and longitude
# These tell the weather API exactly where Dublin is
DUBLIN_LAT = 53.3498
DUBLIN_LON = -6.2603

# ── Google Maps Settings ──
MAPS_KEY = os.getenv('MAPS_KEY')

# Your journey - from home bus stop to work
# Change these if your route is different!
JOURNEY_ORIGIN = 'Aldi Hamilton Gardens, Dublin'
JOURNEY_DESTINATION = 'Circle K The Point, Dublin'

# ── Journey Time Settings ──
# How many minutes BEFORE your shift you need to leave home
# 80 minutes = 35 min bus + 10 min wait + 20 min Luas + 15 min walk buffer
LEAVE_BEFORE_SHIFT_MINS = 80

# How long before leaving home you should start getting ready
GET_READY_BEFORE_LEAVING_MINS = 60

# ── Your Personal Settings ──
YOUR_NAME = 'Joel'
WORKPLACE = 'Circle K The Point'
HOURLY_RATE = 14.15  # Your hourly pay in euros

# ── Bus Stop Settings ──
# Stop 833 is your bus stop at Aldi Hamilton Gardens
BUS_STOP_ID = '833'

# These are the bus routes you can take
RELEVANT_BUS_ROUTES = ['122', '38', '38A', '39A']

# ── Dashboard Settings ──
# Port 5000 means your dashboard runs at http://localhost:5000
DASHBOARD_PORT = 5000

# This is your PC's local IP - phones on same WiFi use this to access dashboard
# We will find this automatically when the app starts
DASHBOARD_HOST = '0.0.0.0'

# ── Google API Settings ──
# These files are created when you first login with Google
TOKEN_FILE = 'token.json'
CREDENTIALS_FILE = 'credentials.json'

# These are the permissions we ask Google for
# calendar - to create/read calendar events
# spreadsheets - to read/write Google Sheets
GOOGLE_SCOPES = [
    'https://www.googleapis.com/auth/calendar',
    'https://www.googleapis.com/auth/spreadsheets'
]

# ── Safety Check ──
# This checks if all required keys are present
# If any key is missing it tells you which one
def check_config():
    required = {
        'TELEGRAM_TOKEN': TELEGRAM_TOKEN,
        'TELEGRAM_CHAT_ID': TELEGRAM_CHAT_ID,
        'CLAUDE_KEY': CLAUDE_KEY,
        'WEATHER_KEY': WEATHER_KEY,
        'MAPS_KEY': MAPS_KEY,
    }
    
    missing = []
    for name, value in required.items():
        if not value:
            missing.append(name)
    
    if missing:
        print(f"WARNING - Missing keys in .env file: {', '.join(missing)}")
        return False
    
    print("All API keys loaded successfully!")
    return True