"""The app's idea of "today".

Streamlit Community Cloud runs on UTC, so ``date.today()`` there is a day behind for users
east of UTC in the early morning (00:00-08:00 in the Philippines). Every "today" in BALANSE
comes from here instead, in the time zone named by BALANSE_TZ (default Asia/Manila).
If that zone cannot be loaded (for example Windows without the tzdata package),
the computer's own date is used, which is right for the desktop app.
"""
from __future__ import annotations

import os
from datetime import date, datetime

DEFAULT_TZ = "Asia/Manila"


def zone_name() -> str:
    return (os.environ.get("BALANSE_TZ") or DEFAULT_TZ).strip()


def today() -> date:
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo(zone_name())).date()
    except Exception:          # unknown zone name or no time-zone data on this computer
        return date.today()
