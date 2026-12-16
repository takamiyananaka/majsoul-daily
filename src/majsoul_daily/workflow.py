"""Core daily automation workflow for Mahjong Soul."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass

from playwright.sync_api import Page

from majsoul_daily.config import AppConfig
from majsoul_daily.vision import ScreenInteractor, is_screen_black, screens_similar

logger = logging.getLogger(__name__)


class WorkflowError(RuntimeError):
    """Base error for daily workflow execution failures."""


class LoginRequiredError(WorkflowError):
    """Raised when the browser session is not logged in and manual login is needed."""


class MaintenanceError(WorkflowError):
    """Raised when the game server is currently under maintenance."""


class MissingTemplatesError(WorkflowError):
    """Raised when required UI template screenshots are missing."""


REQUIRED_TEMPLATES: tuple[str, ...] = (
    "lobby_anchor.png",
    "shop_btn.png",
    "buy_btn.png",
    "buy_confirm.png",
    "insufficient_coin.png",
    "close_popup.png",
    "back_home.png",
    "activity_btn.png",
    "revive_coin_btn.png",
    "claim_revive_btn.png",
)

OPTIONAL_MAIL_TEMPLATES: tuple[str, ...] = (
    "mail_btn.png",
    "mail_back_btn.png",
)

OPTIONAL_MONTHLY_CARD_TEMPLATES: tuple[str, ...] = (
    "jade_icon.png",
    "claim_monthly_btn.png",
)

# Offset from the center of the blue jade icon to its '+' button at 1280x720.
JADE_ICON_TO_PLUS_OFFSET_X = 128


@dataclass(frozen=True)
class DailyRunReport:
    """Summary of one daily automation run."""

    logged_in: bool
    popups_closed: int
    gifts_bought: int
    revive_claimed: bool
    stopped_reason: str
    mail_claimed: bool = False
    monthly_card_claimed: bool = False


def validate_required_templates(interactor: ScreenInteractor) -> list[str]:
    """Return a list of missing required template filenames."""
    return [
        name for name in REQUIRED_TEMPLATES if not interactor.has_template_file(name)
    ]


def _try_auto_login(
    page: Page,
    interactor: ScreenInteractor,
    config: AppConfig,
) -> bool:
    """Attempt credential login if configured and login templates exist."""
    if not config.email or config.password is None:
        return False

    needed = ("email_input.png", "password_input.png", "login_btn.png")
    if not all(interactor.has_template_file(name) for name in needed):
        return False

    email_match = interactor.click_if_found("email_input.png")
    if email_match is None:
        return False
    page.keyboard.type(config.email, delay=40)

    pwd_match = interactor.click_if_found("password_input.png")
    if pwd_match is None:
        return False
    page.keyboard.type(config.password.get_secret_value(), delay=40)

    if interactor.click_if_found("login_btn.png", delay_after_sec=6.0) is None:
        return False
    return True


def _wait_for_game_render(interactor: ScreenInteractor, timeout_sec: float) -> None:
    """Wait until Unity WebGL finishes black-screen initialization."""
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        screen = interactor.capture_screen()
        if not is_screen_black(screen):
            logger.info("Game canvas rendered non-black frame.")
            return
        time.sleep(2.0)
    interactor.save_debug_screenshot("black_screen_timeout")
    raise WorkflowError(
        f"Game remained on black loading screen for {timeout_sec:.0f}s."
    )


def ensure_lobby_ready(
    page: Page,
    interactor: ScreenInteractor,
    config: AppConfig,
) -> int:
    """Wait for lobby, optionally log in, and close initial popups."""
    logger.info(
        "Waiting for Unity WebGL initialization (timeout=%.0fs)...",
        config.game_ready_timeout_sec,
    )
    _wait_for_game_render(interactor, config.game_ready_timeout_sec)

    deadline = time.monotonic() + config.game_ready_timeout_sec
    login_attempted = False
    while time.monotonic() < deadline:
        if interactor.find("lobby_anchor.png") is not None:
            break
        if interactor.has_template_file("maintenance_ok.png") and interactor.find("maintenance_ok.png", threshold=0.90) is not None:
            interactor.save_debug_screenshot("server_maintenance")
            raise MaintenanceError(
                "Game server is currently under maintenance (maintenance dialog detected)."
            )
        if interactor.has_template_file("confirm_dialog.png") and interactor.click_if_found("confirm_dialog.png"):
            logger.info("Dismissed network/system confirm dialog.")
            continue
        if (
            not login_attempted
            and interactor.has_template_file("login_btn.png")
            and interactor.find("login_btn.png") is not None
        ):
            logger.info("Login screen detected, attempting login...")
            login_attempted = True
            if not _try_auto_login(page, interactor, config):
                # Browser profile may already have remembered credentials; click login button once.
                interactor.click_if_found("login_btn.png", delay_after_sec=6.0)
            continue
        if interactor.find("close_popup.png") is not None:
            break
        if interactor.has_template_file("claim_daily.png") and interactor.find("claim_daily.png"):
            break
        time.sleep(2.5)

    popups_closed = 0
    for _ in range(config.max_popup_closes):
        if interactor.find("lobby_anchor.png") is not None:
            break
        if interactor.click_if_found("close_popup.png") is not None:
            popups_closed += 1
            continue
        if interactor.has_template_file("claim_daily.png") and interactor.click_if_found("claim_daily.png"):
            popups_closed += 1
            continue
        time.sleep(2.0)

    if interactor.find("lobby_anchor.png") is None:
        interactor.save_debug_screenshot("lobby_not_found")
        raise LoginRequiredError(
            "Could not reach game lobby. Please verify login state or network status."
        )

    logger.info("Lobby ready (popups closed: %d).", popups_closed)
    return popups_closed


def _return_to_lobby(interactor: ScreenInteractor, max_steps: int = 4) -> bool:
    """Try closing overlays or navigating back until the lobby anchor is visible."""
    for _ in range(max_steps):
        if interactor.find("lobby_anchor.png") is not None:
            return True
        if interactor.has_template_file("mail_back_btn.png") and interactor.click_if_found(
            "mail_back_btn.png"
        ):
            continue
        if interactor.has_template_file("confirm_dialog.png") and interactor.click_if_found(
            "confirm_dialog.png"
        ):
            continue
        if interactor.has_template_file("close_popup.png") and interactor.click_if_found(
            "close_popup.png"
        ):
            continue
        if interactor.has_template_file("back_home.png") and interactor.click_if_found(
            "back_home.png"
        ):
            continue
        time.sleep(0.5)
    return interactor.find("lobby_anchor.png") is not None


def claim_mail_attachments(interactor: ScreenInteractor) -> bool:
    """Open mailbox, claim available attachments without deleting mail, and return to lobby."""
    missing = [
        name for name in OPTIONAL_MAIL_TEMPLATES if not interactor.has_template_file(name)
    ]
    if missing:
        logger.info(
            "Skipping mail attachment claim (missing optional templates: %s).",
            ", ".join(missing),
        )
        return False

    if interactor.wait_and_click("mail_btn.png", timeout_sec=6.0) is None:
        logger.info("Mail button not found on lobby screen; skipping mail claim.")
        return False

    claimed = False
    claim_templates = [
        name
        for name in ("mail_claim_all_btn.png", "mail_claim_btn.png")
        if interactor.has_template_file(name)
    ]
    if claim_templates:
        for tmpl_name in claim_templates:
            if interactor.wait_and_click(tmpl_name, timeout_sec=3.0) is not None:
                claimed = True
                time.sleep(2.0)
                logger.info("Mail attachments claimed successfully via %s.", tmpl_name)
                break
        if not claimed:
            if (
                interactor.has_template_file("mail_delete_btn.png")
                and interactor.find("mail_delete_btn.png") is not None
            ):
                logger.info("Opened mail is already claimed (delete button shown; not deleting).")
            else:
                logger.info("No claimable mail attachments found.")
    else:
        if (
            interactor.has_template_file("mail_delete_btn.png")
            and interactor.find("mail_delete_btn.png") is not None
        ):
            logger.info(
                "Opened mail is already claimed (delete button shown). "
                "Add `mail_claim_btn.png` when an unclaimed mail arrives to enable auto-claim."
            )
        else:
            logger.info(
                "Mail claim template (`mail_claim_btn.png`) not configured yet; skipping click."
            )

    if not _return_to_lobby(interactor):
        logger.warning("Could not confirm return to lobby after mail step.")
    return claimed


def claim_monthly_card(interactor: ScreenInteractor) -> bool:
    """Claim daily monthly-card jade when subscribed. Never clicks purchase price buttons."""
    if not interactor.has_template_file("claim_monthly_btn.png"):
        logger.info(
            "Skipping monthly card claim (`claim_monthly_btn.png` not configured; "
            "capture it while subscribed so purchase price buttons are never clicked)."
        )
        return False

    # Case 1: monthly card daily reward button is directly visible on lobby/popup.
    if interactor.click_if_found("claim_monthly_btn.png", delay_after_sec=2.0) is not None:
        logger.info("Monthly card jade claimed from lobby popup.")
        _return_to_lobby(interactor)
        return True

    # Case 2: open Jade Shop via blue jade icon '+' offset.
    if not interactor.has_template_file("jade_icon.png"):
        logger.info("Skipping jade shop check (missing optional template: jade_icon.png).")
        return False

    jade_match = interactor.find("jade_icon.png")
    if jade_match is None:
        logger.info("Jade icon not found on lobby screen; skipping monthly card claim.")
        return False

    interactor.click_point(jade_match.x + JADE_ICON_TO_PLUS_OFFSET_X, jade_match.y, delay_after_sec=1.8)
    claimed = interactor.wait_and_click("claim_monthly_btn.png", timeout_sec=4.0) is not None
    if claimed:
        time.sleep(2.0)
        logger.info("Monthly card jade claimed successfully from jade shop.")
    else:
        logger.info("Monthly card jade not available (already claimed or not subscribed).")

    if not _return_to_lobby(interactor):
        logger.warning("Could not confirm return to lobby after monthly card step.")
    return claimed


def _is_purchase_affordable(interactor: ScreenInteractor) -> bool:
    """Distinguish gold 'Buy' button from grey disabled 'Buy' button."""
    gold_match = interactor.find("buy_confirm.png", threshold=0.75)
    grey_match = interactor.find("insufficient_coin.png", threshold=0.75)
    if gold_match is None:
        return False
    if grey_match is not None and grey_match.confidence > gold_match.confidence:
        return False
    return True


def buy_gifts_until_broke(
    interactor: ScreenInteractor,
    config: AppConfig,
) -> tuple[int, str]:
    """Open shop/sundries and keep buying gifts until coins are insufficient."""
    if interactor.wait_and_click("shop_btn.png", timeout_sec=10.0) is None:
        interactor.save_debug_screenshot("shop_btn_missing")
        raise WorkflowError("Failed to find shop button on lobby screen.")

    if interactor.has_template_file("sundries_tab.png"):
        interactor.wait_and_click("sundries_tab.png", timeout_sec=4.0)

    gifts_bought = 0
    stagnant_rounds = 0
    stopped_reason = "max_attempts_reached"

    for attempt in range(1, config.max_buy_attempts + 1):
        before_screen = interactor.capture_screen()

        if interactor.wait_and_click("buy_btn.png", timeout_sec=5.0) is None:
            stopped_reason = "no_affordable_gift_button"
            break

        if not _is_purchase_affordable(interactor):
            stopped_reason = "insufficient_coin_disabled_button"
            interactor.click_if_found("close_popup.png")
            break

        if interactor.click_if_found("buy_confirm.png", delay_after_sec=3.2) is None:
            stopped_reason = "buy_confirm_disappeared"
            interactor.click_if_found("close_popup.png")
            break

        after_screen = interactor.capture_screen()
        if screens_similar(before_screen, after_screen):
            stagnant_rounds += 1
            logger.warning(
                "No UI change detected after purchase attempt #%d (stagnant=%d).",
                attempt,
                stagnant_rounds,
            )
            if stagnant_rounds >= 2:
                stopped_reason = "ui_stagnant_assumed_unaffordable"
                break
        else:
            stagnant_rounds = 0
            gifts_bought += 1
            logger.info("Bought gift #%d (attempt %d).", gifts_bought, attempt)

    if not _return_to_lobby(interactor):
        interactor.save_debug_screenshot("back_home_missing")
        raise WorkflowError("Failed to return to lobby from shop.")

    logger.info("Finished gift purchases: bought=%d, reason=%s", gifts_bought, stopped_reason)
    return gifts_bought, stopped_reason


def claim_revive_coin(interactor: ScreenInteractor) -> bool:
    """Open Activity -> Revive Coin tab and claim daily revive coins if available."""
    if interactor.wait_and_click("activity_btn.png", timeout_sec=10.0) is None:
        interactor.save_debug_screenshot("activity_btn_missing")
        raise WorkflowError("Failed to find Activity button on lobby screen.")

    revive_clicked = interactor.wait_and_click("revive_coin_btn.png", timeout_sec=4.0)
    if revive_clicked is None:
        for _ in range(4):
            interactor.scroll_at(210, 400, 320, delay_after_sec=0.8)
            revive_clicked = interactor.click_if_found("revive_coin_btn.png")
            if revive_clicked is not None:
                break

    if revive_clicked is None:
        interactor.save_debug_screenshot("revive_tab_missing")
        raise WorkflowError("Failed to find Revive Coin tab in Activity menu.")

    if interactor.wait_and_click("claim_revive_btn.png", timeout_sec=5.0) is None:
        logger.info("Claim revive button not available (already claimed today or above coin threshold).")
        interactor.save_debug_screenshot("revive_not_available")
        return False

    time.sleep(2.5)
    logger.info("Revive coin claimed successfully.")
    return True


def run_daily_workflow(page: Page, config: AppConfig) -> DailyRunReport:
    """Execute the full daily routine: login -> claims -> buy gifts -> revive -> exit."""
    interactor = ScreenInteractor(
        page=page,
        templates_dir=config.templates_dir,
        logs_dir=config.logs_dir,
        default_threshold=config.match_threshold,
        action_delay_sec=config.action_delay_sec,
    )
    missing = validate_required_templates(interactor)
    if missing:
        raise MissingTemplatesError(
            "Missing required UI templates in "
            f"`{config.templates_dir}`: {', '.join(missing)}. "
            "Run `--mode capture --headed` to capture and crop these UI elements first."
        )

    popups_closed = ensure_lobby_ready(page, interactor, config)
    mail_claimed = claim_mail_attachments(interactor)
    monthly_card_claimed = claim_monthly_card(interactor)
    gifts_bought, stopped_reason = buy_gifts_until_broke(interactor, config)
    revive_claimed = claim_revive_coin(interactor)
    time.sleep(2.0)

    return DailyRunReport(
        logged_in=True,
        popups_closed=popups_closed,
        gifts_bought=gifts_bought,
        revive_claimed=revive_claimed,
        stopped_reason=stopped_reason,
        mail_claimed=mail_claimed,
        monthly_card_claimed=monthly_card_claimed,
    )
