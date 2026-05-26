# Debugging Guide - NoneType db_user Error

## What Was Fixed

### 1. **Enhanced Error Handling in `ensure_user()` (app/services/users.py)**
- Added try-except to catch database errors
- Returns empty dict `{}` instead of crashing
- Logs what's happening at each step: insert, update, select
- Logs any exceptions with full traceback

### 2. **Defensive Checks in Handlers (app/handlers/start.py)**
- Added check for `db_user is None` before accessing it
- Handler now catches exceptions and returns friendly error messages to user
- Logs any errors that occur during processing

### 3. **Improved Middleware Logging (app/middlewares/user.py)**
- Already logs db_user value after ensure_user
- Already logs exceptions with traceback

## How to Diagnose the Problem

### Step 1: Deploy Updated Code
```bash
cd /opt/niko-gate/Telegram-assistant
git pull
sudo systemctl restart niko-gate
```

### Step 2: Send /start Command
Send `/start` command to bot from your account.

### Step 3: Check Logs for Errors

**Look for ensure_user logs:**
```bash
sudo journalctl -u niko-gate -f | grep -E "ensure_user|Failed|Error"
```

**Read last 100 lines:**
```bash
sudo journalctl -u niko-gate -n 100 -o short-full
```

**Write logs to file for analysis:**
```bash
sudo journalctl -u niko-gate > /tmp/bot-logs.txt
cat /tmp/bot-logs.txt | grep -A 5 "ERROR"
```

## What to Look For in Logs

### Scenario 1: ensure_user succeeds
```
ensure_user result for [USER_ID]: {'id': [ID], 'role': 'guest', ...}
handle_start success
```
✅ Bot should work fine

### Scenario 2: ensure_user returns empty dict
```
ensure_user result for [USER_ID]: {}
ensure_user failed for user [USER_ID]: [ERROR MESSAGE]
```
❌ Indicates database error - see the error message

### Scenario 3: Specific Database Error
Look for one of these:
- `database is locked` - Database file is being accessed by multiple processes
- `no such table` - Schema not initialized
- `constraint failed` - Insert/update violating constraint
- `disk I/O error` - Permission issue on /data directory

## Common Issues & Solutions

### Issue: "database is locked"
**Cause:** Multiple bot instances or processes accessing database simultaneously
**Fix:** 
```bash
# Stop all bots
sudo systemctl stop niko-gate

# Check no other Python processes
ps aux | grep python

# Remove database if corrupted
sudo rm /opt/niko-gate/Telegram-assistant/data/bot.db

# Restart bot
sudo systemctl start niko-gate
```

### Issue: "no such table: users"
**Cause:** Database schema not initialized
**Fix:**
```bash
# Remove corrupted database
sudo rm /opt/niko-gate/Telegram-assistant/data/bot.db

# Restart bot to recreate schema
sudo systemctl restart niko-gate
```

### Issue: Permission denied on data directory
**Cause:** Wrong file ownership
**Fix:**
```bash
# Check ownership
ls -la /opt/niko-gate/Telegram-assistant/data/

# Fix if needed (assuming bot runs as root, adjust if different)
sudo chown -R root:root /opt/niko-gate/Telegram-assistant/data/
sudo chmod -R 755 /opt/niko-gate/Telegram-assistant/data/
```

## Next Steps

1. **Deploy and restart bot** with the fixes above
2. **Send /start command** and check logs for errors
3. **Share relevant log lines** (especially ensure_user errors) if issue persists
4. **Verify database permissions** if "database is locked" errors occur

## Fallback: Manual Database Check

```bash
# SSH into server
ssh root@VM-417186

# Navigate to bot directory
cd /opt/niko-gate/Telegram-assistant

# Check database exists
ls -lh data/bot.db

# Verify database integrity (if sqlite3 installed)
sqlite3 data/bot.db ".tables"
sqlite3 data/bot.db "SELECT COUNT(*) FROM users;"
```

If database file is missing or corrupted, delete it and restart bot to auto-create.
