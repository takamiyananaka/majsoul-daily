"""OpenCV template matching and Playwright canvas interaction helpers."""

from __future__ import annotations

import base64
import logging
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
from playwright.sync_api import CDPSession, Page
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

logger = logging.getLogger(__name__)


class TemplateNotFoundError(FileNotFoundError):
    """Raised when a required UI template image does not exist."""


@dataclass(frozen=True)
class MatchResult:
    """Represents a template match coordinate on screen."""

    x: int
    y: int
    confidence: float
    template_name: str


def load_image_from_path(image_path: Path) -> np.ndarray:
    """Load an image from disk safely, supporting non-ASCII paths on Windows."""
    if not image_path.is_file():
        raise TemplateNotFoundError(f"Template image not found: {image_path}")
    raw_bytes = np.fromfile(str(image_path), dtype=np.uint8)
    image = cv2.imdecode(raw_bytes, cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError(f"Failed to decode image file: {image_path}")
    return image


def decode_screenshot_bytes(screenshot_bytes: bytes) -> np.ndarray:
    """Decode PNG screenshot bytes into an OpenCV BGR array."""
    buffer = np.frombuffer(screenshot_bytes, dtype=np.uint8)
    image = cv2.imdecode(buffer, cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("Failed to decode screenshot bytes")
    return image


def find_template_in_image(
    screen_bgr: np.ndarray,
    template_bgr: np.ndarray,
    threshold: float,
    template_name: str = "template",
) -> MatchResult | None:
    """Locate a template inside a BGR screen image using normalized correlation."""
    screen_h, screen_w = screen_bgr.shape[:2]
    tmpl_h, tmpl_w = template_bgr.shape[:2]
    if tmpl_h > screen_h or tmpl_w > screen_w:
        raise ValueError(
            f"Template {template_name} ({tmpl_w}x{tmpl_h}) is larger than screen ({screen_w}x{screen_h})"
        )

    result = cv2.matchTemplate(screen_bgr, template_bgr, cv2.TM_CCOEFF_NORMED)
    _, max_val, _, max_loc = cv2.minMaxLoc(result)
    if float(max_val) < threshold:
        return None

    center_x = int(max_loc[0] + tmpl_w // 2)
    center_y = int(max_loc[1] + tmpl_h // 2)
    return MatchResult(
        x=center_x,
        y=center_y,
        confidence=float(max_val),
        template_name=template_name,
    )


def is_screen_black(screen_bgr: np.ndarray, max_mean_luma: float = 5.0) -> bool:
    """Return True if the captured frame is effectively pure black (still loading)."""
    return float(np.mean(screen_bgr)) <= max_mean_luma


def screens_similar(
    screen_a: np.ndarray,
    screen_b: np.ndarray,
    max_mean_abs_diff: float = 1.5,
) -> bool:
    """Return True if two frames are nearly identical (no UI progress)."""
    if screen_a.shape != screen_b.shape:
        return False
    diff = cv2.absdiff(screen_a, screen_b)
    return float(np.mean(diff)) <= max_mean_abs_diff


class ScreenInteractor:
    """Captures Playwright page screenshots and performs vision-guided clicks."""

    def __init__(
        self,
        page: Page,
        templates_dir: Path,
        logs_dir: Path,
        default_threshold: float = 0.82,
        action_delay_sec: float = 1.2,
    ) -> None:
        self._page = page
        self._templates_dir = templates_dir
        self._logs_dir = logs_dir
        self._default_threshold = default_threshold
        self._action_delay_sec = action_delay_sec
        self._cdp_session: CDPSession | None = None

    def _capture_png_bytes(self) -> bytes:
        """Capture PNG bytes, falling back to CDP if Playwright waits on fonts."""
        try:
            return self._page.screenshot(type="png", timeout=8000)
        except PlaywrightTimeoutError as err:
            logger.warning(
                "page.screenshot timed out (%s); falling back to CDP Page.captureScreenshot.",
                err,
            )
            if self._cdp_session is None:
                self._cdp_session = self._page.context.new_cdp_session(self._page)
            result = self._cdp_session.send("Page.captureScreenshot", {"format": "png"})
            return base64.b64decode(result["data"])

    def capture_screen(self) -> np.ndarray:
        """Capture current viewport as an OpenCV BGR image."""
        return decode_screenshot_bytes(self._capture_png_bytes())

    def save_debug_screenshot(self, prefix: str) -> Path:
        """Save current viewport screenshot for troubleshooting."""
        self._logs_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_path = self._logs_dir / f"{prefix}_{timestamp}.png"
        output_path.write_bytes(self._capture_png_bytes())
        logger.info("Saved debug screenshot: %s", output_path)
        return output_path

    def find(
        self,
        template_filename: str,
        threshold: float | None = None,
    ) -> MatchResult | None:
        """Check whether a template exists on the current screen."""
        template_path = self._templates_dir / template_filename
        template_bgr = load_image_from_path(template_path)
        screen_bgr = self.capture_screen()
        effective_threshold = (
            threshold if threshold is not None else self._default_threshold
        )
        return find_template_in_image(
            screen_bgr=screen_bgr,
            template_bgr=template_bgr,
            threshold=effective_threshold,
            template_name=template_filename,
        )

    def has_template_file(self, template_filename: str) -> bool:
        """Return True if the template file exists on disk."""
        return (self._templates_dir / template_filename).is_file()

    def click_point(self, x: int, y: int, delay_after_sec: float | None = None) -> None:
        """Click an explicit viewport coordinate and pause briefly."""
        self._page.mouse.click(x, y)
        time.sleep(
            delay_after_sec if delay_after_sec is not None else self._action_delay_sec
        )

    def scroll_at(
        self,
        x: int,
        y: int,
        delta_y: int,
        delay_after_sec: float = 0.8,
    ) -> None:
        """Move cursor to `(x, y)` and scroll vertically by `delta_y` pixels."""
        self._page.mouse.move(x, y)
        self._page.mouse.wheel(0, delta_y)
        time.sleep(delay_after_sec)

    def click_if_found(
        self,
        template_filename: str,
        threshold: float | None = None,
        delay_after_sec: float | None = None,
    ) -> MatchResult | None:
        """Find a template and click its center if present."""
        match = self.find(template_filename, threshold=threshold)
        if match is None:
            return None
        logger.debug(
            "Clicking %s at (%d, %d) [confidence=%.3f]",
            template_filename,
            match.x,
            match.y,
            match.confidence,
        )
        self._page.mouse.click(match.x, match.y)
        time.sleep(
            delay_after_sec if delay_after_sec is not None else self._action_delay_sec
        )
        return match

    def wait_and_click(
        self,
        template_filename: str,
        timeout_sec: float = 15.0,
        poll_interval_sec: float = 1.0,
        threshold: float | None = None,
    ) -> MatchResult | None:
        """Poll until a template appears and click it, or return None on timeout."""
        deadline = time.monotonic() + timeout_sec
        while time.monotonic() < deadline:
            match = self.click_if_found(template_filename, threshold=threshold)
            if match is not None:
                return match
            time.sleep(poll_interval_sec)
        return None
