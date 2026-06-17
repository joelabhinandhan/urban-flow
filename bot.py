import os
import asyncio
import logging
from datetime import datetime, time
from telegram import Update, Bot
from telegram.error import Conflict
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    filters,
    ContextTypes
)
from config import (
    TELEGRAM_TOKEN,
    TELEGRAM_CHAT_ID,
    YOUR_NAME,
    WORKPLACE,
    DASHBOARD_PORT
)

logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

from services.claude_service import (
    read_roster_image,
    get_daily_quote,
    calculate_bus_times
)
from services.weather_service import (
    get_current_weather,
    get_weather_for_date_string,
    get_forecast_weather
)
from services.bus_service import get_live_buses, should_leave_now
from services.maps_service import get_journey_for_shift
from services.calendar_service import add_week_to_calendar, get_todays_shift
from services.shift_utils import correct_stale_shift_start
from services.sheets_service import (
    add_week_to_sheets,
    get_monthly_summary,
    get_spreadsheet_link
)
# ✅ Import journey store so Telegram upload also updates dashboard journey plan
from journey_store import save_journey_times
from settings_store import load_settings
from alerts_state import was_sent, mark_sent


def get_dashboard_url():
    import socket
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('8.8.8.8', 80))
        ip = s.getsockname()[0]
        s.close()
        return f"http://{ip}:{DASHBOARD_PORT}"
    except:
        return f"http://localhost:{DASHBOARD_PORT}"


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    dashboard_url = get_dashboard_url()
    welcome_message = f"""
Hi {YOUR_NAME}! Urban Flow is ready!

Here is what I can do:

Send me a roster photo and I will:
   Read all your shifts automatically
   Calculate your journey times
   Save to Google Calendar
   Save to Google Sheets
   Update dashboard journey plan
   Send you your full schedule

Commands:
/start - Show this message
/today - Today's shift and journey plan
/week - This week's schedule
/buses - Live bus times at Stop 833
/weather - Current Dublin weather
/summary - Monthly hours and pay
/help - Help and tips

Your dashboard:
{dashboard_url}
"""
    await update.message.reply_text(welcome_message)


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    help_text = """
Urban Flow Help

How to use:
1. Send a photo of your work roster
2. I read it automatically with AI
3. You get your full schedule back!
4. Shifts saved to Calendar and Sheets!
5. Dashboard journey plan updated!

Tips:
- Make sure roster photo is clear
- Good lighting helps the AI read it
- Duplicate shifts are automatically skipped!

Commands:
/today - Today info
/week - Weekly schedule
/buses - Live buses now
/weather - Dublin weather
/summary - Monthly pay summary
"""
    await update.message.reply_text(help_text)


async def today_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Getting your info for today...")

    try:
        weather = get_current_weather()
        buses = get_live_buses()
        quote_data = get_daily_quote(weather)

        hour = datetime.now().hour
        if hour < 12:
            greeting = "Good morning"
        elif hour < 17:
            greeting = "Good afternoon"
        else:
            greeting = "Good evening"

        message = f"{greeting} {YOUR_NAME}!\n\n"
        message += f'"{quote_data["quote"]}"\n\n'
        message += f"Today is {datetime.now().strftime('%A %d %B %Y')}\n\n"

        message += "WEATHER\n"
        message += f"Temp: {weather['temp']}C\n"
        message += f"Feels like: {weather['feels_like']}C\n"
        message += f"{weather['description'].title()}\n"
        message += f"{weather['clothing']}\n\n"

        message += "LIVE BUSES - Stop 833\n"
        if buses['success'] and buses['buses']:
            for bus in buses['buses'][:3]:
                message += f"{bus['route']} to {bus['destination']}: "
                message += f"{bus['due_display']} ({bus['live_label']})\n"
        else:
            message += "No buses due soon\n"

        message += f"\nDashboard: {get_dashboard_url()}"

        await update.message.reply_text(message)

    except Exception as e:
        logger.error(f"Today command error: {e}")
        await update.message.reply_text("Could not get today's info. Try again!")


