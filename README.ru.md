# Niko Gate

[English README](README.md)

> 🌐 Интерфейс бота и веб-панель администратора доступны на русском языке.

Приватный Telegram-бот для владельца: поддерживает роли, запросы и пересылку сообщений.

## Где указать токен бота и ID владельца

1. Создайте файл `.env` рядом с `requirements.txt`.
2. Задайте параметры:
   ```env
   BOT_TOKEN=your_bot_token
   OWNER_ID=your_telegram_id
   ```

3. Свой Telegram ID можно узнать у @userinfobot в Telegram.

Полный пример есть в `.env.example`.

## Локальный запуск

```bash
python -m venv .venv
. .venv/bin/activate
python run.py
```

`run.py` проверяет зависимости из `requirements.txt`, при необходимости устанавливает отсутствующие пакеты или подходящие версии и запускает приложение.

## Развёртывание на сервере (Ubuntu)

1. Установите зависимости:

   ```bash
   sudo apt update
   sudo apt install -y python3.11 python3.11-venv git
   ```
2. Клонируйте проект и настройте `.env`.
3. Создайте виртуальное окружение и запустите приложение:

   ```bash
   python3.11 -m venv .venv
   . .venv/bin/activate
   python run.py
   ```
4. Проверьте запуск:

   ```bash
   python run.py
   ```

## Автозапуск после перезагрузки (systemd)

Создайте файл `/etc/systemd/system/niko-gate.service`:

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

Включите службу:

```bash
sudo systemctl daemon-reload
sudo systemctl enable niko-gate
sudo systemctl start niko-gate
sudo systemctl status niko-gate
```

## Режим вебхука (необязательно)

1. Настройте домен и SSL (например, через nginx и Let's Encrypt).
2. Задайте в `.env`:

   ```env
   WEBHOOK_URL=https://your-domain.tld
   WEBHOOK_PATH=/webhook
   WEBHOOK_PORT=8080
   ```
3. Перезапустите службу.

## Веб-панель администратора (доступ по IP)

Веб-интерфейс работает на отдельном порту:

```env
WEB_ADMIN_HOST=0.0.0.0
WEB_ADMIN_PORT=8081
WEB_ADMIN_USER=admin
WEB_ADMIN_PASS=change_me
WEB_ADMIN_MAX_ATTEMPTS=5
WEB_ADMIN_BLOCK_SECONDS=900
WEB_ADMIN_SESSION_TTL=43200
```

Откройте:

```
http://<IP_SERVER>:8081/admin/
```

Для входа требуются имя пользователя и пароль. После пяти неудачных попыток IP-адрес блокируется на 15 минут; эти параметры задаются переменными окружения.

На странице `/admin/data` можно скачать резервную копию базы данных или восстановить её из ранее скачанного файла.

## Запуск в Docker (необязательно)

```bash
docker compose up -d --build
```

## Команды владельца

* `/admin` — панель владельца
* Ответ на сообщение пользователя — быстрый ответ
* `/history <user_id> [limit]` — история переписки
* `/search <text>` — поиск сообщений
* `/dialogs [status]` — список диалогов
* `/archive <user_id>` — архивировать диалог
* `/export <user_id>` — экспорт истории переписки

## Настройка содержимого

* Краткая и полная информация, а также контакты: `app/services/content.py`
* Разделы доступны в `/admin` → «Разделы»
