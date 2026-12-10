"""Unit tests for randomized scheduling and SMTP email notifications."""

from __future__ import annotations

import random
import smtplib
from datetime import datetime
from unittest.mock import MagicMock

import pytest
from pydantic import ValidationError

from majsoul_daily.config import AppConfig
from majsoul_daily.notifier import (
    build_failure_email,
    build_success_email,
    find_latest_recent_screenshot,
    send_email_notification,
)
from majsoul_daily.scheduler import compute_random_delay_seconds
from majsoul_daily.workflow import DailyRunReport


def test_random_delay_within_default_window() -> None:
    config = AppConfig(_env_file=None)
    now = datetime(2026, 12, 9, 14, 0, 0)
    rng = random.Random(42)

    delay = compute_random_delay_seconds(config, now=now, rng=rng)
    assert 0 <= delay <= 10800


def test_fixed_run_time_disables_random_delay() -> None:
    config = AppConfig(_env_file=None, fixed_run_time="15:30")
    now = datetime(2026, 12, 9, 14, 0, 0)

    assert config.fixed_run_time == "15:30"
    assert compute_random_delay_seconds(config, now=now) == 0


def test_past_window_end_returns_zero_delay() -> None:
    config = AppConfig(_env_file=None)
    now = datetime(2026, 12, 9, 17, 5, 0)

    assert compute_random_delay_seconds(config, now=now) == 0


def test_invalid_hhmm_raises_validation_error() -> None:
    with pytest.raises(ValidationError):
        AppConfig(_env_file=None, fixed_run_time="25:99")


def test_email_format_success_and_failure() -> None:
    report = DailyRunReport(
        logged_in=True,
        popups_closed=1,
        gifts_bought=3,
        revive_claimed=True,
        stopped_reason="insufficient_coin_disabled_button",
    )
    subject, body = build_success_email(report, datetime(2026, 12, 9, 11, 45, 0))
    assert "执行成功" in subject
    assert "购买 3 个礼物" in subject
    assert "insufficient_coin_disabled_button" in body

    err_subject, err_body = build_failure_email(
        RuntimeError("network timeout"),
        datetime(2026, 12, 9, 11, 45, 0),
    )
    assert "执行失败" in err_subject
    assert "RuntimeError" in err_subject
    assert "network timeout" in err_body


def test_send_email_notification_skips_when_disabled() -> None:
    config = AppConfig(_env_file=None, smtp_enabled=False)
    assert send_email_notification(config, "sub", "body") is False


def test_send_email_notification_sends_and_handles_smtp_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mock_server = MagicMock()
    mock_smtp_cls = MagicMock()
    mock_smtp_cls.return_value.__enter__.return_value = mock_server
    monkeypatch.setattr(smtplib, "SMTP_SSL", mock_smtp_cls)

    config = AppConfig(
        _env_file=None,
        smtp_enabled=True,
        smtp_host="smtp.example.com",
        smtp_port=465,
        smtp_user="sender@example.com",
        smtp_password="app-password",
        notify_to="receiver@example.com",
    )
    assert send_email_notification(config, "Test Subject", "Test Body") is True
    mock_server.login.assert_called_once_with("sender@example.com", "app-password")
    mock_server.send_message.assert_called_once()

    mock_smtp_cls.side_effect = OSError("connection refused")
    assert send_email_notification(config, "Test Subject", "Test Body") is False


def test_send_email_attaches_recent_screenshot(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    shot = tmp_path / "fail_20261210.png"
    shot.write_bytes(b"\x89PNG\r\n\x1a\nfake")
    assert find_latest_recent_screenshot(tmp_path) == shot

    mock_server = MagicMock()
    mock_smtp_cls = MagicMock()
    mock_smtp_cls.return_value.__enter__.return_value = mock_server
    monkeypatch.setattr(smtplib, "SMTP_SSL", mock_smtp_cls)

    config = AppConfig(
        _env_file=None,
        smtp_enabled=True,
        smtp_host="smtp.example.com",
        smtp_port=465,
        smtp_user="sender@example.com",
        smtp_password="app-password",
        notify_to="receiver@example.com",
    )
    assert send_email_notification(config, "Fail", "Body", attachment_path=shot) is True
    sent_msg = mock_server.send_message.call_args[0][0]
    attachments = list(sent_msg.iter_attachments())
    assert len(attachments) == 1
    assert attachments[0].get_filename() == "fail_20261210.png"
