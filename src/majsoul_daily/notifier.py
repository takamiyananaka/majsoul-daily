"""SMTP email notification helpers for daily run summaries."""

from __future__ import annotations

import logging
import smtplib
import time
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path

from majsoul_daily.config import AppConfig
from majsoul_daily.workflow import DailyRunReport

logger = logging.getLogger(__name__)


def build_success_email(report: DailyRunReport, finished_at: datetime) -> tuple[str, str]:
    """Format subject and body for a successful daily run."""
    revive_text = "已领取" if report.revive_claimed else "未领取（可能今日已领或未达条件）"
    mail_text = "已领取" if report.mail_claimed else "未领取（无附件或未配置模板）"
    monthly_text = "已领取" if report.monthly_card_claimed else "未领取（今日已领/未开通或未配置模板）"
    subject = f"[雀魂日常] 执行成功 - 购买 {report.gifts_bought} 个礼物 / 复活币{revive_text}"
    body = (
        f"执行时间: {finished_at:%Y-%m-%d %H:%M:%S}\n"
        f"登录状态: {'正常' if report.logged_in else '未登录'}\n"
        f"清理弹窗数: {report.popups_closed}\n"
        f"邮箱附件领取: {mail_text}\n"
        f"月卡魂玉领取: {monthly_text}\n"
        f"购买礼物数量: {report.gifts_bought}\n"
        f"停止购买原因: {report.stopped_reason}\n"
        f"复活币领取: {revive_text}\n"
    )
    return subject, body


def build_failure_email(
    error: BaseException,
    failed_at: datetime,
    retry_in_minutes: int | None = None,
    attempt: int = 1,
    max_attempts: int = 1,
) -> tuple[str, str]:
    """Format subject and body for a failed daily run."""
    error_type = type(error).__name__
    retry_note = ""
    if retry_in_minutes is not None:
        subject = f"[雀魂日常] 暂时受阻({error_type}) - {retry_in_minutes}分钟后自动重试"
        retry_note = (
            f"自动重试计划: 将在 {retry_in_minutes} 分钟后进行第 {attempt + 1}/{max_attempts} 次尝试。\n"
        )
    else:
        subject = f"[雀魂日常] 执行失败 - {error_type}"

    body = (
        f"发生时间: {failed_at:%Y-%m-%d %H:%M:%S}\n"
        f"错误类型: {error_type}\n"
        f"原因说明: {error}\n"
        f"{retry_note}\n"
        "如本次异常触发了截图，已作为附件附在本邮件中（同时保存在本地 `logs/` 目录）。\n"
    )
    return subject, body


def find_latest_recent_screenshot(
    logs_dir: Path,
    max_age_sec: float = 300.0,
) -> Path | None:
    """Return the newest PNG screenshot in `logs_dir` created within `max_age_sec`."""
    if not logs_dir.is_dir():
        return None
    now_ts = time.time()
    candidates = [
        path
        for path in logs_dir.glob("*.png")
        if path.is_file() and (now_ts - path.stat().st_mtime) <= max_age_sec
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda path: path.stat().st_mtime)


def send_email_notification(
    config: AppConfig,
    subject: str,
    body: str,
    attachment_path: Path | None = None,
) -> bool:
    """Send an email via SMTP_SSL when configured. Never raises on delivery error."""
    if not config.smtp_enabled:
        logger.debug("SMTP notification disabled; skipping email.")
        return False

    if not config.smtp_user or config.smtp_password is None or not config.notify_to:
        logger.warning(
            "SMTP is enabled but `MAJSOUL_SMTP_USER`, `MAJSOUL_SMTP_PASSWORD`, or `MAJSOUL_NOTIFY_TO` is missing."
        )
        return False

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = config.smtp_user
    message["To"] = config.notify_to
    message.set_content(body, subtype="plain", charset="utf-8")

    if attachment_path is not None and attachment_path.is_file():
        message.add_attachment(
            attachment_path.read_bytes(),
            maintype="image",
            subtype="png",
            filename=attachment_path.name,
        )

    try:
        with smtplib.SMTP_SSL(config.smtp_host, config.smtp_port, timeout=20) as server:
            server.login(config.smtp_user, config.smtp_password.get_secret_value())
            server.send_message(message)
        logger.info("Notification email sent to %s: %s", config.notify_to, subject)
        return True
    except Exception as err:
        logger.error("Failed to send notification email: %s", err)
        return False
