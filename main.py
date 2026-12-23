import os
from pathlib import Path
from typing import Optional
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from dotenv import load_dotenv
from telethon import TelegramClient
from telethon.errors import SessionPasswordNeededError

load_dotenv()
API_ID = os.getenv("TELEGRAM_API_ID", "").strip()
API_HASH = os.getenv("TELEGRAM_API_HASH", "").strip()
if not API_ID or not API_HASH:
    print("Увага: заповни TELEGRAM_API_ID та TELEGRAM_API_HASH у .env")
app = FastAPI(title="Traffic Finder — Telegram")
client = TelegramClient("traffic_finder_user", int(API_ID or 0), API_HASH or "missing")
phone_hash = None
phone_current = None

class PhoneIn(BaseModel):
    phone: str
class CodeIn(BaseModel):
    code: str
class PasswordIn(BaseModel):
    password: str
class PublishIn(BaseModel):
    chat_id: int
    message: str
    confirmation: str

@app.on_event("startup")
async def startup():
    if API_ID and API_HASH:
        await client.connect()

@app.on_event("shutdown")
async def shutdown():
    if client.is_connected():
        await client.disconnect()

@app.get("/", response_class=HTMLResponse)
async def home():
    return Path("templates/index.html").read_text(encoding="utf-8")

@app.get("/api/status")
async def status():
    return {"configured": bool(API_ID and API_HASH), "connected": client.is_connected(),
            "authorized": bool(client.is_connected() and await client.is_user_authorized())}

@app.post("/api/auth/send-code")
async def send_code(data: PhoneIn):
    global phone_hash, phone_current
    if not API_ID or not API_HASH:
        raise HTTPException(400, "Спочатку заповни API ID та API HASH у .env")
    if not client.is_connected():
        await client.connect()
    sent = await client.send_code_request(data.phone)
    phone_hash, phone_current = sent.phone_code_hash, data.phone
    return {"ok": True, "message": "Код запиту надіслано. Перевір Telegram або SMS."}

@app.post("/api/auth/sign-in")
async def sign_in(data: CodeIn):
    if not phone_hash or not phone_current:
        raise HTTPException(400, "Спочатку запроси код.")
    try:
        await client.sign_in(phone=phone_current, code=data.code, phone_code_hash=phone_hash)
        return {"ok": True, "authorized": True}
    except SessionPasswordNeededError:
        return {"ok": True, "password_required": True}

@app.post("/api/auth/password")
async def password(data: PasswordIn):
    try:
        await client.sign_in(password=data.password)
        return {"ok": True, "authorized": True}
    except Exception as e:
        raise HTTPException(400, str(e))

@app.get("/api/groups")
async def groups():
    if not await client.is_user_authorized():
        raise HTTPException(401, "Спочатку підключи Telegram.")
    result = []
    async for d in client.iter_dialogs():
        if d.is_group or d.is_channel:
            entity = d.entity
            result.append({"id": d.id, "title": d.name, "members": getattr(entity, "participants_count", None),
                           "is_group": bool(d.is_group)})
    return {"groups": result}

@app.post("/api/publish")
async def publish(data: PublishIn):
    if not await client.is_user_authorized():
        raise HTTPException(401, "Спочатку підключи Telegram.")
    if data.confirmation != "Я МАЮ ДОЗВІЛ":
        raise HTTPException(400, "Підтверди, що адміністратор дозволив цю публікацію.")
    if not data.message.strip():
        raise HTTPException(400, "Повідомлення порожнє.")
    # Одна явна публікація в одну групу за запитом користувача.
    # Немає масової розсилки, збору учасників або обходу обмежень Telegram.
    try:
        entity = await client.get_entity(data.chat_id)
        await client.send_message(entity, data.message)
        return {"ok": True, "message": "Повідомлення надіслано в обрану групу."}
    except Exception as e:
        raise HTTPException(400, f"Telegram не прийняв публікацію: {e}")
