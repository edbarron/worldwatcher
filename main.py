# file: worldwatcher/main.py
import os
import re
import json
import signal
import asyncio
from datetime import datetime
from zoneinfo import ZoneInfo
from typing import List, Dict, Any
from pathlib import Path

from dotenv import load_dotenv
from telethon import TelegramClient, events
from telethon.errors.rpcerrorlist import ChatForwardsRestrictedError
from telethon.errors import RPCError
from telethon.tl.types import MessageMediaWebPage
from telethon.utils import get_peer_id

# ---------- Emojis ----------
EMO = {
    "start": "✅", "stop": "🛑", "radar": "🛰️", "dest": "🎯",
    "listen": "📡", "fwd": "➡️", "resub": "♻️", "warn": "⚠️",
    "cal": "🗓️", "beat": "💓", "bell": "🔔", "globe": "🌐", "news": "📰"
}

# ---------- Paths base (siempre relativos al repo) ----------
BASE_DIR = Path(__file__).resolve().parent          # /worldwatcher
ROOT_DIR = BASE_DIR.parent                           # raíz del proyecto

# ---------- Util terminal ----------
def clear_screen() -> None:
    try:
        print("\033[2J\033[H", end="")
    except Exception:
        os.system("cls" if os.name == "nt" else "clear")

# ---------- Cargar .env (desde la raíz del proyecto) ----------
load_dotenv(dotenv_path=BASE_DIR / ".env")

API_ID = int(os.getenv("API_ID", "0"))
API_HASH = os.getenv("API_HASH", "")
SESSION_NAME = os.getenv("SESSION_NAME", "ww_session")
FORWARD_TO = os.getenv("FORWARD_TO", "").strip()
SOURCE_ALLOWLIST = [s.strip() for s in os.getenv("SOURCE_ALLOWLIST", "").split(",") if s.strip()]

KW_ANY = [k.strip() for k in os.getenv("KEYWORDS_ANY", "").split(",") if k.strip()]
KW_NOT = [k.strip() for k in os.getenv("KEYWORDS_NOT", "").split(",") if k.strip()]
MIN_LEN = int(os.getenv("MIN_LEN", "0"))

TZ_NAME = os.getenv("TZ", "UTC")
SESSION_ALERTS = os.getenv("SESSION_ALERTS", "true").lower() == "true"
DAILY_MARKERS = os.getenv("DAILY_MARKERS", "true").lower() == "true"
HEARTBEAT_HOURS = int(os.getenv("HEARTBEAT_HOURS", "0"))
ALERT_PING_USERNAME = os.getenv("ALERT_PING_USERNAME", "").strip()

# --- Routing config ---
ROUTES_FILE = os.getenv("ROUTES_FILE", "").strip()
ROUTES_JSON = os.getenv("ROUTES_JSON", "").strip()
ROUTE_FIRST_ONLY = os.getenv("ROUTE_FIRST_ONLY", "false").lower() == "true"
ROUTE_LOG_MATCHES = os.getenv("ROUTE_LOG_MATCHES", "true").lower() == "true"
DEBUG_FILTERS = os.getenv("DEBUG_FILTERS", "true").lower() == "true"

# ---------- NORMALIZADOR DE DESTINO ----------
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

# ---------- Reglas (regex robusto: palabra completa + emojis) ----------
def _compile_rx(words):
    """
    Compila una lista de términos a un regex:
    - Case-insensitive.
    - Para tokens alfanuméricos (incluye acentos): exige límites de palabra -> evita ETH en 'lethal'.
    - Para emojis/flags/símbolos: no limita por palabra (se matchean tal cual).
    - Soporta espacios en términos (se vuelven \s+).
    """
    if not words:
        return None
    parts = []
    for w in words:
        w = w.strip()
        if not w:
            continue
        esc = re.escape(w).replace(r"\ ", r"\s+")
        if re.search(r"[0-9A-Za-zÁ-ÖØ-öø-ÿ_]", w):
            parts.append(rf"(?<!\w){esc}(?!\w)")
        else:
            parts.append(esc)
    if not parts:
        return None
    return re.compile("|".join(parts), re.IGNORECASE | re.UNICODE)

RX_ANY = _compile_rx(KW_ANY)
RX_NOT = _compile_rx(KW_NOT)

def clean_text(t: str) -> str:
    if not t:
        return ""
    t = re.sub(r"\u200B", "", t)
    t = re.sub(r"\s{2,}", " ", t)
    return t.strip()

