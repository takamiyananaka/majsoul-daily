"""Unit tests for optional mail attachment and monthly card claim workflows."""

from __future__ import annotations

from datetime import datetime

import pytest

from majsoul_daily.notifier import build_success_email
from majsoul_daily.vision import MatchResult
from majsoul_daily.workflow import (
    JADE_ICON_TO_PLUS_OFFSET_X,
    DailyRunReport,
    claim_mail_attachments,
    claim_monthly_card,
)


class FakeInteractor:
    """Minimal stand-in for ScreenInteractor used in workflow unit tests."""

    def __init__(
        self,
        templates: set[str],
        present: dict[str, list[bool]],
    ) -> None:
        self.templates = templates
        self.present = {k: list(v) for k, v in present.items()}
        self.clicked: list[str] = []
        self.clicked_points: list[tuple[int, int]] = []

    def has_template_file(self, template_filename: str) -> bool:
        return template_filename in self.templates

    def _consume(self, template_filename: str) -> bool:
        seq = self.present.get(template_filename)
        if not seq:
            return False
        if len(seq) == 1:
            return seq[0]
        return seq.pop(0)

    def find(self, template_filename: str, threshold: float | None = None) -> MatchResult | None:
        if self._consume(template_filename):
            return MatchResult(x=632, y=45, confidence=0.99, template_name=template_filename)
        return None

    def click_point(self, x: int, y: int, delay_after_sec: float | None = None) -> None:
        self.clicked_points.append((x, y))

    def click_if_found(
        self,
        template_filename: str,
        threshold: float | None = None,
        delay_after_sec: float | None = None,
    ) -> MatchResult | None:
        match = self.find(template_filename, threshold=threshold)
        if match is not None:
            self.clicked.append(template_filename)
        return match

    def wait_and_click(
        self,
        template_filename: str,
        timeout_sec: float = 15.0,
        poll_interval_sec: float = 1.0,
        threshold: float | None = None,
    ) -> MatchResult | None:
        return self.click_if_found(template_filename, threshold=threshold)


def test_claim_mail_skips_when_optional_templates_missing() -> None:
    interactor = FakeInteractor(templates=set(), present={})
    assert claim_mail_attachments(interactor) is False  # type: ignore[arg-type]
    assert interactor.clicked == []


def test_claim_mail_success_and_returns_via_mail_back(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("majsoul_daily.workflow.time.sleep", lambda _sec: None)
    interactor = FakeInteractor(
        templates={
            "mail_btn.png",
            "mail_back_btn.png",
            "mail_claim_btn.png",
            "lobby_anchor.png",
        },
        present={
            "mail_btn.png": [True],
            "mail_claim_btn.png": [True],
            "lobby_anchor.png": [False, True],
            "mail_back_btn.png": [True],
        },
    )

    assert claim_mail_attachments(interactor) is True  # type: ignore[arg-type]
    assert interactor.clicked == ["mail_btn.png", "mail_claim_btn.png", "mail_back_btn.png"]


def test_claim_mail_already_claimed_does_not_click_delete(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("majsoul_daily.workflow.time.sleep", lambda _sec: None)
    interactor = FakeInteractor(
        templates={
            "mail_btn.png",
            "mail_back_btn.png",
            "mail_delete_btn.png",
            "lobby_anchor.png",
        },
        present={
            "mail_btn.png": [True],
            "mail_delete_btn.png": [True],
            "lobby_anchor.png": [False, True],
            "mail_back_btn.png": [True],
        },
    )

    assert claim_mail_attachments(interactor) is False  # type: ignore[arg-type]
    assert "mail_delete_btn.png" not in interactor.clicked
    assert interactor.clicked == ["mail_btn.png", "mail_back_btn.png"]


def test_claim_monthly_card_skips_when_claim_template_missing() -> None:
    interactor = FakeInteractor(templates={"jade_icon.png"}, present={"jade_icon.png": [True]})
    assert claim_monthly_card(interactor) is False  # type: ignore[arg-type]
    assert interactor.clicked == []
    assert interactor.clicked_points == []


def test_claim_monthly_card_opens_jade_shop_by_offset_and_claims(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("majsoul_daily.workflow.time.sleep", lambda _sec: None)
    interactor = FakeInteractor(
        templates={"jade_icon.png", "claim_monthly_btn.png", "back_home.png", "lobby_anchor.png"},
        present={
            "claim_monthly_btn.png": [False, True],
            "jade_icon.png": [True],
            "lobby_anchor.png": [False, True],
            "back_home.png": [True],
        },
    )

    assert claim_monthly_card(interactor) is True  # type: ignore[arg-type]
    assert interactor.clicked_points == [(632 + JADE_ICON_TO_PLUS_OFFSET_X, 45)]
    assert interactor.clicked == ["claim_monthly_btn.png", "back_home.png"]


def test_build_success_email_includes_mail_and_monthly_status() -> None:
    report = DailyRunReport(
        logged_in=True,
        popups_closed=2,
        gifts_bought=4,
        revive_claimed=False,
        stopped_reason="insufficient_coin_disabled_button",
        mail_claimed=True,
        monthly_card_claimed=True,
    )
    _subject, body = build_success_email(report, datetime(2026, 12, 12, 12, 0, 0))
    assert "邮箱附件领取: 已领取" in body
    assert "月卡魂玉领取: 已领取" in body
