import asyncio
import os
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from telethon import TelegramClient
from telethon.errors import (
    FloodWaitError,
    PhoneCodeExpiredError,
    PhoneCodeInvalidError,
    PhoneNumberInvalidError,
    SessionPasswordNeededError,
    PasswordHashInvalidError,
)

load_dotenv()
BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"
SESSION_NAME = os.getenv("SESSION_NAME", "data/tg_stats")
SESSION_PATH = BASE_DIR / SESSION_NAME
SESSION_PATH.parent.mkdir(parents=True, exist_ok=True)

api_id_raw = os.getenv("TG_API_ID", "").strip()
api_hash = os.getenv("TG_API_HASH", "").strip()
client = None
pending_phone = None
pending_code_hash = None
client_lock = asyncio.Lock()

app = FastAPI(title="TG Stats", docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


class PhoneInput(BaseModel):
    phone: str


class CodeInput(BaseModel):
    code: str


class PasswordInput(BaseModel):
    password: str


def get_client():
    global client
    if not api_id_raw or not api_hash:
        raise HTTPException(503, "Add TG_API_ID and TG_API_HASH to your .env file, then restart the app.")
    try:
        api_id = int(api_id_raw)
    except ValueError:
        raise HTTPException(503, "TG_API_ID must be a number.")
    if client is None:
        client = TelegramClient(str(SESSION_PATH), api_id, api_hash)
    return client


async def connected_client():
    current = get_client()
    if not current.is_connected():
        await current.connect()
    return current


@app.get("/")
async def home():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/status")
async def status():
    if not api_id_raw or not api_hash:
        return {"configured": False, "authorized": False}
    try:
        current = await connected_client()
        authorized = await current.is_user_authorized()
        if not authorized:
            return {"configured": True, "authorized": False}
        me = await current.get_me()
        return {
            "configured": True,
            "authorized": True,
            "user": {
                "name": " ".join(x for x in [me.first_name, me.last_name] if x) or "Telegram user",
                "username": me.username,
                "phone": me.phone,
                "premium": bool(getattr(me, "premium", False)),
            },
        }
    except Exception:
        return {"configured": True, "authorized": False}


@app.post("/api/auth/send-code")
async def send_code(payload: PhoneInput):
    global pending_phone, pending_code_hash
    phone = payload.phone.strip()
    if not phone or len(phone) > 32:
        raise HTTPException(400, "Enter a valid phone number with country code.")
    async with client_lock:
        current = await connected_client()
        try:
            sent = await current.send_code_request(phone)
        except PhoneNumberInvalidError:
            raise HTTPException(400, "Telegram rejected this phone number.")
        except FloodWaitError as exc:
            raise HTTPException(429, f"Telegram asked to wait {exc.seconds} seconds before trying again.")
        pending_phone = phone
        pending_code_hash = sent.phone_code_hash
    return {"ok": True, "message": "Login code requested. Check your Telegram app or SMS."}


@app.post("/api/auth/verify")
async def verify_code(payload: CodeInput):
    global pending_phone, pending_code_hash
    if not pending_phone or not pending_code_hash:
        raise HTTPException(400, "Request a login code first.")
    async with client_lock:
        current = await connected_client()
        try:
            await current.sign_in(phone=pending_phone, code=payload.code.strip(), phone_code_hash=pending_code_hash)
            pending_phone = None
            pending_code_hash = None
            return {"ok": True, "authorized": True}
        except SessionPasswordNeededError:
            return {"ok": True, "password_required": True}
        except (PhoneCodeInvalidError, PhoneCodeExpiredError):
            raise HTTPException(400, "The login code is invalid or expired.")
        except FloodWaitError as exc:
            raise HTTPException(429, f"Telegram asked to wait {exc.seconds} seconds.")


@app.post("/api/auth/password")
async def verify_password(payload: PasswordInput):
    async with client_lock:
        current = await connected_client()
        try:
            await current.sign_in(password=payload.password)
            return {"ok": True, "authorized": True}
        except PasswordHashInvalidError:
            raise HTTPException(400, "Incorrect 2-step verification password.")
        except FloodWaitError as exc:
            raise HTTPException(429, f"Telegram asked to wait {exc.seconds} seconds.")


@app.post("/api/logout")
async def logout():
    global pending_phone, pending_code_hash
    async with client_lock:
        if client and client.is_connected():
            await client.log_out()
        pending_phone = None
        pending_code_hash = None
    return {"ok": True}


@app.get("/api/stats")
async def stats(days: int = 30):
    if days not in (7, 30, 90):
        raise HTTPException(400, "Supported periods: 7, 30, or 90 days.")
    current = await connected_client()
    if not await current.is_user_authorized():
        raise HTTPException(401, "Connect your Telegram account first.")

    now = datetime.now(timezone.utc)
    start = now - timedelta(days=days)
    daily = Counter()
    chat_totals = []
    total_messages = 0
    total_incoming = 0
    total_outgoing = 0
    dialogs = await current.get_dialogs(limit=50)

    for dialog in dialogs:
        entity = dialog.entity
        title = dialog.name or "Unknown chat"
        count = 0
        incoming = 0
        outgoing = 0
        try:
            # Scan recent messages and stop once history crosses the selected period.
            async for message in current.iter_messages(entity, limit=750):
                if not message.date:
                    continue
                message_date = message.date.replace(tzinfo=timezone.utc) if message.date.tzinfo is None else message.date.astimezone(timezone.utc)
                if message_date < start:
                    break
                count += 1
                daily[message_date.date().isoformat()] += 1
                if message.out:
                    outgoing += 1
                else:
                    incoming += 1
        except Exception:
            continue
        if count:
            chat_totals.append({
                "title": title[:80],
                "count": count,
                "kind": "channel" if getattr(entity, "broadcast", False) else ("group" if getattr(entity, "megagroup", False) or getattr(entity, "participants_count", None) else "private"),
            })
        total_messages += count
        total_incoming += incoming
        total_outgoing += outgoing

    chart = []
    for offset in range(days - 1, -1, -1):
        date_key = (now - timedelta(days=offset)).date().isoformat()
        chart.append({"date": date_key, "count": daily.get(date_key, 0)})

    chat_totals.sort(key=lambda item: item["count"], reverse=True)
    me = await current.get_me()
    return {
        "period_days": days,
        "generated_at": now.isoformat(),
        "profile": {
            "name": " ".join(x for x in [me.first_name, me.last_name] if x) or "Telegram user",
            "username": me.username,
            "phone": me.phone,
            "premium": bool(getattr(me, "premium", False)),
        },
        "summary": {
            "messages": total_messages,
            "incoming": total_incoming,
            "outgoing": total_outgoing,
            "chats_scanned": len(dialogs),
            "active_chats": len(chat_totals),
        },
        "activity": chart,
        "top_chats": chat_totals[:10],
    }
