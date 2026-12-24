"""Playwright persistent browser context management."""

from __future__ import annotations

from datetime import datetime
from types import TracebackType

from playwright.sync_api import BrowserContext, Page, Playwright, sync_playwright

from majsoul_daily.config import AppConfig


class BrowserLaunchError(RuntimeError):
    """Raised when the browser session fails to start or load the game canvas."""


class MajsoulBrowser:
    """Context manager wrapping a persistent Chromium session for Mahjong Soul."""

    def __init__(self, config: AppConfig) -> None:
        self._config = config
        self._playwright: Playwright | None = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None

    def __enter__(self) -> Page:
        self._config.ensure_directories()
        try:
            self._playwright = sync_playwright().start()
            self._context = self._playwright.chromium.launch_persistent_context(
                user_data_dir=str(self._config.user_data_dir),
                headless=self._config.headless,
                viewport={
                    "width": self._config.viewport_width,
                    "height": self._config.viewport_height,
                },
                args=[
                    "--disable-blink-features=AutomationControlled",
                    "--no-sandbox",
                    "--mute-audio",
                    "--use-gl=angle",
                    "--use-angle=swiftshader",
                    "--enable-webgl",
                    "--ignore-gpu-blocklist",
                ],
            )
            self._page = (
                self._context.pages[0]
                if self._context.pages
                else self._context.new_page()
            )
            self._page.goto(
                self._config.server_url,
                wait_until="domcontentloaded",
                timeout=self._config.page_load_timeout_ms,
            )
            self._page.wait_for_selector(
                "canvas",
                state="visible",
                timeout=self._config.page_load_timeout_ms,
            )
            return self._page
        except Exception as err:
            if self._page is not None:
                try:
                    shot_path = (
                        self._config.logs_dir
                        / f"launch_error_{datetime.now():%Y%m%d_%H%M%S}.png"
                    )
                    self._page.screenshot(path=str(shot_path), type="png", timeout=5000)
                except Exception:
                    pass
            self.close()
            raise BrowserLaunchError(
                f"Failed to launch browser or load game canvas at {self._config.server_url} "
                f"({type(err).__name__}: {err})"
            ) from err

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        """Close browser context and Playwright runtime safely."""
        if self._context is not None:
            try:
                self._context.close()
            finally:
                self._context = None
                self._page = None
        if self._playwright is not None:
            try:
                self._playwright.stop()
            finally:
                self._playwright = None
