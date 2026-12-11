"""Localhost web configuration UI for beginner-friendly setup."""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import threading
import urllib.request
import webbrowser
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from majsoul_daily.config import AppConfig
from majsoul_daily.notifier import send_email_notification

logger = logging.getLogger(__name__)

STATIC_HTML_PATH = Path(__file__).resolve().parent / "static" / "index.html"
DEFAULT_TASK_NAME = "MajsoulDailyAutomation"


def _project_root() -> Path:
    return Path.cwd()


def sanitize_config_for_ui(config: AppConfig) -> dict[str, Any]:
    """Return UI-safe config dictionary without exposing secret values."""
    return {
        "server_url": config.server_url,
        "headless": config.headless,
        "email": config.email or "",
        "has_password": config.password is not None and bool(config.password.get_secret_value()),
        "fixed_run_time": config.fixed_run_time or "",
        "random_window_start": config.random_window_start,
        "random_window_end": config.random_window_end,
        "transient_retry_interval_minutes": config.transient_retry_interval_minutes,
        "transient_max_retries": config.transient_max_retries,
        "smtp_enabled": config.smtp_enabled,
        "smtp_host": config.smtp_host,
        "smtp_port": config.smtp_port,
        "smtp_user": config.smtp_user or "",
        "has_smtp_password": config.smtp_password is not None
        and bool(config.smtp_password.get_secret_value()),
        "notify_to": config.notify_to or "",
    }


def save_config_to_env(
    payload: dict[str, Any],
    env_path: Path,
    existing: AppConfig,
) -> AppConfig:
    """Validate incoming UI payload and persist settings to `.env`."""
    password_val = payload.get("password")
    if password_val:
        effective_password = str(password_val)
    elif existing.password is not None:
        effective_password = existing.password.get_secret_value()
    else:
        effective_password = ""

    smtp_pwd_val = payload.get("smtp_password")
    if smtp_pwd_val:
        effective_smtp_pwd = str(smtp_pwd_val)
    elif existing.smtp_password is not None:
        effective_smtp_pwd = existing.smtp_password.get_secret_value()
    else:
        effective_smtp_pwd = ""

    candidate = AppConfig.model_validate(
        {
            "server_url": str(payload.get("server_url", existing.server_url)).strip(),
            "headless": bool(payload.get("headless", existing.headless)),
            "email": str(payload.get("email", "")).strip() or None,
            "password": effective_password or None,
            "fixed_run_time": str(payload.get("fixed_run_time", "")).strip() or None,
            "random_window_start": str(
                payload.get("random_window_start", existing.random_window_start)
            ).strip(),
            "random_window_end": str(
                payload.get("random_window_end", existing.random_window_end)
            ).strip(),
            "transient_retry_interval_minutes": int(
                payload.get(
                    "transient_retry_interval_minutes",
                    existing.transient_retry_interval_minutes,
                )
            ),
            "transient_max_retries": int(
                payload.get("transient_max_retries", existing.transient_max_retries)
            ),
            "smtp_enabled": bool(payload.get("smtp_enabled", existing.smtp_enabled)),
            "smtp_host": str(payload.get("smtp_host", existing.smtp_host)).strip(),
            "smtp_port": int(payload.get("smtp_port", existing.smtp_port)),
            "smtp_user": str(payload.get("smtp_user", "")).strip() or None,
            "smtp_password": effective_smtp_pwd or None,
            "notify_to": str(payload.get("notify_to", "")).strip() or None,
        }
    )

    lines = [
        f"MAJSOUL_SERVER_URL={candidate.server_url}",
        f"MAJSOUL_HEADLESS={'true' if candidate.headless else 'false'}",
        f"MAJSOUL_EMAIL={candidate.email or ''}",
        f"MAJSOUL_PASSWORD={effective_password}",
        "",
        f"MAJSOUL_FIXED_RUN_TIME={candidate.fixed_run_time or ''}",
        f"MAJSOUL_RANDOM_WINDOW_START={candidate.random_window_start}",
        f"MAJSOUL_RANDOM_WINDOW_END={candidate.random_window_end}",
        f"MAJSOUL_TRANSIENT_RETRY_INTERVAL_MINUTES={candidate.transient_retry_interval_minutes}",
        f"MAJSOUL_TRANSIENT_MAX_RETRIES={candidate.transient_max_retries}",
        "",
        f"MAJSOUL_SMTP_ENABLED={'true' if candidate.smtp_enabled else 'false'}",
        f"MAJSOUL_SMTP_HOST={candidate.smtp_host}",
        f"MAJSOUL_SMTP_PORT={candidate.smtp_port}",
        f"MAJSOUL_SMTP_USER={candidate.smtp_user or ''}",
        f"MAJSOUL_SMTP_PASSWORD={effective_smtp_pwd}",
        f"MAJSOUL_NOTIFY_TO={candidate.notify_to or ''}",
        "",
    ]
    env_path.write_text("\n".join(lines), encoding="utf-8")
    return candidate