def matches_rules(text: str) -> bool:
    text = clean_text(text)
    if len(text) < MIN_LEN:
        return False
    if RX_NOT and RX_NOT.search(text):
        return False
    if RX_ANY and not RX_ANY.search(text):
        return False
    return True

# ---------- Estado persistente (en la raíz) ----------
STATE_PATH = ROOT_DIR / "ww_state.json"

def load_state() -> dict:
    if STATE_PATH.exists():
        try:
            return json.loads(STATE_PATH.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}

def save_state(state: dict) -> None:
    try:
        STATE_PATH.write_text(json.dumps(state), encoding="utf-8")
    except Exception:
        pass

state = load_state()
daily_counts = {"messages": 0}
shutdown_event = asyncio.Event()

# ---------- Routing ----------
class Route:
    def __init__(self, name: str, to: str, any_words: List[str] | None = None, not_words: List[str] | None = None, min_len: int = 0):
        self.name = name
        self.to = to.strip()
        self.any_words = [w.strip() for w in (any_words or []) if w.strip()]
        self.not_words = [w.strip() for w in (not_words or []) if w.strip()]
        self.min_len = int(min_len or 0)
        self.rx_any = _compile_rx(self.any_words)
        self.rx_not = _compile_rx(self.not_words)
        self.entity = None
        self.peer_id = None

    def matches(self, text: str) -> bool:
        text = clean_text(text)
        if len(text) < self.min_len:
            return False
        if self.rx_not and self.rx_not.search(text):
            return False
        if self.rx_any and not self.rx_any.search(text):
            return False
        return True if self.rx_any else False

def load_routes() -> List[Route]:
    cfg: List[Dict[str, Any]] = []
    if ROUTES_JSON:
        try:
            cfg = json.loads(ROUTES_JSON)
        except Exception as e:
            print(f"{EMO['warn']} ROUTES_JSON inválido: {e}")
    elif ROUTES_FILE:
        rf = Path(ROUTES_FILE)
        if not rf.is_absolute():
            rf = ROOT_DIR / rf
        if rf.exists():
            try:
                with open(rf, "r", encoding="utf-8") as fh:
                    cfg = json.load(fh)
            except Exception as e:
                print(f"{EMO['warn']} No pude leer {rf}: {e}")
        else:
            print(f"{EMO['warn']} No encuentro rutas en {rf}")
    routes: List[Route] = []
    for i, r in enumerate(cfg or []):
        name = str(r.get("name", f"route_{i}")).strip()
        to = str(r.get("to", "")).strip()
        if not to:
            print(f"{EMO['warn']} Ruta {name} sin 'to'; ignorando")
            continue
        any_words = r.get("any") or []
        not_words = r.get("not") or []
        min_len = int(r.get("min_len", 0) or 0)
        routes.append(Route(name=name, to=to, any_words=any_words, not_words=not_words, min_len=min_len))
    if routes:
        print(f"{EMO['news']} Secciones: {', '.join([r.name for r in routes])}")
    return routes

# ---------- Resolución de destino ----------
async def resolve_destination(client: TelegramClient, forward_to: str):
    dest_ref = normalize_ref(forward_to)
    if dest_ref.startswith("@") or dest_ref.startswith("https://t.me/") or dest_ref.startswith("t.me/"):
        return await client.get_entity(dest_ref)
    try:
        peer_num = int(dest_ref)
    except ValueError:
        raise SystemExit("FORWARD_TO inválido: usa @alias, link t.me/c/... o id numérico válido")
    s = str(peer_num)
    channel_id = int(s[4:]) if s.startswith("-100") else abs(peer_num)
    dialogs = await client.get_dialogs(limit=None)
    for d in dialogs:
        ent = d.entity
        if getattr(ent, "id", None) == channel_id:
            return ent
    raise SystemExit((f"No encuentro el destino por ID ({dest_ref}).\n"
                      "Soluciones: 1) usa @alias, 2) abre/júntate al chat para cachear, 3) usa t.me/c/<id>/<post>"))

# ---------- Forward con fallback + ping ----------
async def forward_full(client: TelegramClient, dest_entity, msg) -> None:
    try:
        await msg.forward_to(dest_entity)
        if ROUTE_LOG_MATCHES:
            print(f"{EMO['fwd']} → {getattr(dest_entity,'title',None) or getattr(dest_entity,'username',None) or get_peer_id(dest_entity)}")
    except ChatForwardsRestrictedError:
        print(f"{EMO['warn']} Forwards restringidos: re-subiendo…")
        await _reupload(client, dest_entity, msg)
    except RPCError as e:
        print(f"{EMO['warn']} RPCError al forwardear ({e}); re-subiendo…")
        await _reupload(client, dest_entity, msg)

    if ALERT_PING_USERNAME:
        try:
            await client.send_message(dest_entity, f"{ALERT_PING_USERNAME} {EMO['bell']} alerta nueva", silent=False)
        except Exception as e:
            print(f"{EMO['warn']} No pude pingear: {e}")

