"""Read the selected team's roster from the visible CREX series squad page."""
import re
import threading
import time

SERIES = {
    # "ipl": add CREX's IPL 2027 page once it exists (its 2026 page lists last season's squads); until then, paste a link
    "wbbl": "https://crex.com/series/womens-big-bash-league-2026-2KG/team-squad",
}
_lock = threading.Lock()
_cache = {}

# The list of team headings and the displayed player panel are separate. Only
# accept the smallest panel containing the team label and its full player count.
_READ_PANEL = """name => {
  const norm = s => s.trim().toLowerCase();
  const labels = [...document.querySelectorAll('body *')].filter(el =>
    !el.children.length && el.getClientRects().length && norm(el.textContent) === norm(name));
  for (const label of labels) {
    for (let panel = label.parentElement; panel && panel !== document.body; panel = panel.parentElement) {
      if ([...panel.querySelectorAll('h2')].some(h => norm(h.textContent) !== norm(name))) break;
      const lines = panel.innerText.split(/\\n+/).map(s => s.trim()).filter(Boolean);
      if (norm(lines[0] || '') !== norm(name)) continue;
      const count = /^(\\d+) players?$/i.exec(lines[1] || '');
      if (!count) continue;
      const players = new Map();
      for (const a of panel.querySelectorAll('a[href]')) {
        const url = new URL(a.href);
        const match = /^\\/player\\/(.+)-[a-z0-9]+\\/?$/i.exec(url.pathname);
        if (url.origin === location.origin && match) players.set(url.pathname, match[1]);
      }
      if (players.size >= 11 && players.size <= 40 && players.size === Number(count[1])) return [...players.values()];
    }
  }
  return false;
}"""


def _select_format(page, match_format):
    from playwright.sync_api import TimeoutError as PlaywrightTimeout

    tabs = page.locator(".formats-wrap .format:visible")
    if not tabs.count():
        return ""
    pattern = r"^\s*T20I?\s*$" if match_format == "t20" else r"^\s*ODI\s*$"
    wanted = tabs.filter(has_text=re.compile(pattern, re.I))
    if wanted.count() != 1:
        available = ", ".join(label.strip() for label in tabs.all_inner_texts())
        raise ValueError(f"CREX lists {available} for this series. Pick a matching format in Predict.")
    selected = page.locator(".formats-wrap .format.selected:visible").filter(has_text=re.compile(pattern, re.I))
    if not selected.count():
        wanted.click()
        try:
            selected.wait_for(timeout=2500)
        except PlaywrightTimeout:
            # CREX can display its server-rendered tabs before they accept clicks.
            wanted.click()
            selected.wait_for()
    return selected.inner_text().strip()


def squad(team, mode, series_url=None, match_format="t20"):
    url = series_url or SERIES.get(mode, "")
    if not isinstance(url, str) or not re.fullmatch(r"https://crex\.com/series/[A-Za-z0-9-]{2,160}/team-squad", url):
        raise ValueError("Enter the CREX series URL ending in /team-squad.")
    if match_format not in ("odi", "t20"):
        raise ValueError("Choose T20 or ODI in Predict.")
    key = (url, team, match_format)
    if not _lock.acquire(timeout=3):
        raise ValueError("Another CREX lookup is running. Try again shortly.")
    try:
        when, result = _cache.get(key, (0, None))
        if result and time.monotonic() - when < 900:
            return result
        try:
            from playwright.sync_api import sync_playwright, Error, TimeoutError as PlaywrightTimeout
        except ImportError:
            raise ValueError("CREX lookup needs Playwright. Open CREX and use Team sheet to import the list.") from None
        try:
            with sync_playwright() as pw:
                try:
                    browser = pw.chromium.launch()
                except Error:
                    browser = pw.chromium.launch(channel="msedge")
                page = browser.new_page()
                page.set_default_timeout(8000)
                page.goto(url, wait_until="domcontentloaded", timeout=20000)
                # CREX shows its server-rendered page before its scripts are ready, and a click that early does
                # nothing: wait for the page to settle, then click the team (once more if its list didn't appear)
                try:
                    page.wait_for_load_state("networkidle", timeout=8000)
                except PlaywrightTimeout:
                    pass
                label = team.removesuffix(" Women") + " Women" if mode == "wbbl" else team
                page.locator(".team-header-wrapper").first.wait_for()
                selected = _select_format(page, match_format)
                for attempt in range(2):
                    page.get_by_role("heading", name=label, exact=True).first.click()
                    try:
                        names = page.wait_for_function(_READ_PANEL, arg=label, timeout=6000).json_value()
                        break
                    except PlaywrightTimeout:
                        if attempt:
                            raise
                season = page.locator("h1").first.inner_text()
                if selected:
                    season = f"{season} · {selected}"
                browser.close()
        except Error:
            raise ValueError("Could not verify this team's full squad on CREX. Open CREX to check the series and team.") from None
        players = [{"name": slug.replace("-", " ").title(), "withdrawn": False} for slug in names]
        result = {"found": True, "url": url, "title": "CREX", "season": season, "players": players}
        if len(_cache) >= 128:
            _cache.pop(next(iter(_cache)))
        _cache[key] = time.monotonic(), result
        return result
    finally:
        _lock.release()