def _query_scheduled_task(task_name: str = DEFAULT_TASK_NAME) -> dict[str, Any]:
    ps_cmd = (
        f"$t = Get-ScheduledTask -TaskName '{task_name}' -ErrorAction SilentlyContinue; "
        "if ($null -eq $t) { '{\"exists\":false}' } "
        "else { $info = Get-ScheduledTaskInfo $t; "
        "@{exists=$true; state=[string]$t.State; next_run=([string]$info.NextRunTime)} | ConvertTo-Json -Compress }"
    )
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_cmd],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return json.loads(proc.stdout.strip())
    except Exception as err:
        logger.debug("Failed to query scheduled task: %s", err)
    return {"exists": False, "state": "未知", "next_run": ""}


def _read_recent_log(logs_dir: Path, max_lines: int = 35) -> str:
    today_log = logs_dir / f"run_{datetime.now():%Y%m%d}.log"
    if not today_log.is_file():
        return ""
    lines = today_log.read_text(encoding="utf-8", errors="replace").splitlines()
    return "\n".join(lines[-max_lines:])


class _ControlPanelState:
    def __init__(self, root_dir: Path) -> None:
        self.root_dir = root_dir
        self.env_path = root_dir / ".env"
        self.lock = threading.Lock()
        self.active_proc: subprocess.Popen[str] | None = None

    def load_config(self) -> AppConfig:
        return AppConfig(_env_file=self.env_path if self.env_path.is_file() else None)

    def spawn_cli(self, *args: str) -> bool:
        with self.lock:
            if self.active_proc is not None and self.active_proc.poll() is None:
                return False
            env = os.environ.copy()
            env["PYTHONPATH"] = str(self.root_dir / "src")
            self.active_proc = subprocess.Popen(
                [sys.executable, "-m", "majsoul_daily.cli", *args],
                cwd=str(self.root_dir),
                env=env,
            )
            return True