async def buses_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Checking live buses at Stop 833...")

    try:
        buses = get_live_buses()

        if not buses['success']:
            await update.message.reply_text("Could not get live bus data right now. Try again!")
            return

        message = "LIVE BUSES - Stop 833\n"
        message += "Aldi Hamilton Gardens\n\n"

        if buses['buses']:
            for bus in buses['buses']:
                status = "LIVE" if bus['is_live'] else "Scheduled"
                message += f"{bus['route']} to {bus['destination']}\n"
                message += f"   Due: {bus['due_display']} ({status})\n\n"
        else:
            message += "No relevant buses due soon\n"
            message += "Routes: 122, 38, 38A, 39A\n"

        await update.message.reply_text(message)

    except Exception as e:
        logger.error(f"Buses command error: {e}")
        await update.message.reply_text("Bus data unavailable. Try again!")


async def weather_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Checking Dublin weather...")

    try:
        weather = get_current_weather()

        message = "DUBLIN WEATHER\n\n"
        message += f"Temperature: {weather['temp']}C\n"
        message += f"Feels like: {weather['feels_like']}C\n"
        message += f"Conditions: {weather['description'].title()}\n"
        message += f"Wind: {weather['wind_speed']} m/s\n"
        message += f"Humidity: {weather['humidity']}%\n\n"
        message += f"What to wear:\n{weather['clothing']}"

        await update.message.reply_text(message)

    except Exception as e:
        logger.error(f"Weather command error: {e}")
        await update.message.reply_text("Weather unavailable. Try again!")


async def summary_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Getting your monthly summary...")

    try:
        summary = get_monthly_summary()
        sheets_link = get_spreadsheet_link()

        message = f"MONTHLY SUMMARY\n"
        message += f"{summary['month']}\n\n"
        message += f"Shifts worked: {summary['shift_count']}\n"
        message += f"Total hours: {summary['total_hours']} hrs\n"
        message += f"Hourly rate: EUR{summary['hourly_rate']}\n"
        message += f"Total earned: EUR{summary['total_pay']}\n\n"

        if sheets_link:
            message += f"Full timesheet:\n{sheets_link}"

        await update.message.reply_text(message)

    except Exception as e:
        logger.error(f"Summary command error: {e}")
        await update.message.reply_text("Could not get summary. Try again!")


