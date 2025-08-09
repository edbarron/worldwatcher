"""
WorldWatcher

Requisitos:
  pip install telethon>=1.40.0 python-dotenv>=1.0.1
  Configura .env (API_ID, API_HASH, FORWARD_TO, CANALES, KEYWORDS, etc.)
  
"""

import os
import re
import asyncio
from dotenv import load_dotenv
from telethon import TelegramClient, events
from telethon.errors.rpcerrorlist import ChatForwardsRestrictedError
from telethon.errors import RPCError
from telethon.tl.types import MessageMediaWebPage

# --------------------------
# Cargar configuración (.env)
# --------------------------
load_dotenv()

API_ID = int(os.getenv("API_ID", "0"))
API_HASH = os.getenv("API_HASH", "")
SESSION_NAME = os.getenv("SESSION_NAME", "ww_session")
FORWARD_TO = os.getenv("FORWARD_TO", "").strip()  # @alias o ID numérico
SOURCE_ALLOWLIST = [s.strip() for s in os.getenv("SOURCE_ALLOWLIST", "").split(",") if s.strip()]

KW_ANY = [k.strip() for k in os.getenv("KEYWORDS_ANY", "").split(",") if k.strip()]
KW_NOT = [k.strip() for k in os.getenv("KEYWORDS_NOT", "").split(",") if k.strip()]
MIN_LEN = int(os.getenv("MIN_LEN", "0"))

# --------------------------
# Reglas (regex)
# --------------------------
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
    """MIN_LEN + NOT + ANY."""
    text = clean_text(text)
    if len(text) < MIN_LEN:
        return False
    if RX_NOT and RX_NOT.search(text):
        return False
    if RX_ANY and not RX_ANY.search(text):
        return False
    return True

# --------------------------
# Forward íntegro con fallback
# --------------------------
async def forward_full(dest_entity, msg):
    """
    1) Forward nativo (preserva media/caption).
    2) Si el canal restringe forwards -> fallback (re-subir media con caption).
    3) Para otros RPCError, intenta fallback igualmente.
    """
    try:
        await msg.forward_to(dest_entity)
        return
    except ChatForwardsRestrictedError:
        # Canal restringe forwards: caer a fallback
        pass
    except RPCError as e:
        # Otros permisos/errores. Intentamos fallback también.
        print("RPCError al forwardear; usando fallback:", e)

    # Fallback: re-subir media o enviar solo texto
    caption = clean_text(msg.message or "")
    if msg.media and not isinstance(msg.media, MessageMediaWebPage):
        data = await msg.download_media(bytes)  # descarga a memoria
        if data:
            await msg.client.send_file(dest_entity, data, caption=caption or "")
            return
    if caption:
        await msg.client.send_message(dest_entity, caption)

# --------------------------
# Main
# --------------------------
async def main():
    if not API_ID or not API_HASH or not FORWARD_TO:
        raise SystemExit("Faltan API_ID, API_HASH o FORWARD_TO en .env")

    # Guardar sesión en carpeta separada
    os.makedirs("sessions", exist_ok=True)
    session_path = os.path.join("sessions", SESSION_NAME)

    client = TelegramClient(session_path, API_ID, API_HASH)
    await client.start()

    # Resolver destino: @alias o ID numérico
    dest_ref = FORWARD_TO
    if dest_ref.startswith("@"):
        ref = dest_ref  # username público
    else:
        # Si es numérico, castear a int
        try:
            ref = int(dest_ref)
        except ValueError:
            ref = dest_ref  # último intento por si viene como string/link

    dest = await client.get_entity(ref)
    dest_id = dest.id
    print("✓ WorldWatcher escuchando.")
    print("  Reenviando a ->", getattr(dest, "title", None) or getattr(dest, "username", None) or dest_id, f"(ID: {dest_id})")

    @client.on(events.NewMessage)
    async def handler(ev):
        try:
            # Solo grupos/canales; evita loop (no procesar el destino)
            if not (ev.is_group or ev.is_channel):
                return
            if ev.chat_id == dest_id:
                return

            chat = await ev.get_chat()
            source_name = getattr(chat, "title", None) or getattr(chat, "username", None) or str(chat.id)

            # Allowlist (por título o username)
            if SOURCE_ALLOWLIST:
                # Comparación flexible (case-insensitive)
                src_lower = {source_name.lower()}
                if getattr(chat, "username", None):
                    src_lower.add(chat.username.lower())
                allow_lower = {s.lower() for s in SOURCE_ALLOWLIST}
                if not (src_lower & allow_lower):
                    return

            # Texto/caption a evaluar
            text = clean_text(ev.message.message or ev.message.raw_text or "")
            if not matches_rules(text):
                return

            # Reenviar íntegro con fallback
            await forward_full(dest, ev.message)

        except Exception as e:
            print("Error en handler:", e)

    print("Escuchando… (Ctrl+C para salir)")
    await client.run_until_disconnected()

if __name__ == "__main__":
    asyncio.run(main())