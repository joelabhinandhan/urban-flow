import threading
import time
import socket
import os
import sys
import subprocess
import json
import re
import urllib.request
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
NGROK_URL_FILE = os.path.join(BASE_DIR, 'ngrok_url.json')  # app.py reads this file

def get_local_ip():
    """Gets your PC local IP for phone access"""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('8.8.8.8', 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except:
        return 'localhost'

def check_env_file():
    """
    Checks if .env file exists and has all keys.
    Think of it like a pre-flight checklist
    before a plane takes off!
    """
    if not os.path.exists('.env'):
        print("ERROR: .env file not found!")
        print("Please create .env file with your API keys")
        return False

    from dotenv import load_dotenv
    load_dotenv()

    required_keys = [
        'TELEGRAM_TOKEN',
        'CLAUDE_KEY',
        'WEATHER_KEY',
        'MAPS_KEY',
        'TELEGRAM_CHAT_ID'
    ]

    missing = []
    for key in required_keys:
        if not os.getenv(key):
            missing.append(key)

    if missing:
        print(f"ERROR: Missing keys in .env: {', '.join(missing)}")
        return False

    return True

def check_credentials():
    """Checks if Google credentials.json exists"""
    if not os.path.exists('credentials.json'):
        print("WARNING: credentials.json not found!")
        print("Google Calendar and Sheets will not work")
        print("Download it from Google Cloud Console")
        return False
    return True

def start_telegram_bot():
    """
    Starts the Telegram bot in a separate thread.

    A thread is like a separate worker running
    at the same time as the web server.

    Think of it like two people working side by side:
    - Worker 1 = Telegram bot (listens for messages)
    - Worker 2 = Web server (serves the dashboard)

    Both run at the same time on your PC!
    """
    try:
        print("Starting Telegram bot...")
        from bot import run_bot
        run_bot()
    except Exception as e:
        print(f"Telegram bot error: {e}")
        print("Bot stopped but dashboard still running")

def start_web_server():
    """
    Starts the Flask web server.
    This serves your dashboard on port 5000.
    """
    try:
        print("Starting web dashboard...")
        from app import run_app
        run_app()
    except Exception as e:
        print(f"Web server error: {e}")

def send_telegram_message(text):
    """
    Sends a message via the Telegram Bot HTTP API directly.
    Used here instead of the async python-telegram-bot library
    because this runs from a plain background thread.
    """
    from config import TELEGRAM_TOKEN, TELEGRAM_CHAT_ID
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        return
    try:
        url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
        data = json.dumps({'chat_id': TELEGRAM_CHAT_ID, 'text': text}).encode('utf-8')
        req = urllib.request.Request(url, data=data, headers={'Content-Type': 'application/json'})
        urllib.request.urlopen(req, timeout=10)
    except Exception as e:
        print(f"Telegram notify error: {e}")


def clear_telegram_webhook():
    """
    Calls deleteWebhook before the bot thread starts so Telegram forgets
    any stale long-poll connection from the previous run. This is the main
    defence against the 409 Conflict error on startup.
    """
    from config import TELEGRAM_TOKEN
    if not TELEGRAM_TOKEN:
        return
    try:
        url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/deleteWebhook?drop_pending_updates=true"
        urllib.request.urlopen(url, timeout=8)
        print("Telegram: stale webhook cleared")
    except Exception as e:
        print(f"Telegram webhook clear: {e}")

def start_cloudflare_tunnel():
    """
    Starts a Cloudflare Quick Tunnel so the dashboard is reachable from
    any device/network. Writes the public URL to ngrok_url.json (same file
    app.py already reads) and sends it to Telegram.

    Requires cloudflared.exe in the project folder or on PATH.
    Free, no account needed, EU servers auto-selected, no rate limits.
    """
    time.sleep(2)  # wait for Flask to start

    cloudflared_path = os.path.join(BASE_DIR, 'cloudflared.exe')
    if not os.path.exists(cloudflared_path):
        cloudflared_path = 'cloudflared'  # fall back to PATH

    if not os.path.exists(cloudflared_path) and cloudflared_path == 'cloudflared':
        print("cloudflared.exe not found — skipping tunnel. Download from:")
        print("https://github.com/cloudflare/cloudflared/releases")
        return

    from config import DASHBOARD_PORT
    process = subprocess.Popen(
        [cloudflared_path, 'tunnel', '--url', f'http://localhost:{DASHBOARD_PORT}'],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE
    )

    # cloudflared prints the tunnel URL to stderr; extract it with regex
    url_pattern = re.compile(r'https://[a-z0-9\-]+\.trycloudflare\.com')
    for line in process.stderr:
        text = line.decode('utf-8', errors='replace')
        match = url_pattern.search(text)
        if match:
            url = match.group(0)
            print(f"\n{'='*50}")
            print(f"  MOBILE URL: {url}")
            print(f"{'='*50}\n")

            with open(NGROK_URL_FILE, 'w') as f:
                json.dump({'url': url}, f)

            send_telegram_message(
                "🌐 UrbanFlow is live!\n"
                "Cloudflare Tunnel — fast EU servers, no rate limits\n\n"
                "📱 Mobile URL:\n"
                f"{url}"
            )
            break

def print_startup_banner():
    """
    Prints a nice startup message so you know
    everything is running correctly!
    """
    ip = get_local_ip()
    print("\n")
    print("=" * 50)
    print("   URBAN FLOW - Starting up!")
    print("=" * 50)
    print(f"   Time: {datetime.now().strftime('%H:%M:%S')}")
    print(f"   Date: {datetime.now().strftime('%A %d %B %Y')}")
    print("=" * 50)
    print(f"   Dashboard on this PC:")
    print(f"   http://localhost:5000")
    print(f"")
    print(f"   Dashboard on your PHONE:")
    print(f"   http://{ip}:5000")
    print(f"")
    print(f"   Make sure phone is on same WiFi!")
    print("=" * 50)
    print(f"   Telegram bot: Starting...")
    print(f"   Web dashboard: Starting...")
    print("=" * 50)
    print(f"")
    print(f"   To stop: Press Ctrl+C")
    print(f"")

def main():
    """
    The MAIN function that starts everything!

    Order of operations:
    1. Check all config files exist
    2. Print startup banner
    3. Start Telegram bot in background thread
    4. Start web server in main thread

    Why background thread for bot?
    Because run_bot() runs forever (infinite loop)
    If we ran it first the web server would never start!
    So we put bot in background and web server in front.

    Think of it like:
    - Opening two apps on your phone at same time
    - Both run simultaneously!
    """
    print("Checking configuration...")

    if not check_env_file():
        print("\nPlease fix your .env file and try again!")
        input("Press Enter to exit...")
        sys.exit(1)

    check_credentials()

    from config import check_config
    check_config()

    print_startup_banner()

    time.sleep(1)

    # Clear any stale Telegram webhook from the previous run before starting
    # the bot — this is what prevents the 409 Conflict error on startup
    clear_telegram_webhook()

    # Start Telegram bot in background thread
    # daemon=True means it stops when main program stops
    bot_thread = threading.Thread(
        target=start_telegram_bot,
        daemon=True,
        name="TelegramBot"
    )
    bot_thread.start()

    print("Telegram bot started in background!")
    time.sleep(2)

    # Start Cloudflare tunnel in background thread (mobile/remote access)
    tunnel_thread = threading.Thread(
        target=start_cloudflare_tunnel,
        daemon=True,
        name="CloudflareTunnel"
    )
    tunnel_thread.start()

    # Start web server in main thread
    # This blocks here until you press Ctrl+C
    print("Starting web server...")
    start_web_server()


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print("\n")
        print("=" * 50)
        print("   Urban Flow stopped. Goodbye!")
        print("=" * 50)
        sys.exit(0)