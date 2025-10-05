# file: worldwatcher/check_access.py
"""
Quick access checker for WorldWatcher routes and main group.
- Loads .env, ROUTES_FILE or ROUTES_JSON
- Resolves @aliases / numeric ids
- Sends a temporary message to verify write access (then deletes it if possible)
Exit code: 0 if all OK, 1 if any destination fails.
"""
import os
import json
import asyncio
from typing import Any, Dict, List

from dotenv import load_dotenv
from telethon import TelegramClient
from telethon.errors import RPCError
from telethon.errors.rpcerrorlist import (
    ChatWriteForbiddenError,
    ChannelPrivateError,
    ChannelInvalidError,
    PeerIdInvalidError,
    UsernameInvalidError,
    UserNotParticipantError,
    UserBannedInChannelError,
)
from telethon.utils import get_peer_id

load_dotenv()

API_ID = int(os.getenv("API_ID", "0"))
API_HASH = os.getenv("API_HASH", "")
SESSION_NAME = os.getenv("SESSION_NAME", "ww_session")
FORWARD_TO = os.getenv("FORWARD_TO", "").strip()
ROUTES_FILE = os.getenv("ROUTES_FILE", "").strip()
ROUTES_JSON = os.getenv("ROUTES_JSON", "").strip()


def normalize_ref(ref: str) -> str:
    s = str(ref).strip()
    if s.startswith("https://t.me/c/") or s.startswith("t.me/c/"):
        num = s.split("/c/")[1].split("/")[0]
        return f"-100{num}"
    if s.startswith("@"):
        return s
    if s.lstrip("-").isdigit():
        if s.startswith("-") and not s.startswith("-100"):
            return "-100" + s[1:]
        return s
    return s


async def resolve_entity(client: TelegramClient, ref: str):
    ref = normalize_ref(ref)
    if ref.startswith("@") or ref.startswith("t.me/") or ref.startswith("https://t.me/"):
        return await client.get_entity(ref)
    # numeric resolution via dialogs cache
    try:
        peer_num = int(ref)
    except ValueError:
        raise ValueError(f"Referencia inválida: {ref}")
    s = str(peer_num)
    channel_id = int(s[4:]) if s.startswith("-100") else abs(peer_num)
    for d in await client.get_dialogs(limit=None):
        ent = d.entity
        if getattr(ent, "id", None) == channel_id:
            return ent
    raise ValueError(f"No se encontró el destino por ID: {ref}. Abre/júntate al chat para cachearlo o usa @alias.")


async def probe_send(client: TelegramClient, entity) -> tuple[bool, str]:
    try:
        m = await client.send_message(entity, "WW access check ✅ (se borrará)", silent=True)
        try:
            await m.delete()
        except Exception:
            pass
        return True, "OK"
    except ChatWriteForbiddenError:
        return False, "Sin permiso para escribir (solo lectura/canal). Haz admin o usa grupo."
    except (ChannelPrivateError, UserNotParticipantError):
        return False, "No eres miembro o chat privado. Únete con la misma cuenta."
    except (PeerIdInvalidError, ChannelInvalidError, UsernameInvalidError):
        return False, "Peer inválido: usa @alias público o abre el chat para cachear el ID."
    except UserBannedInChannelError:
        return False, "Esta cuenta está baneada en el destino."
    except RPCError as e:
        return False, f"RPCError: {e}"


def load_routes() -> List[Dict[str, Any]]:
    if ROUTES_JSON:
        try:
            return json.loads(ROUTES_JSON)
        except Exception as e:
            print(f"⚠️ ROUTES_JSON inválido: {e}")
    if ROUTES_FILE and os.path.exists(ROUTES_FILE):
        try:
            with open(ROUTES_FILE, "r", encoding="utf-8") as fh:
                return json.load(fh)
        except Exception as e:
            print(f"⚠️ No pude leer {ROUTES_FILE}: {e}")
    return []


async def main() -> int:
    if not API_ID or not API_HASH:
        print("❌ Faltan API_ID/API_HASH en .env")
        return 1

    client = TelegramClient(os.path.join("sessions", SESSION_NAME), API_ID, API_HASH)
    await client.start()

    failures = 0

    # Check main destination
    try:
        dest = await resolve_entity(client, FORWARD_TO)
        ok, msg = await probe_send(client, dest)
        print(f"🎯 MAIN {getattr(dest,'title',None) or getattr(dest,'username',None) or get_peer_id(dest)} → {msg}")
        if not ok:
            failures += 1
    except Exception as e:
        print(f"❌ MAIN {FORWARD_TO} → {e}")
        failures += 1

    # Check routes
    routes = load_routes()
    for r in routes:
        name = r.get("name", "(sin nombre)")
        to = r.get("to", "")
        if not to:
            print(f"⚠️ Ruta {name} sin 'to'; saltando")
            continue
        try:
            ent = await resolve_entity(client, to)
            ok, msg = await probe_send(client, ent)
            label = getattr(ent, 'title', None) or getattr(ent, 'username', None) or get_peer_id(ent)
            print(f"➡️ {name} → {label} → {msg}")
            if not ok:
                failures += 1
        except Exception as e:
            print(f"❌ {name} → {to} → {e}")
            failures += 1

    await client.disconnect()

    if failures:
        print(f"\n❌ {failures} destino(s) con problemas. Corrige y vuelve a correr.")
        return 1
    print("\n✅ Todo listo: la cuenta puede escribir en MAIN y todas las rutas.")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