async def _reupload(client: TelegramClient, dest_entity, msg) -> None:
    caption = clean_text(msg.message or "")
    if msg.media and not isinstance(msg.media, MessageMediaWebPage):
        data = await msg.download_media(bytes)
        if data:
            await client.send_file(dest_entity, data, caption=caption or "")
            print(f"{EMO['resub']} Re-subida con caption")
            return
    if caption:
        await client.send_message(dest_entity, caption)
        print(f"{EMO['resub']} Re-subida solo texto")

# ---------- Tareas background ----------
def now_local(tz: ZoneInfo) -> datetime:
    return datetime.now(tz)

async def daily_marker_task(client: TelegramClient, dest, tz: ZoneInfo) -> None:
    if not DAILY_MARKERS:
        return
    while not shutdown_event.is_set():
        dt = now_local(tz)
        today = dt.strftime("%Y-%m-%d")
        if state.get("current_date") != today:
            prev = state.get("current_date")
            if prev:
                try:
                    await client.send_message(dest, f"{EMO['cal']} Worldwatcher : Fin del día {prev} | Total: {daily_counts['messages']} mensajes")
                except Exception as e:
                    print(f"{EMO['warn']} Worldwatcher : No pude enviar Fin del día: {e}")
            daily_counts["messages"] = 0
            state["current_date"] = today
            save_state(state)
            try:
                await client.send_message(dest, f"{EMO['cal']} Worldwatcher : Inicio del día {today}")
            except Exception as e:
                print(f"{EMO['warn']} Worldwatcher: No pude enviar Inicio del día: {e}")
        await asyncio.sleep(60)

async def heartbeat_task(client: TelegramClient, dest, tz: ZoneInfo) -> None:
    if HEARTBEAT_HOURS <= 0:
        return
    period = HEARTBEAT_HOURS * 3600
    while not shutdown_event.is_set():
        try:
            dt = now_local(tz).strftime("%Y-%m-%d %H:%M:%S")
            await client.send_message(dest, f"{EMO['beat']} Heartbeat {dt} | hoy: {daily_counts['messages']} mensajes")
        except Exception as e:
            print(f"{EMO['warn']} Heartbeat falló: {e}")
        await asyncio.sleep(period)

