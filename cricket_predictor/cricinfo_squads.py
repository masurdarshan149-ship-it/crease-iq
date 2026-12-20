"""Read only Cricinfo series squad pages and their published player lists."""

import re
import unicodedata
from urllib.parse import urljoin, urlsplit

HOSTS = {"espncricinfo.com", "www.espncricinfo.com", "cricinfo.com", "www.cricinfo.com"}
SLUG = r"[a-z0-9][a-z0-9-]{0,159}"
PATH = re.compile(rf"/series/(?P<series>{SLUG}-\d{{1,12}})/(?:squads|{SLUG}-\d{{1,12}}/series-squads)/?")
TEAM_ALIASES = {
    "royal challengers bangalore": "royal challengers bengaluru",
    "united states of america": "usa",
    "united states": "usa",
}

_READ_PAGE = """() => {
  const title = document.querySelector('h1');
  const choices = [...document.querySelectorAll('a[href$="/series-squads"]')]
    .map(a => [a.getAttribute('href'), a.textContent.trim()]);
  const playerId = a => /^\\/cricketers\\/.+-(\\d+)\\/?$/.exec(a.pathname)?.[1];
  const links = node => [...node.querySelectorAll('a[href*="/cricketers/"]')].filter(a =>
    a.origin === location.origin && playerId(a) && a.textContent.trim());
  for (let panel = title?.parentElement; panel && panel !== document.body; panel = panel.parentElement) {
    const team = panel.querySelector('a[href^="/team/"]');
    const players = links(panel);
    if (!team || !players.length) continue;
    return {title: title.textContent.trim(), team: team.pathname, choices, players: players.map(a => {
      let withdrawn = false;
      for (let row = a.parentElement; row && row !== panel; row = row.parentElement) {
        if (links(row).some(link => playerId(link) !== playerId(a))) break;
        const marker = [...row.querySelectorAll('span, div, p')].some(node =>
          node.textContent.trim().toLowerCase() === 'withdrawn' && !a.contains(node));
        if (marker) { withdrawn = true; break; }
      }
      return [playerId(a), a.textContent.trim(), withdrawn];
    })};
  }
  return {choices};
}"""


def _address(value):
    value = str(value or "").strip()
    return urlsplit(value if "://" in value else f"https://{value}")


def handles(value):
    return _address(value).hostname in HOSTS


def _squad_url(value):
    address = _address(value)
    match = PATH.fullmatch(address.path)
    if address.scheme != "https" or address.netloc.lower() not in HOSTS or not match:
        raise ValueError("Paste a Cricinfo series Squads page or a specific team squad page.")
    path = address.path.rstrip("/")
    return f"https://{address.netloc.lower()}{path}", match["series"], path.endswith("/squads")


def _team_key(value):
    value = unicodedata.normalize("NFKD", value).casefold()
    name = " ".join(re.findall(r"[a-z0-9]+", value))
    return TEAM_ALIASES.get(name, name)


def _result(url, series, directory, team, data):
    if directory:
        choices = {}
        for href, label in data["choices"]:
            if not label or label.casefold() == "squad":
                continue
            try:
                link, link_series, is_directory = _squad_url(urljoin(url, href))
            except ValueError:
                continue
            if link_series == series and not is_directory:
                choices[link] = label
        if choices:
            return {"choices": [{"url": link, "label": label} for link, label in choices.items()]}
        raise ValueError("No squad links were found. Open Cricinfo and copy the link for a specific squad.")

    source_team = re.fullmatch(rf"/team/({SLUG})-\d+/?", data.get("team", ""))
    if not source_team:
        raise ValueError("Cricinfo did not show a readable team roster on this page.")
    if _team_key(source_team[1]) != _team_key(team):
        raise ValueError(f"This page is for a different team. Choose the squad for {team}.")

    players = {}
    for player_id, name, withdrawn in data.get("players", []):
        name = " ".join(name.split())
        keeper = "†" in name
        name = name.replace("†", "").strip()
        if name and len(name) <= 100:
            old = players.get(player_id)
            players[player_id] = {"name": name, "withdrawn": withdrawn or bool(old and old["withdrawn"]),
                                  "cricinfo_id": str(player_id), "keeper": keeper or bool(old and old["keeper"])}
    if not 5 <= len(players) <= 60:
        raise ValueError("Cricinfo did not show a readable team roster on this page.")
    return {"found": True, "url": url, "title": "Cricinfo", "season": data["title"], "players": list(players.values())}


def squad(team, value):
    url, series, directory = _squad_url(value)
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError:
        raise ValueError("Open the Cricinfo squad in your browser and copy its player list into the paste box.") from None
    try:
        with sync_playwright() as playwright:
            try:
                browser = playwright.chromium.launch()
            except Error:
                browser = playwright.chromium.launch(channel="msedge")
            with browser:
                page = browser.new_page(java_script_enabled=False)
                response = page.goto(url, wait_until="domcontentloaded", timeout=15_000)
                if not response or not response.ok:
                    raise ValueError("Cricinfo did not allow the automatic lookup. Open the squad page and copy its player list into the paste box.")
                actual, actual_series, actual_directory = _squad_url(page.url)
                if actual_series != series or (not directory and (actual_directory or urlsplit(actual).path != urlsplit(url).path)):
                    raise ValueError("Cricinfo opened a different squad page. Check the link and try again.")
                data = page.evaluate(_READ_PAGE)
    except Error:
        raise ValueError("Could not open Cricinfo. Open the squad page and copy its player list into the paste box.") from None
    return _result(actual, series, directory, team, data)
