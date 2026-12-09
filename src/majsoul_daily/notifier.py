"""SMTP email notification helpers for daily run summaries."""

from __future__ import annotations

import logging
import smtplib
from datetime import datetime
from email.message import EmailMessage

from majsoul_daily.config import AppConfig
from majsoul_daily.workflow import DailyRunReport

logger = logging.getLogger(__name__)


def build_success_email(report: DailyRunReport, finished_at: datetime) -> tuple[str, str]:
    """Format subject and body for a successful daily run."""
    revive_text = "已领取" if report.revive_claimed else "未领取（可能今日已领或未达条件）"
    subject = f"[雀魂日常] 执行成功 - 购买 {report.gifts_bought} 个礼物 / 复活币{revive_text}"
    body = (
        f"执行时间: {finished_at:%Y-%m-%d %H:%M:%S}\n"
        f"登录状态: {'正常' if report.logged_in else '未登录'}\n"
        f"清理弹窗数: {report.popups_closed}\n"
        f"购买礼物数量: {report.gifts_bought}\n"
        f"停止购买原因: {report.stopped_reason}\n"
        f"复活币领取: {revive_text}\n"
    )
    return subject, body


def build_failure_email(error: BaseException, failed_at: datetime) -> tuple[str, str]:
    """Format subject and body for a failed daily run."""
    error_type = type(error).__name__
    subject = f"[雀魂日常] 执行失败 - {error_type}"
    body = (
        f"失败时间: {failed_at:%Y-%m-%d %H:%M:%S}\n"
        f"错误类型: {error_type}\n"
        f"失败原因: {error}\n\n"
        "请检查本地 `logs/` 目录下的运行日志与失败截图以排查问题。\n"
    )
    return subject, body


def send_email_notification(config: AppConfig, subject: str, body: str) -> bool:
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

    try:
        with smtplib.SMTP_SSL(config.smtp_host, config.smtp_port, timeout=20) as server:
            server.login(config.smtp_user, config.smtp_password.get_secret_value())
            server.send_message(message)
        logger.info("Notification email sent to %s: %s", config.notify_to, subject)
        return True
    except Exception as err:
        logger.error("Failed to send notification email: %s", err)
        return False
