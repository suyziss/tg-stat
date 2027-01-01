# TG Stats

A private, local-first Telegram account analytics dashboard powered by Telegram MTProto through Telethon.

## Features
- Telegram phone/code/optional 2-step verification login
- Account profile and dialog overview
- Daily message activity and top conversations
- Responsive Material You-inspired light/dark interface
- Real account data only; no demo statistics

## Setup
1. Copy `.env.example` to `.env`.
2. Add your API ID and API Hash from https://my.telegram.org to `.env`.
3. Install Python 3.11+ and dependencies with `pip install -r requirements.txt`.
4. Run `python run.py` and open http://127.0.0.1:8000.

The server binds to localhost by default. Do not expose it directly to the public internet: it handles Telegram login codes and a reusable MTProto session. Never commit `.env` or session files.

Analytics are limited by Telegram API access and the history the app can retrieve.