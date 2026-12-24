"""Unit tests for configuration loading and OpenCV template matching."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest

from majsoul_daily.config import AppConfig
from majsoul_daily.vision import (
    TemplateNotFoundError,
    decode_screenshot_bytes,
    find_template_in_image,
    is_screen_black,
    load_image_from_path,
    screens_similar,
)
from majsoul_daily.workflow import REQUIRED_TEMPLATES, MissingTemplatesError, run_daily_workflow


def test_app_config_defaults(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAJSOUL_USER_DATA_DIR", str(tmp_path / "profile"))
    monkeypatch.setenv("MAJSOUL_TEMPLATES_DIR", str(tmp_path / "templates"))
    monkeypatch.setenv("MAJSOUL_LOGS_DIR", str(tmp_path / "logs"))

    config = AppConfig(_env_file=None)
    config.ensure_directories()

    assert config.server_url == "https://game.maj-soul.com/1/"
    assert config.viewport_width == 1280
    assert config.viewport_height == 720
    assert config.user_data_dir.is_dir()
    assert config.templates_dir.is_dir()
    assert config.logs_dir.is_dir()


def test_find_template_in_image_matches_center() -> None:
    screen = np.zeros((200, 300, 3), dtype=np.uint8)
    template = np.zeros((30, 40, 3), dtype=np.uint8)
    # Draw a distinct gradient pattern in template so normalized correlation is unambiguous.
    for y in range(30):
        for x in range(40):
            template[y, x] = (x * 5, y * 7, 200)
    screen[50:80, 120:160] = template

    match = find_template_in_image(
        screen_bgr=screen,
        template_bgr=template,
        threshold=0.95,
        template_name="test_btn.png",
    )

    assert match is not None
    assert match.x == 140
    assert match.y == 65
    assert match.confidence >= 0.99


def test_find_template_in_image_returns_none_when_below_threshold() -> None:
    screen = np.zeros((100, 100, 3), dtype=np.uint8)
    template = np.full((20, 20, 3), 255, dtype=np.uint8)
    template[0:10, 0:10] = 0

    match = find_template_in_image(
        screen_bgr=screen,
        template_bgr=template,
        threshold=0.9,
        template_name="missing.png",
    )

    assert match is None


def test_decode_and_load_image_roundtrip(tmp_path: Path) -> None:
    img = np.zeros((24, 32, 3), dtype=np.uint8)
    img[4:20, 6:26] = (40, 180, 220)
    ok, encoded = cv2.imencode(".png", img)
    assert ok

    decoded = decode_screenshot_bytes(encoded.tobytes())
    assert decoded.shape == (24, 32, 3)

    img_path = tmp_path / "中文模板.png"
    img_path.write_bytes(encoded.tobytes())
    loaded = load_image_from_path(img_path)
    assert loaded.shape == (24, 32, 3)


def test_load_image_missing_raises(tmp_path: Path) -> None:
    with pytest.raises(TemplateNotFoundError):
        load_image_from_path(tmp_path / "does_not_exist.png")


def test_run_daily_workflow_fails_fast_when_templates_missing(tmp_path: Path) -> None:
    config = AppConfig(
        _env_file=None,
        templates_dir=tmp_path / "templates",
        logs_dir=tmp_path / "logs",
        user_data_dir=tmp_path / "profile",
    )
    config.ensure_directories()

    class DummyPage:
        pass

    with pytest.raises(MissingTemplatesError) as exc_info:
        run_daily_workflow(DummyPage(), config)  # type: ignore[arg-type]

    for required_name in REQUIRED_TEMPLATES:
        assert required_name in str(exc_info.value)


def test_is_screen_black_and_screens_similar() -> None:
    black = np.zeros((50, 50, 3), dtype=np.uint8)
    bright = np.full((50, 50, 3), 120, dtype=np.uint8)

    assert is_screen_black(black) is True
    assert is_screen_black(bright) is False
    assert screens_similar(black, black.copy()) is True
    assert screens_similar(black, bright) is False


def test_screen_interactor_falls_back_to_cdp_on_screenshot_timeout(tmp_path: Path) -> None:
    import base64
    from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
    from majsoul_daily.vision import ScreenInteractor

    img = np.full((20, 30, 3), 99, dtype=np.uint8)
    ok, encoded = cv2.imencode(".png", img)
    assert ok
    b64_png = base64.b64encode(encoded.tobytes()).decode("ascii")

    class DummyCDP:
        def send(self, method: str, params: dict[str, str]) -> dict[str, str]:
            assert method == "Page.captureScreenshot"
            return {"data": b64_png}

    class DummyContext:
        def new_cdp_session(self, page: object) -> DummyCDP:
            return DummyCDP()

    class DummyPage:
        context = DummyContext()

        def screenshot(self, **kwargs: object) -> bytes:
            raise PlaywrightTimeoutError("waiting for fonts to load...")

    interactor = ScreenInteractor(
        page=DummyPage(),  # type: ignore[arg-type]
        templates_dir=tmp_path,
        logs_dir=tmp_path,
    )
    frame = interactor.capture_screen()
    assert frame.shape == (20, 30, 3)
