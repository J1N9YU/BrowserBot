#!/usr/bin/env python3
"""
BrowserBot — Controlled Browser with User Interaction Logging

Opens Chromium in headed mode and logs every user interaction:
clicks, dropdown selections, text input, form submissions, navigation.
Logs are saved as timestamped JSONL files for later analysis/replay.

Usage:
    python3 controlled_browser.py                    # defaults
    python3 controlled_browser.py --url https://example.com
    python3 controlled_browser.py --log-dir ./logs --headless
"""

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright


# ── Event injection script ───────────────────────────────────────────────
# This JavaScript runs on every page load before any page scripts.
# It attaches listeners to the document to capture user interactions
# and forwards them to the Python side via window.logUserEvent().

INJECTION_SCRIPT = """
() => {
    // Avoid double-injection
    if (window.__browserBotInjected) return;
    window.__browserBotInjected = true;

    const seen = new WeakSet();

    function makeEventPayload(event, extra = {}) {
        const el = event.target;
        const rect = el?.getBoundingClientRect?.();
        return {
            type: event.type,
            timestamp: Date.now(),
            tag: el?.tagName?.toLowerCase() || null,
            id: el?.id || null,
            classes: Array.from(el?.classList || []),
            text: (el?.textContent || '').trim().slice(0, 200),
            value: el?.value !== undefined ? String(el.value).slice(0, 500) : null,
            name: el?.getAttribute?.('name') || null,
            href: el?.getAttribute?.('href') || null,
            placeholder: el?.getAttribute?.('placeholder') || null,
            selector: buildSelector(el),
            coords: event.type === 'click' ? { x: event.clientX, y: event.clientY } : null,
            pageUrl: document.location.href,
            pageTitle: document.title,
            ...extra,
        };
    }

    function buildSelector(el) {
        if (!el || el === document) return 'document';
        if (el.id) return '#' + el.id;
        let path = [];
        let current = el;
        while (current && current !== document.body && current !== document) {
            let selector = current.tagName.toLowerCase();
            if (current.id) {
                selector = '#' + current.id;
                path.unshift(selector);
                break;
            }
            if (current.className && typeof current.className === 'string') {
                const cls = current.className.trim().split(/\\s+/).slice(0, 2).join('.');
                if (cls) selector += '.' + cls;
            }
            const parent = current.parentElement;
            if (parent) {
                const siblings = Array.from(parent.children).filter(
                    s => s.tagName === current.tagName
                );
                if (siblings.length > 1) {
                    const idx = siblings.indexOf(current) + 1;
                    selector += `:nth-of-type(${idx})`;
                }
            }
            path.unshift(selector);
            current = current.parentElement;
        }
        return path.join(' > ');
    }

    function sendEvent(event, extra) {
        try {
            const payload = makeEventPayload(event, extra);
            // Throttle scroll events
            if (event.type === 'scroll') return;
            window.logUserEvent(payload);
        } catch (e) {
            // Silently fail — don't break user browsing
        }
    }

    // --- Click events (capture phase to get them before propagation) ---
    document.addEventListener('click', (e) => sendEvent(e), true);

    // --- Input/change events ---
    document.addEventListener('input', (e) => {
        if (['INPUT', 'TEXTAREA', 'SELECT'].includes(e.target?.tagName)) {
            sendEvent(e);
        }
    }, true);

    document.addEventListener('change', (e) => {
        if (['SELECT', 'INPUT'].includes(e.target?.tagName)) {
            sendEvent(e);
        }
    }, true);

    // --- Form submissions ---
    document.addEventListener('submit', (e) => {
        const form = e.target;
        const formData = {};
        if (form?.elements) {
            for (const el of form.elements) {
                if (el.name) formData[el.name] = el.value;
            }
        }
        sendEvent(e, { formData });
    }, true);

    // --- Context menu (right-click) ---
    document.addEventListener('contextmenu', (e) => sendEvent(e), true);

    console.log('[BrowserBot] Event listeners installed');
}
"""


# ── Logger ────────────────────────────────────────────────────────────────

class InteractionLogger:
    """Receives events from the browser and writes them to a JSONL log file."""

    def __init__(self, log_dir: str = "logs"):
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        self.log_path = self.log_dir / f"session_{timestamp}.jsonl"
        self.session_start = time.time()
        self.event_count = 0

        # Write session header
        with open(self.log_path, "w") as f:
            header = {
                "type": "_session_start",
                "timestamp": timestamp,
                "timestamp_unix": self.session_start,
            }
            f.write(json.dumps(header) + "\n")

        print(f"[BrowserBot] Logging to {self.log_path}")

    def log_event(self, event_data: dict):
        """Callback exposed to the browser — called for every user interaction."""
        self.event_count += 1
        event_data["_logged_at"] = time.time()
        event_data["_offset"] = round(event_data["_logged_at"] - self.session_start, 3)

        with open(self.log_path, "a") as f:
            f.write(json.dumps(event_data, default=str) + "\n")

        # Print a condensed summary to console
        etype = event_data.get("type", "?")
        tag = event_data.get("tag", "?")
        text = (event_data.get("text") or "")[:60]
        value = (event_data.get("value") or "")[:40]
        coords = event_data.get("coords")

        summary = f"  [{event_data['_offset']:>8.1f}s] {etype:>12}"
        if etype == "click":
            summary += f"  <{tag}>  {coords and f'({coords["x"]}, {coords["y"]})' or ''}  \"{text}\""
        elif etype == "change":
            summary += f"  <{tag}>  value=\"{value}\""
        elif etype == "input":
            summary += f"  <{tag}>  \"{value}\""
        elif etype == "submit":
            summary += f"  <form>"
        else:
            summary += f"  <{tag}>"
        print(summary)

    def close(self):
        """Write session end marker and summary."""
        elapsed = time.time() - self.session_start
        footer = {
            "type": "_session_end",
            "timestamp_unix": time.time(),
            "duration_seconds": round(elapsed, 2),
            "total_events": self.event_count,
        }
        with open(self.log_path, "a") as f:
            f.write(json.dumps(footer) + "\n")
        print(f"\n[BrowserBot] Session ended — {self.event_count} events logged")
        print(f"[BrowserBot] Log file: {self.log_path}")


