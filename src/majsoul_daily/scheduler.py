"""Randomized execution window calculation for anti-detection scheduling."""

from __future__ import annotations

import logging
import random
import time
from datetime import datetime, timedelta

from majsoul_daily.config import AppConfig

logger = logging.getLogger(__name__)


def _today_at(base_now: datetime, hhmm: str) -> datetime:
    hour_str, minute_str = hhmm.split(":")
    return base_now.replace(
        hour=int(hour_str),
        minute=int(minute_str),
        second=0,
        microsecond=0,
    )


def compute_random_delay_seconds(
    config: AppConfig,
    now: datetime | None = None,
    rng: random.Random | None = None,
) -> int:
    """Compute random delay in seconds within the configured window.

    Returns 0 when `fixed_run_time` is configured or when the current time
    has already passed `random_window_end`.
    """
    if config.fixed_run_time is not None:
        return 0

    current = now if now is not None else datetime.now()
    start_dt = _today_at(current, config.random_window_start)
    end_dt = _today_at(current, config.random_window_end)
    if end_dt <= start_dt:
        raise ValueError(
            f"random_window_end ({config.random_window_end}) must be later than "
            f"random_window_start ({config.random_window_start})"
        )

    if current >= end_dt:
        return 0

    effective_start = max(current, start_dt)
    remaining_seconds = int((end_dt - effective_start).total_seconds())
    if remaining_seconds <= 0:
        return 0

    generator = rng if rng is not None else random.Random()
    offset_from_start = generator.randint(0, remaining_seconds)
    wait_before_start = max(0, int((start_dt - current).total_seconds()))
    return wait_before_start + offset_from_start


def apply_random_delay_if_enabled(config: AppConfig, use_random_delay: bool) -> int:
    """Sleep for a randomized delay when enabled and no fixed time is set."""
    if not use_random_delay:
        return 0
    delay_sec = compute_random_delay_seconds(config)
    if delay_sec <= 0:
        return 0

    planned_at = datetime.now() + timedelta(seconds=delay_sec)
    logger.info(
        "Random delay enabled: sleeping %d seconds (planned run around %s).",
        delay_sec,
        planned_at.strftime("%H:%M:%S"),
    )
    time.sleep(delay_sec)
    return delay_sec
