"""Both Playing XIs from a CREX match page, after the toss (Predict → Team sheet → match link).

The match's "Match info" page (…/cricket-live-score/<match>/match-details) has a block with one button per team.
Before the toss its heading ends in "Squad" (the full squads); after the toss, in "Playing XI". Each player is a
link whose title is his full name. The page is opened the same way as the CREX squad reader (crex_squads.py): a
plain background browser, nothing signed in, nothing sent. Cricinfo match pages refuse automatic reading, so for
them the Team sheet's paste box is used instead.

The names come back as a team sheet ("Team name", players in page order, "Bench", the rest) and go through the
same name matching as a pasted list (xi_reader.py), so unclear names are marked "check" and nothing is swapped
silently.
"""

from __future__ import annotations

import re
import threading
import time
from typing import Any

PAGE = re.compile(r"https://(?:www\.)?crex\.com/cricket-live-score/(?P<slug>[A-Za-z0-9-]{8,200})(?:/[a-z-]*)?/?")
_lock = threading.Lock()
_cache: dict[str, tuple[float, dict[str, Any]]] = {}

# The block's heading, its team buttons, and for the selected team the players in page order with any
# sub-heading (Bench, Substitutes, Impact…) between them.
_READ = """() => {
  const box = document.querySelector('.playingxi');
  if (!box) return null;
  const heading = (box.querySelector('.playingxi-header-title') || {}).textContent || '';
  const buttons = [...box.querySelectorAll('.playingxi-button')].map(b => b.textContent.trim());
  const selected = (box.querySelector('.playingxi-button.selected') || {}).textContent || '';
  const card = box.querySelector('.playingxi-card');
  const lines = [];
  if (card) {
    const walk = node => {
      for (const el of node.children) {
        if (el.matches('a[href*="/player/"]')) {
          const slug = (/\\/player\\/(.+)-[A-Za-z0-9]+\\/?$/.exec(el.getAttribute('href')) || [])[1] || '';
          lines.push({name: (el.getAttribute('title') || '').trim(), slug});
        } else if (!el.children.length) {
          const t = el.textContent.trim();
          if (/bench|substitut|impact|not playing|reserve/i.test(t) && t.length < 40) lines.push({heading: t});
        } else {
          walk(el);
        }
      }
    };
    walk(card);
  }
  return {heading: heading.trim(), buttons, selected: selected.trim(), lines};
}"""


def handles(value: str | None) -> bool:
    return bool(PAGE.fullmatch(str(value or "").strip()))


def page_url(value: str) -> str:
    m = PAGE.fullmatch(str(value or "").strip())
    if not m:
        raise ValueError("Paste a CREX match link (crex.com/cricket-live-score/…). Cricinfo match pages can't be read "
                         "automatically: copy the Playing XI from there into the box above instead.")
    return f"https://crex.com/cricket-live-score/{m['slug']}/match-details"


def _name(line: dict[str, Any]) -> str:
    """The link's title is the full name; the address has it too ("aneurin-donald") if the title is missing."""
    name = " ".join(str(line.get("name") or "").split())
    return name or str(line.get("slug") or "").replace("-", " ").title()


def read(value: str) -> dict[str, Any]:
    """{"confirmed": bool, "heading": str, "teams": [{"code": "PRS", "players": [...], "bench": [...]}], "url": str}"""
    url = page_url(value)
    if not _lock.acquire(timeout=3):
        raise ValueError("Another CREX lookup is running. Try again shortly.")
    try:
        when, result = _cache.get(url, (0.0, None))
        if result and time.monotonic() - when < 120:  # XIs only change once, at the toss: a short cache is enough
            return result
        try:
            from playwright.sync_api import Error, TimeoutError as PlaywrightTimeout, sync_playwright
        except ImportError:
            raise ValueError("Reading CREX needs Playwright. Copy the Playing XI into the box above instead.") from None
        teams: list[dict[str, Any]] = []
        try:
            with sync_playwright() as pw:
                try:
                    browser = pw.chromium.launch()
                except Error:
                    browser = pw.chromium.launch(channel="msedge")
                with browser:
                    page = browser.new_page()
                    page.set_default_timeout(8000)
                    response = page.goto(url, wait_until="domcontentloaded", timeout=20000)
                    if not response or not response.ok:
                        raise ValueError("CREX didn't open that match page. Check the link, or copy the Playing XI into the box.")
                    try:  # CREX draws its page before its scripts are ready: let it settle first (see crex_squads.py)
                        page.wait_for_load_state("networkidle", timeout=8000)
                    except PlaywrightTimeout:
                        pass
                    try:
                        page.locator(".playingxi .playingxi-card a").first.wait_for(timeout=6000)
                    except PlaywrightTimeout:
                        raise ValueError("This CREX page doesn't show the teams' players. Check the link, or copy the "
                                         "XI into the box.") from None
                    first = page.evaluate(_READ)
                    for i, code in enumerate(first["buttons"][:2]):
                        data = first
                        if code != first["selected"]:
                            page.locator(".playingxi-button").nth(i).click()
                            for _ in range(20):  # wait for the other team's list to replace the first one
                                page.wait_for_timeout(150)
                                data = page.evaluate(_READ)
                                if data["selected"] == code and data["lines"] != first["lines"]:
                                    break
                        players, bench, extra = [], [], False
                        for line in data["lines"]:
                            if "heading" in line:
                                extra = True
                                continue
                            (bench if extra else players).append(_name(line))
                        teams.append({"code": code, "players": [n for n in players if n], "bench": [n for n in bench if n]})
                    heading = first["heading"]
        except Error:
            raise ValueError("Could not open CREX. Copy the Playing XI into the box instead.") from None
        if len(teams) != 2 or not all(t["players"] for t in teams):
            raise ValueError("CREX didn't show both teams' players on that page. Copy the XI into the box instead.")
        result = {"confirmed": bool(re.search(r"playing\s*(?:xi|11)", heading, re.I)), "heading": heading,
                  "teams": teams, "url": url}
        if len(_cache) >= 32:
            _cache.pop(next(iter(_cache)))
        _cache[url] = time.monotonic(), result
        return result
    finally:
        _lock.release()


def as_sheet(got: dict[str, Any], names: dict[str, str]) -> str:
    """A team sheet for xi_reader: each team's name as a heading, its players in page order, then the bench.
    names: CREX team code -> the app's team name (unknown codes keep the code, and the name matching decides)."""
    out = []
    for t in got["teams"]:
        out.append(names.get(t["code"].lower(), t["code"]))
        out.extend(t["players"])
        if t["bench"]:
            out.append("Bench")
            out.extend(t["bench"])
    return "\n".join(out)
