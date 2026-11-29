from __future__ import annotations

import asyncio
import logging
from datetime import datetime, time, timedelta, timezone

from . import sentence_services

logger = logging.getLogger(__name__)
KST = timezone(timedelta(hours=9))


def seconds_until_next_day(now: datetime) -> float:
    local_now = now.astimezone(KST)
    midnight = datetime.combine(local_now.date() + timedelta(days=1), time.min, tzinfo=KST)
    return max(1.0, (midnight - local_now).total_seconds())


async def daily_story_loop() -> None:
    """Prepare today's story on startup and at each Korean midnight."""
    while True:
        try:
            story = await asyncio.to_thread(sentence_services.get_daily_story)
            now = datetime.now(KST)
            if story and story["story_date"] == now.date().isoformat():
                delay = seconds_until_next_day(now)
            else:
                # New sentences can make a previously empty notebook eligible.
                delay = min(60.0, seconds_until_next_day(now))
        except Exception:
            logger.exception("Daily story generation failed; retrying in five minutes")
            delay = 300.0
        await asyncio.sleep(delay)