async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Handles roster photo sent via Telegram.

    1. Downloads photo
    2. Sends to Claude AI to read shifts
    3. Calculates journey times for each shift
    4. ✅ Saves journey times so dashboard updates
    5. Saves to Google Calendar (skips duplicates)
    6. Saves to Google Sheets (skips duplicates)
    7. Sends full schedule back via Telegram
    """
    await update.message.reply_text("Got your roster photo! Reading it now...")

    try:
        # Download the photo
        photo = update.message.photo[-1]
        photo_file = await context.bot.get_file(photo.file_id)
        photo_path = f"temp_roster_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg"
        await photo_file.download_to_drive(photo_path)

        await update.message.reply_text("Photo saved! Sending to Claude AI...")

        # Read with Claude AI
        roster_data = read_roster_image(photo_path)

        if os.path.exists(photo_path):
            os.remove(photo_path)

        if not roster_data['success']:
            await update.message.reply_text(
                f"Could not read roster: {roster_data.get('error')}\n"
                "Please try with a clearer photo!"
            )
            return

        work_days = roster_data['workDays']
        total_hours = roster_data['totalHours']

        if not work_days:
            await update.message.reply_text(
                "No shifts found in the roster!\n"
                "Make sure the photo shows your name row clearly."
            )
            return

        await update.message.reply_text(f"Found {len(work_days)} shifts! Processing...")

        # Calculate journey times and weather for each shift
        processed_days = []
        journey_data = {}
        weather_data = {}

        for day in work_days:
            bus_times = calculate_bus_times(day['shift'])
            weather = get_weather_for_date_string(day['date'])

            journey_data[day['date']] = bus_times
            weather_data[day['date']] = weather

            processed_days.append({
                **day,
                **bus_times,
                'weather': weather['description'],
                'temp': weather['temp']
            })

        # ✅ Save journey times so dashboard journey plan updates
        save_journey_times(work_days, journey_data)
        print("Journey times saved from Telegram upload")

        # Save to Google Calendar
        await update.message.reply_text("Saving to Google Calendar...")
        calendar_result = add_week_to_calendar(work_days)

        # Save to Google Sheets
        await update.message.reply_text("Saving to Google Sheets...")
        sheets_result = add_week_to_sheets(work_days, journey_data, weather_data)

        # Build schedule message
        message = f"{YOUR_NAME}'s Work Schedule\n"
        message += f"Working {len(work_days)} days this week\n"
        message += f"Total hours: {total_hours} hrs\n"

        if sheets_result['success']:
            message += f"Total pay: EUR{sheets_result['total_pay']}\n"

        message += "\n"

        for day in processed_days:
            weather = weather_data.get(day['date'], {})
            message += f"Date: {day['date']}\n"
            message += f"Shift: {day['shift']} ({day['hours']} hrs)\n"
            message += f"Get ready: {day.get('get_ready', 'N/A')}\n"
            message += f"Leave home: {day.get('leave_home', 'N/A')}\n"
            message += f"Bus from Aldi: {day.get('bus_departure', 'N/A')}\n"
            message += f"Luas Abbey St: {day.get('luas_departure', 'N/A')}\n"
            message += f"Arrive work: {day.get('work_arrival', 'N/A')}\n"
            message += f"Weather: {weather.get('temp', 'N/A')}C "
            message += f"- {weather.get('description', '')}\n"
            message += "\n"

        message += f"Calendar: {calendar_result['added']}/{calendar_result['total']} added\n"
        message += f"Sheets: {sheets_result['added']}/{sheets_result['total']} added\n"
        message += f"Dashboard journey plan updated!\n"
        message += f"\nView dashboard:\n{get_dashboard_url()}"

        await update.message.reply_text(message)

    except Exception as e:
        logger.error(f"Photo handler error: {e}")
        await update.message.reply_text(
            "Something went wrong processing your roster.\n"
            "Please try again with a clearer photo!"
        )


async def send_morning_alert(bot, chat_id, shift_info=None):
    try:
        weather = get_current_weather()
        buses = get_live_buses()
        quote_data = get_daily_quote(weather, shift_info)
        dashboard_url = get_dashboard_url()

        hour = datetime.now().hour
        greeting = "Good morning" if hour < 12 else "Good afternoon"

        if shift_info:
            message = f"{greeting} {YOUR_NAME}!\n\n"
            message += f'"{quote_data["quote"]}"\n\n'
            message += f"{quote_data['advice']}\n\n"
            message += f"Today's shift: {shift_info}\n\n"
            message += f"Weather: {weather['temp']}C - {weather['description']}\n"
            message += f"{weather['clothing']}\n\n"
            if buses['buses']:
                message += "Next buses at Stop 833:\n"
                for bus in buses['buses'][:3]:
                    message += f"{bus['route']}: {bus['due_display']}\n"
        else:
            message = f"{greeting} {YOUR_NAME}!\n\n"
            message += f'"{quote_data["quote"]}"\n\n'
            message += "No shift today - enjoy your rest day!\n\n"
            message += f"Weather: {weather['temp']}C - {weather['description']}\n"
            message += f"{weather['clothing']}\n"

        message += f"\nDashboard: {dashboard_url}"
        await bot.send_message(chat_id=chat_id, text=message)

    except Exception as e:
        logger.error(f"Morning alert error: {e}")


async def check_morning_alert(context: ContextTypes.DEFAULT_TYPE):
    """Sends the daily morning greeting + shift/weather/bus rundown once, at 7am."""
    settings = load_settings()
    if not settings.get('alerts_enabled', {}).get('morning', True):
        return

    now = datetime.now()
    today_str = now.strftime('%Y-%m-%d')
    if now.hour != 7 or was_sent(today_str, 'morning'):
        return

    shift = get_todays_shift()
    shift_info = None
    if shift:
        start = datetime.fromisoformat(shift['start'])
        end = datetime.fromisoformat(shift['end'])
        start = correct_stale_shift_start(start, end)
        shift_info = f"{start.strftime('%H:%M')}-{end.strftime('%H:%M')}"

    await send_morning_alert(context.bot, TELEGRAM_CHAT_ID, shift_info)
    mark_sent(today_str, 'morning')


async def check_leave_now(context: ContextTypes.DEFAULT_TYPE):
    """Nudges when live bus times mean it's time to head out for today's shift."""
    settings = load_settings()
    if not settings.get('alerts_enabled', {}).get('leave_now', True):
        return

    now = datetime.now()
    today_str = now.strftime('%Y-%m-%d')
    if was_sent(today_str, 'leave_now'):
        return

    shift = get_todays_shift()
    if not shift:
        return

    start = datetime.fromisoformat(shift['start'])
    end = datetime.fromisoformat(shift['end'])
    start = correct_stale_shift_start(start, end)
    status = should_leave_now(start.strftime('%H:%M'), now)

    if status['should_leave'] and status['urgency'] == 'high':
        message = f"Time to head out!\n\n{status['reason']}\n\nShift starts at {start.strftime('%H:%M')}."
        await context.bot.send_message(chat_id=TELEGRAM_CHAT_ID, text=message)
        mark_sent(today_str, 'leave_now')


async def check_rain_warning(context: ContextTypes.DEFAULT_TYPE):
    """Sends an umbrella reminder if rain is forecast around today's shift."""
    settings = load_settings()
    if not settings.get('alerts_enabled', {}).get('rain', True):
        return

    now = datetime.now()
    today_str = now.strftime('%Y-%m-%d')
    if was_sent(today_str, 'rain'):
        return

    shift = get_todays_shift()
    if not shift:
        return

    start = datetime.fromisoformat(shift['start'])
    end = datetime.fromisoformat(shift['end'])
    start = correct_stale_shift_start(start, end)
    forecast = get_forecast_weather(start)

    if forecast.get('rain', 0) > 0.5:
        message = (
            f"Rain expected around your shift today "
            f"({forecast['description']}, {forecast['temp']}C).\n\n"
            f"Bring an umbrella!"
        )
        await context.bot.send_message(chat_id=TELEGRAM_CHAT_ID, text=message)
        mark_sent(today_str, 'rain')


