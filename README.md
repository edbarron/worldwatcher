# 🌐 WorldWatcher – Telegram Forwarding Bot

A Telegram bot that listens to groups/channels where your account is a member, and **forwards full messages (text + media)** to one or more destination chats based on simple rules: keywords, exclusions, minimum length, and routing logic.

---

## 📡 How to Use It?

There are **two ways**:

### Option 1 (recommended for end users)
**Follow the public Telegram channels:**  
👉 [@Worldwatcher](https://t.me/Worldwatcher) – Main feed, the hottest news around the world. Inmediate. 24/7  
👉 [@Worldwatcher_Finz](https://t.me/Worldwatcher_Finz) – Finance & Markets  
👉 [@Worldwatcher_Pol](https://t.me/Worldwatcher_Pol) – Politics  
👉 [@Worldwatcher_Sci](https://t.me/Worldwatcher_Sci) – Science & Tech  
👉 [@Worldwatcher_Nat](https://t.me/Worldwatcher_Nat) – Natural Disasters  

You'll automatically receive filtered messages from various sources without installing anything. **It's free and requires no configuration.**

### Option 2 (for developers)
Clone this repository if you want to:
- Customise the sources (which channels/groups to listen to).
- Modify the routing rules (keywords, destinations, exclusions).
- Host your own instance of the bot.

Follow the installation instructions below.

---

## ✨ Features

- **Full message forwarding** – preserves text, photos, videos, documents, etc.
- **Keyword filtering** – `any` (must match at least one) and `not` (must not match any).
- **Minimum length** – ignore very short messages.
- **Multiple destinations** – route different topics to different chats (routes file).
- **Allowlist** – restrict sources to specific channels/groups.
- **Daily markers** – posts daily start/end summaries with message counts.
- **Heartbeat** – optional periodic status messages.
- **Session persistence** – reuses Telegram session to avoid re-authentication.
- **Ping mentions** – optionally ping a user on each forward.

---

## 🛠️ Tech Stack

- Python 3.10+
- Telethon (Telegram client)
- python-dotenv
- JSON for routes configuration
- asyncio

---

## 📦 Installation (for self‑hosting)

1. **Clone the repository**
   ```bash
   git clone https://github.com/edbarron/worldwatcher.git
   cd worldwatcher
   ```

2. **Create and activate a virtual environment**
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate   # On Windows: .venv\Scripts\activate
   ```

3. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

4. **Set up environment variables**  
   Create a `.env` file in the `worldwatcher/` directory:
   ```env
   API_ID=your_telegram_api_id
   API_HASH=your_telegram_api_hash
   SESSION_NAME=ww_session
   FORWARD_TO=@your_destination_chat
   SOURCE_ALLOWLIST=@source1,@source2
   KEYWORDS_ANY=btc,eth,news
   KEYWORDS_NOT=spam,test
   MIN_LEN=10
   TZ=America/Mazatlan
   SESSION_ALERTS=true
   DAILY_MARKERS=true
   HEARTBEAT_HOURS=0
   ALERT_PING_USERNAME=@your_username
   ROUTES_FILE=routes.json
   ROUTE_FIRST_ONLY=false
   ROUTE_LOG_MATCHES=true
   DEBUG_FILTERS=true
   ```

5. **Prepare the routes file (optional)**  
   If you want to route different topics to different chats, create a `routes.json` file in the **root** directory (next to the `worldwatcher/` folder) with the structure shown in the [Routes Configuration](#-routes-configuration) section.

6. **Run the bot**
   ```bash
   python worldwatcher/main.py
   ```

---

## ⚙️ Configuration

### Environment Variables

| Variable | Description |
| :--- | :--- |
| `API_ID` | Your Telegram API ID (from my.telegram.org) |
| `API_HASH` | Your Telegram API hash |
| `SESSION_NAME` | Name of the session file (default: `ww_session`) |
| `FORWARD_TO` | Destination chat (username, ID, or t.me/c/ link) |
| `SOURCE_ALLOWLIST` | Comma‑separated list of source chats (usernames or IDs) to listen to. Leave empty to listen to all. |
| `KEYWORDS_ANY` | Comma‑separated keywords; at least one must appear in the message. |
| `KEYWORDS_NOT` | Comma‑separated keywords; if any appears, the message is ignored. |
| `MIN_LEN` | Minimum text length for a message to be considered (default 0). |
| `TZ` | IANA timezone (default `UTC`). |
| `SESSION_ALERTS` | Send start/stop messages to destination (`true`/`false`). |
| `DAILY_MARKERS` | Send daily start/end summaries (`true`/`false`). |
| `HEARTBEAT_HOURS` | Send a heartbeat message every N hours (0 = disabled). |
| `ALERT_PING_USERNAME` | Username to ping (mention) on each forward (optional). |
| `ROUTES_FILE` | Path to JSON routes file (relative to the root directory). |
| `ROUTES_JSON` | Inline JSON routes (overrides `ROUTES_FILE` if set). |
| `ROUTE_FIRST_ONLY` | Stop after the first matching route (`true`/`false`). |
| `ROUTE_LOG_MATCHES` | Log route matches to console (`true`/`false`). |
| `DEBUG_FILTERS` | Log filter decisions for debugging (`true`/`false`). |

---

## 🧭 Routes Configuration

The `routes.json` file defines multiple destination chats with their own rules. Each route has:

- **`name`** – A human-readable name.
- **`to`** – Destination chat (username, ID, or t.me/c/ link).
- **`any`** – List of keywords; at least one must match.
- **`not`** – List of keywords; if any matches, the route is skipped.
- **`min_len`** – Minimum text length for this route (optional, default 0).

Example:

```json
[
  {
    "name": "finance",
    "to": "@Worldwatcher_Finz",
    "any": ["BTC", "ETH", "CPI", "Fed", "stocks"],
    "not": ["sports", "celebrity"],
    "min_len": 5
  },
  {
    "name": "politics",
    "to": "@Worldwatcher_Pol",
    "any": ["election", "president", "war", "sanctions"],
    "not": ["weather", "sports"]
  }
]
```

The bot will forward a message to **all** routes that match (unless `ROUTE_FIRST_ONLY` is `true`). Additionally, if the message comes from a source (not the main destination) and matches the global `KEYWORDS_ANY`/`NOT` rules, it will also be forwarded to the main `FORWARD_TO` destination.

---

## 📊 How It Works

1. **Listen** – The bot listens to all groups/channels where your account is a member.
2. **Filter** – It checks each message against:
   - The global `KEYWORDS_ANY` / `KEYWORDS_NOT` (if the message originates from an external source).
   - Each route’s own `any`/`not` rules.
3. **Forward** – If a message matches, it is **forwarded as a whole** (text + media) to the corresponding destination(s). If forwarding is restricted, it re‑uploads the media with the caption.
4. **Daily markers** – Posts a summary at the start and end of each day with the total message count.
5. **Heartbeat** – Optionally sends a periodic status message.

---

## 📁 File Structure

```
worldwatcher/
├── worldwatcher/
│   ├── main.py          # Main bot code
│   └── .env             # Environment variables (not tracked)
├── routes.json          # Optional routes configuration
├── requirements.txt     # Python dependencies
├── README.md            # This file
└── sessions/            # Telethon session files (auto‑created)
```

---

## 🧪 Testing

Run the bot in a test channel first. Use `DEBUG_FILTERS=true` to see why messages are accepted or rejected. You can also send `!route send <text>` from your main destination to test routing rules manually.

---

## 📄 License

MIT – free to use, modify, and distribute.

---

**Maintainer:** [PxlCode Studio](https://pxlcode.xyz) · [GitHub](https://github.com/edbarron)