"""Command-line entry point for Majsoul daily automation."""

from __future__ import annotations

import argparse
import logging
import sys
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from majsoul_daily.browser import BrowserLaunchError, MajsoulBrowser
from majsoul_daily.config import AppConfig
from majsoul_daily.notifier import (
    build_failure_email,
    build_success_email,
    find_latest_recent_screenshot,
    send_email_notification,
)
from majsoul_daily.scheduler import apply_random_delay_if_enabled
from majsoul_daily.workflow import (
    LoginRequiredError,
    MaintenanceError,
    WorkflowError,
    run_daily_workflow,
)


def _configure_logging(logs_dir: Path) -> None:
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_file = logs_dir / f"run_{datetime.now():%Y%m%d}.log"
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler(log_file, encoding="utf-8"),
        ],
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="majsoul-daily",
        description="Mahjong Soul daily gift purchase & revive coin automation",
    )
    parser.add_argument(
        "--mode",
        choices=("run", "login", "capture", "wait", "ui"),
        default="run",
        help="Execution mode: `run` (daily task), `login` (manual login), `capture` (screenshots), `wait` (sleep window), `ui` (web config panel).",
    )
    parser.add_argument(
        "--headed",
        action="store_true",
        help="Show browser window instead of running headless.",
    )
    parser.add_argument(
        "--random-delay",
        action="store_true",
        help="Wait a random offset within the configured window (ignored when MAJSOUL_FIXED_RUN_TIME is set).",
    )
    return parser


def _run_login_mode(config: AppConfig) -> int:
    print("正在打开雀魂网页版，请在浏览器窗口中完成登录。")
    print("进入游戏大厅后，回到此终端按 Enter 键保存登录态并退出。")
    with MajsoulBrowser(config):
        input("登录完成后按 Enter 键退出...")
    print(f"登录态已保存至: {config.user_data_dir.resolve()}")
    return 0


def _run_capture_mode(config: AppConfig) -> int:
    print("截图校准模式已启动（固定视口 1280x720）。")
    print("请在浏览器中切换到目标界面后，按 Enter 键截图；输入 q 后按 Enter 退出。")
    with MajsoulBrowser(config) as page:
        index = 1
        while True:
            cmd = input(f"[第 {index} 张] 按 Enter 截图（输入 q 退出）: ").strip().lower()
            if cmd == "q":
                break
            out_path = config.logs_dir / f"capture_{datetime.now():%Y%m%d_%H%M%S}_{index:02d}.png"
            page.screenshot(path=str(out_path), type="png")
            print(f"已保存截图: {out_path}")
            index += 1
    return 0


def main(argv: list[str] | None = None) -> int:
    """CLI entry point returning process exit code."""
    parser = _build_parser()
    args = parser.parse_args(argv)

    config = AppConfig()
    if args.headed or args.mode in ("login", "capture"):
        config = config.model_copy(update={"headless": False})

    _configure_logging(config.logs_dir)
    logger = logging.getLogger(__name__)

    if args.mode == "login":
        return _run_login_mode(config)
    if args.mode == "capture":
        return _run_capture_mode(config)
    if args.mode == "wait":
        apply_random_delay_if_enabled(config, use_random_delay=args.random_delay)
        return 0
    if args.mode == "ui":
        from majsoul_daily.web_ui import launch_ui

        launch_ui(open_browser=True)
        return 0

    apply_random_delay_if_enabled(config, use_random_delay=args.random_delay)

    max_attempts = 1 + config.transient_max_retries
    for attempt in range(1, max_attempts + 1):
        try:
            with MajsoulBrowser(config) as page:
                report = run_daily_workflow(page, config)
            logger.info("Daily workflow finished: %s", report)
            subject, body = build_success_email(report, datetime.now())
            send_email_notification(config, subject, body)
            return 0
        except (MaintenanceError, BrowserLaunchError, LoginRequiredError, PlaywrightTimeoutError) as err:
            has_more_attempts = attempt < max_attempts
            retry_minutes = (
                config.transient_retry_interval_minutes if has_more_attempts else None
            )
            logger.warning(
                "Transient failure on attempt %d/%d (%s): %s",
                attempt,
                max_attempts,
                type(err).__name__,
                err,
            )
            subject, body = build_failure_email(
                err,
                datetime.now(),
                retry_in_minutes=retry_minutes,
                attempt=attempt,
                max_attempts=max_attempts,
            )
            screenshot = find_latest_recent_screenshot(config.logs_dir)
            send_email_notification(config, subject, body, attachment_path=screenshot)
            if not has_more_attempts:
                return 2
            logger.info(
                "Waiting %d minutes before retry attempt %d/%d...",
                config.transient_retry_interval_minutes,
                attempt + 1,
                max_attempts,
            )
            time.sleep(config.transient_retry_interval_minutes * 60)
        except WorkflowError as err:
            logger.error("Workflow stopped: %s", err)
            subject, body = build_failure_email(err, datetime.now())
            screenshot = find_latest_recent_screenshot(config.logs_dir)
            send_email_notification(config, subject, body, attachment_path=screenshot)
            return 2
        except Exception as err:
            logger.exception("Unexpected error during daily run: %s", err)
            subject, body = build_failure_email(err, datetime.now())
            screenshot = find_latest_recent_screenshot(config.logs_dir)
            send_email_notification(config, subject, body, attachment_path=screenshot)
            return 1

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
