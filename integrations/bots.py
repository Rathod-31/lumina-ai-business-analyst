"""Chat bots: Slack, Teams, WhatsApp (lazy SDKs, graceful fallback).

Each bot wraps its SDK lazily; if the SDK/token is absent, send() returns a
queued status instead of raising, so the app keeps running. A BotDispatcher
routes an outgoing message to the requested platform.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Optional


class _BaseBot:
    platform = "base"
    def __init__(self, token: Optional[str] = None) -> None:
        self.token = token
    def send(self, channel: str, text: str) -> Dict[str, Any]:
        try:
            return self._send(channel, text)
        except Exception as e:  # graceful
            return {"platform": self.platform, "status": "queued", "reason": str(e)}
    def _send(self, channel: str, text: str) -> Dict[str, Any]:
        raise NotImplementedError


class SlackBot(_BaseBot):
    platform = "slack"
    def _send(self, channel, text):
        from slack_sdk import WebClient  # lazy
        if not self.token:
            raise RuntimeError("no slack token")
        WebClient(token=self.token).chat_postMessage(channel=channel, text=text)
        return {"platform": "slack", "status": "sent", "channel": channel}


class TeamsBot(_BaseBot):
    platform = "teams"
    def _send(self, channel, text):
        import requests  # lazy (incoming webhook)
        if not self.token:
            raise RuntimeError("no teams webhook")
        requests.post(self.token, json={"text": text}, timeout=10)
        return {"platform": "teams", "status": "sent"}


class WhatsAppBot(_BaseBot):
    platform = "whatsapp"
    def _send(self, channel, text):
        from twilio.rest import Client  # lazy
        if not self.token:
            raise RuntimeError("no whatsapp/twilio creds")
        # token expected as "sid:auth"
        sid, auth = self.token.split(":", 1)
        Client(sid, auth).messages.create(to=f"whatsapp:{channel}", from_="whatsapp:+14155238886", body=text)
        return {"platform": "whatsapp", "status": "sent"}


class BotDispatcher:
    def __init__(self, **bots: _BaseBot) -> None:
        self.bots = {b.platform: b for b in bots.values()}
    def send(self, platform: str, channel: str, text: str) -> Dict[str, Any]:
        bot = self.bots.get(platform)
        if not bot:
            return {"status": "no_such_platform", "platform": platform}
        return bot.send(channel, text)
