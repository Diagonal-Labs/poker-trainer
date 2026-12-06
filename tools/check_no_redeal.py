"""Browser check: acting first (UTG) must not replay the deal animation.

Needs Playwright and Chrome, which are not project dependencies, so this is not part of `make check`.
Start the server (`make dev`), then run: python tools/check_no_redeal.py [url]
"""

from __future__ import annotations

import json
import sys

from playwright.sync_api import sync_playwright  # pyright: ignore[reportMissingImports]

URL = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000/"
PLAYERS = [{"name": "A", "style": "nit"}] * 5
# Seed 11 with the button on seat 3 puts the human first to act, with no bot action before them.
STATE = {
    "session": {
        "seed": 11,
        "handNumber": 0,
        "button": 3,
        "stacks": {str(i): 200 for i in range(6)},
        "players": PLAYERS,
        "pending": PLAYERS,
        "hands": 0,
        "net": 0,
    },
    "actions": [],
    "reasons": {},
}


def main() -> int:
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        page = browser.new_page()
        seed = json.dumps(json.dumps(STATE))
        page.add_init_script(
            "if(!sessionStorage.getItem('seeded')){"
            f"localStorage.setItem('pokersim',{seed});sessionStorage.setItem('seeded','1')}}"
        )
        page.goto(URL)
        page.wait_for_function("view && view.waitingFor === view.hero", timeout=20000)
        page.wait_for_timeout(1500)
        assert page.evaluate("actions.length") == 0, "the human should act first in this setup"
        page.locator("#actions button", has_text="Raise").first.click()
        redealt = False
        for _ in range(60):
            redealt = redealt or page.evaluate("display && display.status") == "Dealing..."
            page.wait_for_timeout(50)
        browser.close()
    print("FAIL: the cards were dealt again after the raise" if redealt else "ok: no re-deal")
    return 1 if redealt else 0


if __name__ == "__main__":
    sys.exit(main())
