"""Send one explicit Telegram test message using live environment settings."""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.settings import load_settings
from core.telegramer import TelegramMessage, Telegramer


def main() -> int:
    settings = load_settings()
    telegramer = Telegramer(settings)
    telegramer.send_message(
        TelegramMessage(
            "<b>Rental Radar Test</b>\n\nTelegram configuration works.",
            disable_web_page_preview=True,
        )
    )
    print("Telegram test message sent")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
