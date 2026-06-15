# Niko Gate

Приватный Telegram-бот для владельца, реализующий роли, заявки и relay-переписку.

## Где указывать ID владельца и токен бота

1. Создайте файл `.env` рядом с `requirements.txt`.
2. Укажите параметры:
   ```env
   BOT_TOKEN=ваш_токен_бота
   OWNER_ID=ваш_telegram_id
   ```
3. ID владельца можно получить у @userinfobot в Telegram.

Полный пример доступен в `.env.example`.

## Локальный запуск

```bash
python -m venv .venv
. .venv/bin/activate
python run.py
```

`run.py` проверит зависимости из `requirements.txt`, установит отсутствующие или неподходящие версии и запустит приложение.

## Установка на сервер (Ubuntu)

1. Установите зависимости:
   ```bash
   sudo apt update
   sudo apt install -y python3.11 python3.11-venv git
   ```
2. Склонируйте проект и настройте `.env`.
3. Создайте окружение и запустите приложение:
   ```bash
   python3.11 -m venv .venv
   . .venv/bin/activate
   python run.py
   ```
4. Проверьте запуск:
   ```bash
   python run.py
   ```

## Автозагрузка при рестарте (systemd)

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

Активируйте сервис:

```bash
sudo systemctl daemon-reload
sudo systemctl enable niko-gate
sudo systemctl start niko-gate
sudo systemctl status niko-gate
```

## Webhook режим (опционально)

1. Настройте домен и SSL (например, через nginx + Let's Encrypt).
2. Укажите в `.env`:
   ```env
   WEBHOOK_URL=https://your-domain.tld
   WEBHOOK_PATH=/webhook
   WEBHOOK_PORT=8080
   ```
3. Перезапустите сервис.

## Web admin (по IP)

Веб-интерфейс запускается по IP на отдельном порту:

```env
WEB_ADMIN_HOST=0.0.0.0
WEB_ADMIN_PORT=8081
WEB_ADMIN_USER=admin
WEB_ADMIN_PASS=change_me
WEB_ADMIN_MAX_ATTEMPTS=5
WEB_ADMIN_BLOCK_SECONDS=900
WEB_ADMIN_SESSION_TTL=43200
```

Откройте `http://<IP_СЕРВЕРА>:8081/admin/`.

Вход защищен логином/паролем. После 5 неверных попыток IP блокируется на 15 минут (параметры настраиваются переменными окружения).

В разделе `/admin/data` можно скачать резервную копию базы данных и восстановить базу из ранее скачанного файла.

## Запуск через Docker (опционально)

```bash
docker compose up -d --build
```

## Основные команды владельца

- `/admin` — панель владельца
- Reply на сообщение пользователя — быстрый ответ
- `/history <user_id> [limit]` — история диалога
- `/search <текст>` — поиск по сообщениям
- `/dialogs [status]` — список диалогов
- `/archive <user_id>` — архивирование диалога
- `/export <user_id>` — экспорт переписки в файл

## Настройка контента

- Базовая/полная информация и контакты: `app/services/content.py`
- Разделы: доступны в `/admin` → «Разделы»