def _make_handler(
    state: _ControlPanelState,
    shutdown_cb: Any = None,
) -> type[BaseHTTPRequestHandler]:
    class ControlPanelHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            logger.debug("WebUI HTTP: " + format, *args)

        def _send_json(self, status: HTTPStatus, payload: dict[str, Any]) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            if self.path == "/" or self.path.startswith("/?"):
                html_bytes = STATIC_HTML_PATH.read_bytes()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html_bytes)))
                self.end_headers()
                self.wfile.write(html_bytes)
                return

            if self.path == "/api/status":
                cfg = state.load_config()
                profile_dir = state.root_dir / cfg.user_data_dir
                profile_exists = profile_dir.is_dir() and any(profile_dir.iterdir())
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "config": sanitize_config_for_ui(cfg),
                        "profile_exists": profile_exists,
                        "task": _query_scheduled_task(),
                        "recent_log": _read_recent_log(state.root_dir / cfg.logs_dir),
                    },
                )
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

        def do_POST(self) -> None:
            if self.path == "/api/config":
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length)
                try:
                    payload = json.loads(raw.decode("utf-8"))
                    existing = state.load_config()
                    save_config_to_env(payload, state.env_path, existing)
                except (json.JSONDecodeError, ValidationError, ValueError) as err:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(err)})
                    return
                self._send_json(HTTPStatus.OK, {"message": "配置已保存到 .env！如修改了定时时间请再点一次「启用/更新定时任务」。"})
                return

            if self.path == "/api/action/login":
                if not state.spawn_cli("--mode", "login", "--headed"):
                    self._send_json(HTTPStatus.CONFLICT, {"error": "已有后台任务正在运行，请先等待完成。"})
                    return
                self._send_json(HTTPStatus.OK, {"message": "已启动登录窗口，请在浏览器完成登录后回到终端按 Enter（或关闭窗口）。"})
                return

            if self.path == "/api/action/run":
                if not state.spawn_cli("--mode", "run", "--headed"):
                    self._send_json(HTTPStatus.CONFLICT, {"error": "已有后台任务正在运行，请先等待完成。"})
                    return
                self._send_json(HTTPStatus.OK, {"message": "已启动单次试跑（有头窗口），下方日志区将自动刷新进度。"})
                return

            if self.path == "/api/action/test-email":
                cfg = state.load_config()
                if not cfg.smtp_enabled:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "请先勾选「开启每日结果邮件自动提醒」并保存配置。"})
                    return
                ok = send_email_notification(
                    cfg,
                    "[雀魂日常] 控制台测试邮件",
                    "这是一封来自雀魂自动化控制台的测试邮件，说明你的 SMTP 配置完全正常！",
                )
                if not ok:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "发送失败，请检查发件邮箱、SMTP 服务器与授权码是否正确。"})
                    return
                self._send_json(HTTPStatus.OK, {"message": f"测试邮件已发送至 {cfg.notify_to}，请查收！"})
                return

            if self.path in ("/api/action/register-task", "/api/action/unregister-task", "/api/action/create-shortcut"):
                script_map = {
                    "/api/action/register-task": "register_task.ps1",
                    "/api/action/unregister-task": "unregister_task.ps1",
                    "/api/action/create-shortcut": "create_shortcut.ps1",
                }
                script_path = state.root_dir / "scripts" / script_map[self.path]
                proc = subprocess.run(
                    ["powershell", "-ExecutionPolicy", "Bypass", "-File", str(script_path)],
                    cwd=str(state.root_dir),
                    capture_output=True,
                    text=True,
                    check=False,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                if proc.returncode != 0:
                    self._send_json(
                        HTTPStatus.INTERNAL_SERVER_ERROR,
                        {"error": proc.stderr.strip() or proc.stdout.strip() or "脚本执行失败"},
                    )
                    return
                self._send_json(HTTPStatus.OK, {"message": proc.stdout.strip() or "操作成功！"})
                return

            if self.path == "/api/action/shutdown":
                self._send_json(HTTPStatus.OK, {"message": "控制台服务正在退出..."})
                if shutdown_cb is not None:
                    threading.Thread(target=shutdown_cb, daemon=True).start()
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

    return ControlPanelHandler


def create_ui_server(
    root_dir: Path | None = None,
    host: str = "127.0.0.1",
    port: int = 0,
) -> ThreadingHTTPServer:
    """Create the localhost control panel HTTP server."""
    state = _ControlPanelState(root_dir or _project_root())
    holder: dict[str, ThreadingHTTPServer] = {}

    def _shutdown() -> None:
        srv = holder.get("server")
        if srv is not None:
            srv.shutdown()

    server = ThreadingHTTPServer((host, port), _make_handler(state, shutdown_cb=_shutdown))
    holder["server"] = server
    return server


def _check_existing_ui_url(port_file: Path) -> str | None:
    if not port_file.is_file():
        return None
    try:
        port = int(port_file.read_text(encoding="utf-8").strip())
        url = f"http://127.0.0.1:{port}/api/status"
        with urllib.request.urlopen(url, timeout=1.0) as resp:
            if resp.status == 200:
                return f"http://127.0.0.1:{port}/"
    except Exception:
        return None
    return None


def launch_ui(open_browser: bool = True, port: int = 0) -> None:
    """Start the local web control panel and block until exit."""
    root = _project_root()
    logs_dir = root / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    port_file = logs_dir / "ui_port.txt"

    existing_url = _check_existing_ui_url(port_file)
    if existing_url is not None:
        if open_browser:
            webbrowser.open(existing_url)
        return

    server = create_ui_server(root_dir=root, port=port)
    actual_port = server.server_address[1]
    port_file.write_text(str(actual_port), encoding="utf-8")
    url = f"http://127.0.0.1:{actual_port}/"
    if sys.stdout is not None:
        print(f"雀魂日常自动化控制台已启动: {url}")
        print("在网页右上角点击「退出软件」或按 Ctrl+C 关闭控制台。")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        if sys.stdout is not None:
            print("\n控制台已关闭。")
    finally:
        port_file.unlink(missing_ok=True)
        server.server_close()
