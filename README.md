# Telegram WORLDWATCHER

Escucha grupos/canales de Telegram donde esté tu cuenta y **reenvía íntegro** (texto + media) los mensajes que cumplan reglas simples (keywords, exclusiones, largo mínimo) a un chat destino.

## Uso rápido
```bash
python -m venv .venv && source .venv/bin/activate  # en Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env   # edita API_ID, API_HASH, FORWARD_TO, etc.
python worldwatcher.py