# ---------- Main ----------
async def main() -> None:
    clear_screen()

    if not API_ID or not API_HASH or not FORWARD_TO:
        raise SystemExit("Faltan API_ID, API_HASH o FORWARD_TO en .env")

    tz = ZoneInfo(TZ_NAME)

    # Sesiones en la raíz del proyecto
    sessions_dir = ROOT_DIR / "sessions"
    sessions_dir.mkdir(exist_ok=True)
    session_path = sessions_dir / SESSION_NAME

    client = TelegramClient(str(session_path), API_ID, API_HASH)
    await client.start()

    # Pre-cache dialogs
    await client.get_dialogs(limit=None)

    # Main destination
    dest_main = await resolve_destination(client, FORWARD_TO)
    main_title = getattr(dest_main, "title", None) or getattr(dest_main, "username", None) or str(dest_main.id)
    main_peer_id = get_peer_id(dest_main)

    # Routes
    routes = load_routes()
    route_peer_ids = set()
    for r in routes:
        try:
            r.entity = await resolve_destination(client, r.to)
            r.peer_id = get_peer_id(r.entity)
            route_peer_ids.add(r.peer_id)
            if ROUTE_LOG_MATCHES:
                print(f"{EMO['dest']} Ruta '{r.name}' -> {getattr(r.entity,'title',None) or getattr(r.entity,'username',None) or r.peer_id}")
        except Exception as e:
            print(f"{EMO['warn']} No pude resolver ruta '{r.name}' ({r.to}): {e}")

    print(f"{EMO['globe']} Bienvenido a World Watcher")
    print(f"{EMO['start']} Sesión iniciada.")
    print(f"{EMO['dest']} Reenviando a -> {main_title} (peer: {main_peer_id})")
    if routes and any(r.entity for r in routes):
        print(f"{EMO['news']} Secciones: {', '.join([r.name for r in routes if r.entity])}")
    print(f"{EMO['listen']} Escuchando… Ctrl+C para salir\n")

    if SESSION_ALERTS:
        try:
            await client.send_message(dest_main, f"{EMO['start']} WorldWatcher iniciado · TZ={TZ_NAME}")
        except Exception as e:
            print(f"{EMO['warn']} No pude enviar aviso de inicio: {e}")

    asyncio.create_task(daily_marker_task(client, dest_main, tz))
    asyncio.create_task(heartbeat_task(client, dest_main, tz))

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, shutdown_event.set)
        except NotImplementedError:
            pass

    ECHO_GUARD = {main_peer_id} | route_peer_ids

    @client.on(events.NewMessage)
    async def handler(ev):
        try:
            if not (ev.is_group or ev.is_channel):
                return

            from_main = ev.chat_id == main_peer_id

            # Evita loops desde destinos
            if not from_main and ev.chat_id in ECHO_GUARD:
                return

            # Permite self-source SOLO si es canal en allowlist (Solución 2)
            if ev.out and not from_main:
                try:
                    chat = await ev.get_chat()
                    src_names = {(getattr(chat, "title", "") or "").lower()}
                    if getattr(chat, "username", None):
                        src_names.add(chat.username.lower())
                    allow = {s.lower() for s in SOURCE_ALLOWLIST}
                    is_broadcast = bool(getattr(chat, "broadcast", False))
                    if not (is_broadcast and (src_names & allow)):
                        return
                except Exception:
                    return

            chat = await ev.get_chat()
            source_name = getattr(chat, "title", None) or getattr(chat, "username", None) or str(chat.id)

            # Allowlist solo para fuentes externas
            if SOURCE_ALLOWLIST and not from_main:
                src_set = {source_name.lower()}
                if getattr(chat, "username", None):
                    src_set.add(chat.username.lower())
                allow = {s.lower() for s in SOURCE_ALLOWLIST}
                if not (src_set & allow):
                    if DEBUG_FILTERS:
                        print(f"{EMO['warn']} descartado (no en allowlist): {source_name}")
                    return

            text = clean_text(ev.message.message or ev.message.raw_text or "")
            if not text:
                if DEBUG_FILTERS:
                    print(f"{EMO['warn']} descartado (sin texto visible)")
                return

            # Hub: pruebas rápidas desde MAIN
            if from_main and text.lower().startswith("!route "):
                parts = text.split(" ", 2)
                sub = parts[1].lower() if len(parts) > 1 else ""
                payload = parts[2] if len(parts) > 2 else ""
                matches = [r.name for r in routes if r.entity and r.matches(payload)]
                await client.send_message(dest_main, f"🔎 {sub}: {matches or 'none'}")
                if sub == "send" and payload:
                    for r in routes:
                        if r.entity and r.matches(payload):
                            await client.send_message(r.entity, payload)
                return

            sent_to = set()

            # 1) Al MAIN solo si viene de FUENTES y pasa reglas globales
            if not from_main:
                if matches_rules(text):
                    await forward_full(client, dest_main, ev.message)
                    sent_to.add(main_peer_id)
                    daily_counts["messages"] += 1
                elif DEBUG_FILTERS:
                    print(f"{EMO['warn']} descartado (no match reglas globales)")

            # 2) Rutas: desde MAIN (hub) o desde fuentes
            routed = False
            for r in routes:
                if not r.entity:
                    continue
                if r.peer_id in sent_to:
                    continue
                if r.matches(text):
                    if ROUTE_LOG_MATCHES:
                        print(f"{EMO['fwd']} Ruta '{r.name}' disparada")
                    await forward_full(client, r.entity, ev.message)
                    sent_to.add(r.peer_id)
                    daily_counts["messages"] += 1
                    routed = True
                    if ROUTE_FIRST_ONLY:
                        break
            if from_main and not routed and DEBUG_FILTERS:
                print(f"{EMO['warn']} desde MAIN no disparó ninguna ruta")

        except Exception as e:
            print(f"{EMO['warn']} Error en handler: {e}")

    await shutdown_event.wait()

    if SESSION_ALERTS:
        try:
            dt = datetime.now(tz).strftime("%Y-%m-%d %H:%M:%S")
            await client.send_message(dest_main, f"{EMO['stop']} WorldWatcher detenido {dt}")
        except Exception as e:
            print(f"{EMO['warn']} No pude enviar aviso de cierre: {e}")

    await client.disconnect()

if __name__ == "__main__":
    asyncio.run(main())