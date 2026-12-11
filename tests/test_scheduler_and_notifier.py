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
    now = datetime(2026, 12, 9, 11, 0, 0)
    rng = random.Random(42)

    delay = compute_random_delay_seconds(config, now=now, rng=rng)
    assert 0 <= delay <= 7200


def test_fixed_run_time_disables_random_delay() -> None:
    config = AppConfig(_env_file=None, fixed_run_time="12:30")
    now = datetime(2026, 12, 9, 11, 0, 0)

    assert config.fixed_run_time == "12:30"
    assert compute_random_delay_seconds(config, now=now) == 0


def test_past_window_end_returns_zero_delay() -> None:
    config = AppConfig(_env_file=None)
    now = datetime(2026, 12, 9, 13, 5, 0)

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


def test_cli_retries_on_maintenance_then_succeeds(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from majsoul_daily import cli
    from majsoul_daily.workflow import MaintenanceError

    cfg = AppConfig(
        _env_file=None,
        logs_dir=tmp_path / "logs",
        user_data_dir=tmp_path / "profile",
        templates_dir=tmp_path / "templates",
        transient_retry_interval_minutes=15,
        transient_max_retries=2,
    )
    monkeypatch.setattr(cli, "AppConfig", lambda: cfg)

    class DummyBrowser:
        def __init__(self, config: AppConfig) -> None:
            self.config = config

        def __enter__(self) -> object:
            return object()

        def __exit__(self, *args: object) -> None:
            return None

    monkeypatch.setattr(cli, "MajsoulBrowser", DummyBrowser)

    calls = {"count": 0}

    def fake_workflow(page: object, config: AppConfig) -> DailyRunReport:
        calls["count"] += 1
        if calls["count"] == 1:
            raise MaintenanceError("under maintenance")
        return DailyRunReport(
            logged_in=True,
            popups_closed=0,
            gifts_bought=2,
            revive_claimed=True,
            stopped_reason="insufficient_coin_disabled_button",
        )

    monkeypatch.setattr(cli, "run_daily_workflow", fake_workflow)

    slept: list[float] = []
    monkeypatch.setattr(cli.time, "sleep", lambda sec: slept.append(sec))

    notified: list[str] = []
    monkeypatch.setattr(
        cli,
        "send_email_notification",
        lambda config, subject, body, attachment_path=None: notified.append(subject) or True,
    )

    exit_code = cli.main(["--mode", "run"])
    assert exit_code == 0
    assert calls["count"] == 2
    assert slept == [15 * 60]
    assert len(notified) == 2
    assert "自动重试" in notified[0]
    assert "执行成功" in notified[1]


def test_cli_wait_mode_runs_delay_without_browser(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from majsoul_daily import cli

    cfg = AppConfig(
        _env_file=None,
        logs_dir=tmp_path / "logs",
        user_data_dir=tmp_path / "profile",
        templates_dir=tmp_path / "templates",
    )
    monkeypatch.setattr(cli, "AppConfig", lambda: cfg)

    called: list[bool] = []
    monkeypatch.setattr(
        cli,
        "apply_random_delay_if_enabled",
        lambda config, use_random_delay: called.append(use_random_delay) or 0,
    )

    exit_code = cli.main(["--mode", "wait", "--random-delay"])
    assert exit_code == 0
    assert called == [True]
