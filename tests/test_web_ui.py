"""Unit tests for the local Web UI control panel."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from majsoul_daily.config import AppConfig
from majsoul_daily.web_ui import create_ui_server, sanitize_config_for_ui, save_config_to_env


def test_sanitize_config_for_ui_masks_secrets() -> None:
    cfg = AppConfig(
        _env_file=None,
        password="my-game-password",
        smtp_password="my-smtp-password",
    )
    sanitized = sanitize_config_for_ui(cfg)

    assert sanitized["has_password"] is True
    assert sanitized["has_smtp_password"] is True
    assert "my-game-password" not in json.dumps(sanitized)
    assert "my-smtp-password" not in json.dumps(sanitized)


def test_save_config_to_env_preserves_existing_secrets_when_blank(tmp_path: Path) -> None:
    env_path = tmp_path / ".env"
    existing = AppConfig(
        _env_file=None,
        password="keep-game-password",
        smtp_password="keep-smtp-password",
    )
    saved = save_config_to_env(
        {
            "server_url": "https://game.maj-soul.net/1/",
            "headless": True,
            "email": "user@example.com",
            "password": "",
            "fixed_run_time": "12:15",
            "random_window_start": "11:00",
            "random_window_end": "13:00",
            "transient_retry_interval_minutes": 20,
            "transient_max_retries": 2,
            "smtp_enabled": True,
            "smtp_host": "smtp.qq.com",
            "smtp_port": 465,
            "smtp_user": "sender@qq.com",
            "smtp_password": "",
            "notify_to": "recv@qq.com",
        },
        env_path=env_path,
        existing=existing,
    )

    assert saved.server_url == "https://game.maj-soul.net/1/"
    assert saved.fixed_run_time == "12:15"
    assert saved.password is not None and saved.password.get_secret_value() == "keep-game-password"
    assert saved.smtp_password is not None and saved.smtp_password.get_secret_value() == "keep-smtp-password"
    content = env_path.read_text(encoding="utf-8")
    assert "MAJSOUL_FIXED_RUN_TIME=12:15" in content
    assert "MAJSOUL_SMTP_ENABLED=true" in content


def test_web_ui_http_endpoints(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "logs").mkdir()
    (tmp_path / "browser_profile").mkdir()
    monkeypatch.setattr("majsoul_daily.web_ui._query_scheduled_task", lambda: {"exists": False})

    server = create_ui_server(root_dir=tmp_path, host="127.0.0.1", port=0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as resp:
            assert resp.status == 200
            html = resp.read().decode("utf-8")
            assert "雀魂每日自动化控制台" in html

        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/status", timeout=5) as resp:
            assert resp.status == 200
            status_data = json.loads(resp.read().decode("utf-8"))
            assert "config" in status_data
            assert status_data["profile_exists"] is False

        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/config",
            data=json.dumps({"fixed_run_time": "99:99"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            urllib.request.urlopen(req, timeout=5)
        assert exc_info.value.code == 400

        shutdown_req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/action/shutdown",
            data=b"",
            method="POST",
        )
        with urllib.request.urlopen(shutdown_req, timeout=5) as resp:
            assert resp.status == 200
            assert "退出" in json.loads(resp.read().decode("utf-8"))["message"]
    finally:
        server.shutdown()
        server.server_close()
