"""
WorldWatcher - MVP (copia de seguridad)
Escucha grupos/canales de Telegram donde esté tu cuenta y reenvía mensajes
íntegros (texto + media) que cumplan reglas simples a un chat destino.

Reglas actuales:
- KEYWORDS_ANY: OR (si alguna aparece, pasa).
- KEYWORDS_NOT: NOT (si alguna aparece, se descarta).
- MIN_LEN: largo mínimo del texto/caption.

Evita loops (no escucha el destino). Si el forward nativo está bloqueado,
descarga la media y la re-sube con la misma caption.

Requisitos:
    pip install -r requirements.txt
"""

import os
import re
import asyncio
from dotenv import load_dotenv
from telethon import TelegramClient, events
from telethon.errors import ForwardForbiddenError
from telethon.tl.types import MessageMediaWebPage

# 1) Cargar variables del archivo .env
load_dotenv()

API_ID = int(os.getenv("API_ID", "0"))
API_HASH = os.getenv("API_HASH", "")
SESSION_NAME = os.getenv("SESSION_NAME", "ww_session")
FORWARD_TO = os.getenv("FORWARD_TO")
SOURCE_ALLOWLIST = [s.strip() for s in os.getenv("SOURCE_ALLOWLIST", "").split(",") if s.strip()]

KW_ANY = [k.strip() for k in os.getenv("KEYWORDS_ANY", "").split(",") if k.strip()]
KW_NOT = [k.strip() for k in os.getenv("KEYWORDS_NOT", "").split(",") if k.strip()]
MIN_LEN = int(os.getenv("MIN_LEN", "0"))

# Compilar expresiones regulares para las reglas
def _compile_rx(words):
    if not words:
        return None
    parts = [re.escape(w).replace(r"\ ", r"\s+") for w in words]
    return re.compile("|".join(parts), re.IGNORECASE)

RX_ANY = _compile_rx(KW_ANY)
RX_NOT = _compile_rx(KW_NOT)

def clean_text(t: str) -> str:
    """Quita caracteres invisibles y espacios dobles."""
    if not t:
        return ""
    t = re.sub(r"\u200B", "", t)
    t = re.sub(r"\s{2,}", " ", t)
    return t.strip()

def matches_rules(text: str) -> bool:
    """Verifica si el texto cumple las reglas básicas."""
    text = clean_text(text)
    if len(text) < MIN_LEN:
        return False
    if RX_NOT and RX_NOT.search(text):
        return False
    if RX_ANY and not RX_ANY.search(text):
        return False
    return True

async def forward_full(dest_entity, msg):
    """
    Forward nativo; si está bloqueado, descarga y re-sube media con caption.
    Si no hay media, envía solo texto.
    """
    try:
        await msg.forward_to(dest_entity)
        return
    except ForwardForbiddenError:
        caption = clean_text(msg.message or "")
        if msg.media and not isinstance(msg.media, MessageMediaWebPage):
            data = await msg.download_media(bytes)
            if data:
                await msg.client.send_file(dest_entity, data, caption=caption or "")
                return
        if caption:
            await msg.client.send_message(dest_entity, caption)

async def main():
    if not API_ID or not API_HASH or not FORWARD_TO:
        raise SystemExit("Faltan API_ID, API_HASH o FORWARD_TO en .env")

    os.makedirs("sessions", exist_ok=True)
    session_path = os.path.join("sessions", SESSION_NAME)

    client = TelegramClient(session_path, API_ID, API_HASH)
    await client.start()

    dest = await client.get_entity(FORWARD_TO)
    dest_id = dest.id
    print(f"✓ WorldWatcher escuchando. Reenviando a: {getattr(dest, 'title', None) or getattr(dest, 'username', None) or dest_id}")

    @client.on(events.NewMessage)
    async def handler(ev):
        if not (ev.is_group or ev.is_channel):
            return
        if ev.chat_id == dest_id:
            return

        chat = await ev.get_chat()
        source_name = getattr(chat, "title", None) or getattr(chat, "username", None) or str(chat.id)

        if SOURCE_ALLOWLIST and source_name not in SOURCE_ALLOWLIST:
            return

        text = clean_text(ev.message.message or ev.message.raw_text or "")
        if not matches_rules(text):
            return

        await forward_full(dest, ev.message)

    print("Escuchando… (Ctrl+C para salir)")
    await client.run_until_disconnected()

if __name__ == "__main__":
    asyncio.run(main())
