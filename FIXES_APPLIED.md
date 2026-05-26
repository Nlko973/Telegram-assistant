# Server Error Fixes Applied

## Issues Fixed

### 1. **TypeError: handle_start() missing 1 required positional argument: 'db_user'**

**Root Cause:** 
The `UserMiddleware` was not consistently injecting the `db_user` parameter into the handler context for all Telegram event types. If `from_user` attribute was missing or None, the middleware would return early without setting `db_user` in the data dict, causing handlers to fail.

**Fix in `app/middlewares/user.py`:**
- Changed middleware to **always** set `data["db_user"]`, even if `telegram_user` is None
- Now explicitly handles both cases: sets `db_user` to the database user object or None
- This guarantees handlers receive the `db_user` context variable regardless of event type

**Before:**
```python
async def __call__(self, handler, event: TelegramObject, data: dict) -> object:
    telegram_user = getattr(event, "from_user", None)
    if telegram_user is None:
        return await handler(event, data)  # db_user NOT SET!
    
    db: Database = data["db"]
    db_user = await ensure_user(db, telegram_user, self._owner_id)
    data["db_user"] = db_user
    return await handler(event, data)
```

**After:**
```python
async def __call__(self, handler, event: TelegramObject, data: dict) -> object:
    telegram_user = getattr(event, "from_user", None)
    
    if telegram_user is not None:
        db: Database = data["db"]
        db_user = await ensure_user(db, telegram_user, self._owner_id)
        data["db_user"] = db_user
    else:
        data["db_user"] = None  # ALWAYS SET
    
    return await handler(event, data)
```

### 2. **aiogram Deprecation Warning: DefaultBotProperties**

**Issue:** 
The bot was initialized using deprecated `parse_mode` parameter directly on the Bot class.

**Fix in `app/main.py`:**
- Changed from `Bot(token=config.bot_token, parse_mode=ParseMode.HTML)`
- To: `Bot(token=config.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))`
- Added import: `from aiogram.client.default import DefaultBotProperties`

### 3. **Handler Signature Updates**

All handler functions in `app/handlers/` now have:
- Optional `db_user` parameter with default value `None` (or appropriate default for other params)
- Null check at the start of handler to handle missing context gracefully

**Updated handlers:**
- `app/handlers/start.py`: `handle_start()`
- `app/handlers/user_menu.py`: All 9 handlers (info, contacts, music, sections, requests, etc.)
- `app/handlers/relay.py`: `handle_owner_replies()`
- `app/handlers/admin.py`: All 24 handlers (admin commands, callbacks, states)

**Pattern used:**
```python
async def handle_example(message: Message, db_user: dict | None = None, db=None) -> None:
    if db_user is None:
        return await message.answer("❌ Error: context not available.")
    # Continue with normal handler logic
```

## Updated Fix - Detailed Logging Added

After user reported that `/start` still returned "User context not available", we realized the issue might be:
- `ensure_user()` returning empty dict
- Database connection issue
- Data dict not being passed properly

**Added detailed logging to `app/middlewares/user.py`:**
- Logs when middleware is called with event type and from_user
- Logs if db is None (DbMiddleware failed to inject)
- Logs what `ensure_user()` returns
- Logs all errors with full tracebacks

**Check server logs with:**
```bash
tail -f logs/bot.log | grep -E "UserMiddleware|ensure_user|Error"
```

## Debug Steps

1. Redeploy with updated middleware
2. Send `/start` command
3. Check logs for:
   - `UserMiddleware called. from_user: ...` - should show user object
   - `ensure_user returned:` - should show user dict with 'id', 'role' keys
   - Any error messages with full traceback
4. If `ensure_user returned empty dict`, database insert/select is failing
5. If `db is None`, DbMiddleware is not being called correctly

## Files Modified (Updated)
- `app/main.py` - Bot initialization with DefaultBotProperties
- `app/middlewares/user.py` - Middleware fix with detailed logging
- `app/handlers/start.py` - Restored to require db_user (no defaults)
- `app/handlers/user_menu.py` - Restored to require db_user
- `app/handlers/relay.py` - Restored to require db_user
- `app/handlers/admin.py` - Restored to require db_user
