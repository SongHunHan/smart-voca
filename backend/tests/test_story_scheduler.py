from __future__ import annotations

import asyncio
import unittest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

from app import main, story_scheduler


class StorySchedulerTests(unittest.IsolatedAsyncioTestCase):
    def test_next_midnight_uses_kst_even_when_clock_is_utc(self) -> None:
        self.assertEqual(
            story_scheduler.seconds_until_next_day(datetime(2026, 11, 25, 14, 59, 59, tzinfo=timezone.utc)),
            1,
        )
        self.assertEqual(
            story_scheduler.seconds_until_next_day(datetime(2026, 11, 25, 15, 0, 0, tzinfo=timezone.utc)),
            86400,
        )
        self.assertEqual(
            story_scheduler.seconds_until_next_day(datetime(2026, 12, 31, 15, 0, 0, tzinfo=timezone.utc)),
            86400,
        )

    async def run_one_iteration(self, now: datetime, result=None, error=None) -> float:
        sleep = AsyncMock(side_effect=asyncio.CancelledError)
        generate = AsyncMock(side_effect=error, return_value=result)
        with patch.object(story_scheduler, "datetime") as clock, \
                patch.object(story_scheduler.asyncio, "to_thread", generate), \
                patch.object(story_scheduler.asyncio, "sleep", sleep):
            clock.now.return_value = now
            clock.combine.side_effect = datetime.combine
            with self.assertRaises(asyncio.CancelledError):
                await story_scheduler.daily_story_loop()
            generate.assert_awaited_once_with(story_scheduler.sentence_services.get_daily_story)
            sleep.assert_awaited_once()
            return sleep.await_args.args[0]

    async def test_startup_prepares_today_then_waits_until_korean_midnight(self) -> None:
        now = datetime(2026, 11, 25, 23, 59, 30, tzinfo=story_scheduler.KST)
        delay = await self.run_one_iteration(now, {"story_date": "2026-11-25"})
        self.assertEqual(delay, 30)

    async def test_not_enough_sentences_retries_without_waiting_a_day(self) -> None:
        noon = datetime(2026, 11, 25, 12, 0, tzinfo=story_scheduler.KST)
        self.assertEqual(await self.run_one_iteration(noon), 60)
        before_midnight = datetime(2026, 11, 25, 23, 59, 50, tzinfo=story_scheduler.KST)
        self.assertEqual(await self.run_one_iteration(before_midnight), 10)

    async def test_generation_spanning_midnight_retries_for_new_day(self) -> None:
        after_midnight = datetime(2026, 11, 26, 0, 0, 1, tzinfo=story_scheduler.KST)
        delay = await self.run_one_iteration(after_midnight, {"story_date": "2026-11-25"})
        self.assertEqual(delay, 60)

    async def test_generation_failure_logs_and_retries(self) -> None:
        now = datetime(2026, 11, 25, 12, 0, tzinfo=story_scheduler.KST)
        with self.assertLogs(story_scheduler.logger, level="ERROR") as logs:
            delay = await self.run_one_iteration(now, error=RuntimeError("Temporary AI failure"))
        self.assertEqual(delay, 300)
        self.assertIn("Temporary AI failure", "\n".join(logs.output))

    async def test_midnight_wakeup_prepares_following_days_story(self) -> None:
        times = [
            datetime(2026, 11, 25, 23, 59, 59, tzinfo=story_scheduler.KST),
            datetime(2026, 11, 26, 0, 0, tzinfo=story_scheduler.KST),
        ]
        generate = AsyncMock(side_effect=[{"story_date": "2026-11-25"}, {"story_date": "2026-11-26"}])
        sleep = AsyncMock(side_effect=[None, asyncio.CancelledError])
        with patch.object(story_scheduler, "datetime") as clock, \
                patch.object(story_scheduler.asyncio, "to_thread", generate), \
                patch.object(story_scheduler.asyncio, "sleep", sleep):
            clock.now.side_effect = times
            clock.combine.side_effect = datetime.combine
            with self.assertRaises(asyncio.CancelledError):
                await story_scheduler.daily_story_loop()
        self.assertEqual(generate.await_count, 2)
        self.assertEqual([call.args[0] for call in sleep.await_args_list], [1, 86400])

    async def test_shutdown_cancels_generation_without_retry_sleep(self) -> None:
        generate = AsyncMock(side_effect=asyncio.CancelledError)
        sleep = AsyncMock()
        with patch.object(story_scheduler.asyncio, "to_thread", generate), \
                patch.object(story_scheduler.asyncio, "sleep", sleep):
            with self.assertRaises(asyncio.CancelledError):
                await story_scheduler.daily_story_loop()
        sleep.assert_not_awaited()

    async def test_lifespan_initializes_database_and_cancels_scheduler(self) -> None:
        started = asyncio.Event()
        stopped = asyncio.Event()

        async def background_loop():
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                stopped.set()

        with patch.object(main.db, "ensure_database") as initialize, \
                patch.object(main, "daily_story_loop", background_loop):
            async with main.lifespan(main.app):
                await asyncio.wait_for(started.wait(), timeout=1)
                initialize.assert_called_once_with()
                self.assertFalse(stopped.is_set())
            self.assertTrue(stopped.is_set())


if __name__ == "__main__":
    unittest.main()
