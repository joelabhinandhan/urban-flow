# Urban Flow — Deployment Reference

This is a **reference doc only** — no infrastructure has been changed. It
describes how you *could* move Urban Flow off your home PC onto an
always-on server, and what to watch out for. Read it before you actually
attempt a deployment.

Urban Flow currently runs as a single process (`python run.py`) that:
- Starts the Telegram bot (`bot.py`'s `run_bot()`) on a background thread,
  using **long-polling** (`application.run_polling()`), now with 3
  repeating `job_queue` jobs (morning alert, leave-now check, rain check).
- Starts the Flask dashboard (`app.py`'s `run_app()`) on the main thread via
  `socketio.run(...)` on port `5000`.

Both need to be **always running** for the proactive alerts and dashboard to
be useful — that shapes every choice below.

---

## 1. VM vs PaaS

| | **Small always-on VM** (Oracle Cloud free tier, Raspberry Pi, cheap VPS) | **PaaS** (Render, Railway, Fly.io) |
|---|---|---|
| Long-lived processes (bot polling, job_queue) | ✅ Native fit — just run `python run.py` | ⚠️ Possible, but most free/hobby tiers spin services down when idle, which kills polling and scheduled jobs |
| Persistent local files (`*.json`, `token.json`) | ✅ Normal disk, survives reboots | ❌ Ephemeral filesystem on redeploy unless you pay for a volume |
| Cost | Free (Oracle/Pi) or a few EUR/month (VPS) | Free tiers exist but with the caveats above; paid tiers needed for "always on" + volumes |
| Ops effort | You manage OS updates, process supervision | Platform handles restarts/health checks |

**Recommendation for this project**: a small VM (Oracle Cloud "Always Free"
ARM instance, or a Raspberry Pi at home) is the better fit. Urban Flow is a
single lightweight personal app with two long-lived processes and several
local JSON files — exactly the shape that PaaS "serverless/web service"
models fight against. A VM lets you run things almost exactly as they run
on your PC today.

---

## 2. Process layout

### Current (on your PC, via `run.py`)
```
run.py
 ├── Thread: bot.py -> run_bot() -> application.run_polling()
 └── Main thread: app.py -> run_app() -> socketio.run(...)
```

This works fine for a desktop app you start/stop manually, but on a server
you want each piece to be independently restartable and visible to a
process manager. Two changes:

### a) Split into two separate OS processes

Instead of a background thread, run the bot as its own process:

```bash
# Process 1 — dashboard
gunicorn -k eventlet -w 1 -b 0.0.0.0:5000 app:app

# Process 2 — telegram bot
python bot.py
```

`bot.py` already has `if __name__ == '__main__': run_bot()`, so it can run
standalone. `run.py` becomes a *local dev convenience* only — on a server,
each process is started/supervised independently (e.g. via `systemd` units
or a process manager like `supervisord`/`pm2`).

Why separate processes:
- If the bot crashes (e.g. a transient Telegram API error), it can restart
  without taking the dashboard down, and vice versa.
- `gunicorn` + a real process manager gives you restart-on-crash, log
  rotation, and boot-time startup — things a Python thread can't.

### b) Flask-SocketIO needs an async-capable worker

`socketio.run(...)` (as used in dev) is fine locally, but for a server you
should front Flask-SocketIO with `gunicorn` using the `eventlet` worker
class (already a transitive dependency via `python-socketio`):

```bash
gunicorn -k eventlet -w 1 -b 0.0.0.0:5000 app:app
```

Keep `-w 1` (one worker) — Flask-SocketIO's default setup doesn't share
WebSocket state across multiple worker processes without extra config
(a message queue like Redis), which is overkill for a single-user app.

### c) Example systemd units

```ini
# /etc/systemd/system/urbanflow-web.service
[Unit]
Description=Urban Flow Dashboard
After=network.target

[Service]
WorkingDirectory=/opt/urban-flow
ExecStart=/opt/urban-flow/venv/bin/gunicorn -k eventlet -w 1 -b 0.0.0.0:5000 app:app
Restart=always
EnvironmentFile=/opt/urban-flow/.env

[Install]
WantedBy=multi-user.target
```

```ini
# /etc/systemd/system/urbanflow-bot.service
[Unit]
Description=Urban Flow Telegram Bot
After=network.target

[Service]
WorkingDirectory=/opt/urban-flow
ExecStart=/opt/urban-flow/venv/bin/python bot.py
Restart=always
EnvironmentFile=/opt/urban-flow/.env

[Install]
WantedBy=multi-user.target
```

`Restart=always` covers the resilience case that `run.py`'s
`daemon=True` thread doesn't — if the bot thread silently dies inside
`run.py`, the dashboard keeps running with no bot and no obvious sign
anything's wrong; as a separate systemd service it gets restarted and
logged.

---

## 3. Headless Google OAuth

Urban Flow's Sheets/Calendar access uses `credentials.json` (OAuth client)
+ `token.json` (the resulting user token with a refresh token). The first
login calls `flow.run_local_server(port=8080)`, which **opens a browser** —
not possible on a headless server.

**The fix is to generate `token.json` once on a machine with a browser
(your PC), then copy it to the server:**

1. On your PC, with `credentials.json` in place and `token.json` deleted (or
   missing), run anything that triggers the OAuth flow (e.g. `python
   run.py` and load the dashboard, or any Sheets/Calendar call) and complete
   the browser consent screen. This writes a fresh `token.json` containing
   an `access_token` + `refresh_token`.
2. Copy both `credentials.json` and `token.json` to the server, into the
   same project directory (same relative paths the app expects:
   `./credentials.json`, `./token.json` per `config.py`'s `TOKEN_FILE` /
   `CREDENTIALS_FILE`).
3. As long as the refresh token is valid, the server can silently refresh
   `access_token` indefinitely without further browser interaction — the
   Google client libraries do this automatically when a request fails due
   to an expired access token.

**Refresh-token longevity gotchas** (directly relevant — this is the same
class of bug you've already hit once with `invalid_grant: Bad Request`):
- If your Google Cloud OAuth consent screen is in **"Testing"** mode,
  refresh tokens expire after **7 days** regardless of use. Publish the app
  (even just to "Production" with your own account as the only user) to get
  long-lived refresh tokens.
- A refresh token is invalidated if: the user revokes app access in their
  Google Account, the password is changed, the token isn't used for 6
  months, or the project's OAuth client is deleted/regenerated.
- If you ever see `invalid_grant: Bad Request` again, the fix is the same
  procedure: delete `token.json`, re-run the OAuth flow on a machine with a
  browser, and redeploy the new `token.json`.

---

## 4. Persistent JSON state

Urban Flow stores several pieces of state as local JSON/text files in the
project root:

- `journey_times.json` — cached journey/bus times per shift
- `dashboard_settings.json` — theme, quote style, weekly goal, payday
  reference, pay frequency, alert toggles
- `alerts_state.json` — dedup tracking so each proactive alert fires once/day
- `spreadsheet_id.txt` — the linked Google Sheet ID
- `token.json` / `credentials.json` — Google OAuth (see §3)

**On a VM**: these just live on disk as normal files — no special handling
needed beyond normal backups.

**On PaaS**: most platforms use an ephemeral filesystem — anything written
at runtime is **lost on every redeploy or restart**. If you ever go the PaaS
route, you'd need to either:
- Attach a persistent volume/disk (e.g. Render/Fly.io paid volumes) and
  point all of the above files at a path inside it, or
- Migrate this state into an external store (a small SQLite file on a
  volume, or a hosted key-value store) — a larger change than this plan
  covers.

This ephemeral-filesystem problem is the other big argument for the VM
route in §1: it makes "just run the app the same way it runs locally" true
on a server too.

---

## 5. HTTPS / external access

The dashboard currently serves plain HTTP on port 5000, reachable on your
home WiFi via `http://<local-ip>:5000`. For access from outside your home
network you need a public hostname + HTTPS.

### Option A — nginx + Let's Encrypt (recommended for a VM)

1. Point a domain/subdomain (or use the VM's public IP with a free dynamic
   DNS name) at the VM.
2. Install `nginx`, add a reverse proxy site:
   ```nginx
   server {
       listen 80;
       server_name urbanflow.example.com;

       location / {
           proxy_pass http://127.0.0.1:5000;
           proxy_http_version 1.1;
           proxy_set_header Upgrade $http_upgrade;
           proxy_set_header Connection "upgrade";
           proxy_set_header Host $host;
       }
   }
   ```
   The `Upgrade`/`Connection` headers are required for Flask-SocketIO's
   WebSocket transport to work behind nginx.
3. Run `certbot --nginx` to get a free Let's Encrypt certificate and
   auto-configure HTTPS + redirect.

### Option B — ngrok (quick/occasional access only)

`ngrok.exe` is already present in this project. It's fine for "show my
phone the dashboard for an afternoon while testing" but **not** suitable as
a permanent solution:
- Free ngrok URLs change on every restart.
- It depends on your PC staying on and the tunnel process staying alive —
  doesn't solve the "always-on" requirement that the proactive alerts need.

### Telegram webhook mode (future optimization)

Once you have HTTPS via Option A, `bot.py` could switch from
`application.run_polling()` to `application.run_webhook(...)`, registering
the public HTTPS URL with Telegram so updates are pushed instead of polled.
This reduces idle network traffic and is the standard production pattern —
but polling works fine and requires zero extra setup, so this is purely an
optional follow-up once HTTPS is already in place for the dashboard.

---

## Summary checklist (if/when you do this for real)

- [ ] Provision a small always-on VM (Oracle Cloud free tier ARM instance is
      a good default)
- [ ] Copy the project (excluding `venv/`), create a fresh `venv`, `pip
      install -r requirements.txt`
- [ ] Copy `.env`, `credentials.json`, and a freshly-generated `token.json`
      (see §3) to the server
- [ ] Create `urbanflow-web.service` and `urbanflow-bot.service` systemd
      units (see §2c), `systemctl enable --now` both
- [ ] Install nginx + certbot, reverse-proxy port 5000 with WebSocket
      headers, get HTTPS via Let's Encrypt (see §5)
- [ ] Verify `journey_times.json`, `dashboard_settings.json`,
      `alerts_state.json`, `spreadsheet_id.txt` are writable and persist
      across a service restart
- [ ] Confirm proactive alerts fire (check `alerts_state.json` and Telegram)
      and the dashboard loads over HTTPS from your phone on mobile data
      (not home WiFi)