# ── Browser Controller ───────────────────────────────────────────────────

class ControlledBrowser:
    """Opens a headed Chromium window, injects event listeners, and logs
    all user interactions until the browser is closed."""

    def __init__(self, url: str = "about:blank", log_dir: str = "logs",
                 headless: bool = False, width: int = 1280, height: int = 720,
                 user_data_dir: str | None = None):
        self.start_url = url
        self.logger = InteractionLogger(log_dir)
        self.headless = headless
        self.viewport = {"width": width, "height": height}
        self.user_data_dir = user_data_dir
        self._playwright = None
        self._browser = None
        self._page = None

    def start(self):
        """Launch the browser, inject listeners, and block until user exits."""
        self._playwright = sync_playwright().start()

        # Launch options
        launch_opts = {
            "headless": self.headless,
            "args": [
                "--no-sandbox",
                "--disable-blink-features=AutomationControlled",
                f"--window-size={self.viewport['width']},{self.viewport['height']}",
            ],
        }

        if self.user_data_dir:
            launch_opts["user_data_dir"] = self.user_data_dir

        self._browser = self._playwright.chromium.launch_persistent_context(
            **launch_opts
        )

        # --- Create or reuse a single page ---
        pages = self._browser.pages
        self._page = pages[0] if pages else self._browser.new_page()
        self._page.set_viewport_size(self._page.viewport_size or self.viewport)

        # --- Expose the Python logging function to the browser JS ---
        self._browser.expose_function(
            "logUserEvent", self.logger.log_event
        )

        # --- Inject event listeners on every page load ---
        self._browser.add_init_script(INJECTION_SCRIPT)

        # --- Navigation monitoring ---
        def on_navigation(frame):
            if frame == self._page.main_frame:
                nav_event = {
                    "type": "navigation",
                    "url": frame.url,
                    "pageUrl": frame.url,
                    "pageTitle": self._page.title(),
                }
                self.logger.log_event(nav_event)

        self._browser.on("frame_navigated", on_navigation)

        # --- New page / popup handling ---
        def on_page(page):
            page.set_viewport_size(self.viewport)

        self._browser.on("page", on_page)

        # --- Navigate to start URL ---
        if self.start_url != "about:blank":
            self._page.goto(self.start_url)

        print(f"\n[BrowserBot] Browser opened → {self.start_url}")
        print("[BrowserBot] All your interactions are being logged.")
        print("[BrowserBot] Close the browser window to stop.\n")

        # --- Block until browser closes ---
        self._page.wait_for_event("close", timeout=0)

    def stop(self):
        """Clean shutdown."""
        try:
            if self._browser:
                self._browser.close()
            if self._playwright:
                self._playwright.stop()
        except Exception:
            pass
        self.logger.close()


# ── CLI ───────────────────────────────────────────────────────────────────

def parse_args():
    parser = argparse.ArgumentParser(
        description="BrowserBot — Controlled browser with interaction logging"
    )
    parser.add_argument(
        "--url", default="about:blank",
        help="Starting URL (default: about:blank)"
    )
    parser.add_argument(
        "--log-dir", default="logs",
        help="Directory for log files (default: logs/)"
    )
    parser.add_argument(
        "--headless", action="store_true",
        help="Run without visible window (for testing)"
    )
    parser.add_argument(
        "--width", type=int, default=1280,
        help="Browser window width (default: 1280)"
    )
    parser.add_argument(
        "--height", type=int, default=720,
        help="Browser window height (default: 720)"
    )
    parser.add_argument(
        "--user-data-dir",
        help="Chrome user data directory (persists cookies/sessions)"
    )
    return parser.parse_args()


def main():
    args = parse_args()

    bot = ControlledBrowser(
        url=args.url,
        log_dir=args.log_dir,
        headless=args.headless,
        width=args.width,
        height=args.height,
        user_data_dir=args.user_data_dir,
    )

    try:
        bot.start()
    except KeyboardInterrupt:
        print("\n[BrowserBot] Interrupted by user.")
    finally:
        bot.stop()


if __name__ == "__main__":
    main()
