
# Niko Gate

[Русский README](README.ru.md)

> 🌐 Language Notice: Bot interface and web admin panel are available in Russian (RU).

Private Telegram bot for the owner, implementing roles, requests, and relay messaging.

## Where to set BOT token and owner ID

1. Create a `.env` file next to `requirements.txt`.
2. Set parameters:
   ```env
   BOT_TOKEN=your_bot_token
   OWNER_ID=your_telegram_id
   ```

3. You can get your Telegram ID using @userinfobot in Telegram.

A full example is available in `.env.example`.

## Local run

```bash
python -m venv .venv
. .venv/bin/activate
python run.py
```

`run.py` will check dependencies from `requirements.txt`, install missing or incompatible versions if needed, and start the application.

## Server deployment (Ubuntu)

1. Install dependencies:

   ```bash
   sudo apt update
   sudo apt install -y python3.11 python3.11-venv git
   ```
2. Clone the project and configure `.env`.
3. Create environment and run application:

   ```bash
   python3.11 -m venv .venv
   . .venv/bin/activate
   python run.py
   ```
4. Verify launch:

   ```bash
   python run.py
   ```

## Auto-start on reboot (systemd)

Create file `/etc/systemd/system/niko-gate.service`:

```ini
[Unit]
Description=Niko Gate Telegram Bot
After=network.target

[Service]
Type=simple
User=ubuntu
WorkingDirectory=/home/ubuntu/Telegram-assistant
EnvironmentFile=/home/ubuntu/Telegram-assistant/.env
ExecStart=/home/ubuntu/Telegram-assistant/.venv/bin/python run.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

Enable service:

```bash
sudo systemctl daemon-reload
sudo systemctl enable niko-gate
sudo systemctl start niko-gate
sudo systemctl status niko-gate
```

## Webhook mode (optional)

1. Configure domain and SSL (for example via nginx + Let's Encrypt).
2. Set in `.env`:

   ```env
   WEBHOOK_URL=https://your-domain.tld
   WEBHOOK_PATH=/webhook
   WEBHOOK_PORT=8080
   ```
3. Restart service.

## Web admin (IP access)

Web interface runs on a separate port:

```env
WEB_ADMIN_HOST=0.0.0.0
WEB_ADMIN_PORT=8081
WEB_ADMIN_USER=admin
WEB_ADMIN_PASS=change_me
WEB_ADMIN_MAX_ATTEMPTS=5
WEB_ADMIN_BLOCK_SECONDS=900
WEB_ADMIN_SESSION_TTL=43200
```

Open:

```
http://<IP_SERVER>:8081/admin/
```

Login is protected by username/password. After 5 failed attempts, IP is blocked for 15 minutes (configurable via environment variables).

In `/admin/data` you can download a database backup and restore it from a previously downloaded file.

## Docker run (optional)

```bash
docker compose up -d --build
```

## Owner commands

* `/admin` — owner panel
* Reply to user message — quick response
* `/history <user_id> [limit]` — chat history
* `/search <text>` — search messages
* `/dialogs [status]` — list dialogs
* `/archive <user_id>` — archive dialog
* `/export <user_id>` — export chat history

## Content configuration

* Base/full information and contacts: `app/services/content.py`
* Sections are available in `/admin` → "Sections"