async def _post_init(application: Application) -> None:
    """Delete any stale webhook + pending updates before polling starts.
    Prevents the 409 Conflict error that appears when the previous instance
    was killed without cleanly closing its long-poll connection."""
    await application.bot.delete_webhook(drop_pending_updates=True)


async def _error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Silently swallow 409 Conflict errors; log everything else."""
    if isinstance(context.error, Conflict):
        return
    logger.error(f"Bot error: {context.error}")


def run_bot():
    print(f"Starting Urban Flow Telegram Bot...")
    print(f"Bot is ready - send a roster photo to get started!")

    application = (
        Application.builder()
        .token(TELEGRAM_TOKEN)
        .post_init(_post_init)
        .build()
    )

    application.add_handler(CommandHandler("start", start_command))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("today", today_command))
    application.add_handler(CommandHandler("buses", buses_command))
    application.add_handler(CommandHandler("weather", weather_command))
    application.add_handler(CommandHandler("summary", summary_command))
    application.add_handler(MessageHandler(filters.PHOTO, handle_photo))
    application.add_error_handler(_error_handler)

    if application.job_queue:
        application.job_queue.run_repeating(check_morning_alert, interval=60, first=10)
        application.job_queue.run_repeating(check_leave_now, interval=300, first=15)
        application.job_queue.run_repeating(check_rain_warning, interval=1800, first=20)
    else:
        logger.warning("Job queue unavailable - proactive alerts disabled. "
                        "Install python-telegram-bot[job-queue] to enable them.")

    application.run_polling(drop_pending_updates=True)


if __name__ == '__main__':
    run_bot()