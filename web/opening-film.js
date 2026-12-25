// The opening on phones (25 Dec 2026): a short film over the whole screen, in the logo's own colours. A ball rolls in, the
// arrow cuts it, one half becomes the brain and the name opens out. Laptops keep the bat-and-ball opening (opening.js),
// which stands aside when window.creaseFilm is set. It also plays on the website, where the bat-and-ball one never does.
// There is no Skip button.
// The film is made in experiments/ui_previews/inningsmind_logo/moving. To remove it: delete this file and the two
// icons/inningsmind-film files, and their lines in index.html and sw.js.
(() => {
  "use strict";
  const html = document.documentElement, dialog = document.getElementById("opening");
  if (!window.creaseFilm || !dialog) return;  // decided at the top of index.html: touch phones only, never a laptop
  const FILM = "/static/icons/inningsmind-film.mp4", END = "/static/icons/inningsmind-film-end.jpg", credit = dialog.querySelector(".dm-credit--intro");
  const BACK = "data:image/jpeg;base64,/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAYEBAUEBAYFBQUGBgYHCQ4JCQgICRINDQoOFRIWFhUSFBQXGiEcFxgfGRQUHScdHyIjJSUlFhwpLCgkKyEkJST/2wBDAQYGBgkICREJCREkGBQYJCQkJCQkJCQkJCQkJCQkJCQkJCQkJCQkJCQkJCQkJCQkJCQkJCQkJCQkJCQkJCQkJCT/wAARCAB+ADoDASIAAhEBAxEB/8QAHAAAAQUBAQEAAAAAAAAAAAAAAQACAwQGBQcI/8QAKxAAAgEDAwMCBQUAAAAAAAAAAAECAwQRBRIhBjFBIjITFlKRoRQVUVNh/8QAGwEAAAcBAAAAAAAAAAAAAAAAAAECAwQFBgf/xAAhEQACAwACAgMBAQAAAAAAAAAAAQIDEQQFEhMhMUEiMv/aAAwDAQACEQMRAD8A+Yh6GD4iyQh0SVEUSWKAPQHIehRiyenQcvATZJrrcvojih+1/wAFylZN+Cx+3v6RDkiwr4VkluGWHRGhiOGfRJHuTwWSuu5ZoLLQCRV8vC5bUHNo7Npp7njgh0233Y4NZpmn7scES63xNl1fXKaTZUs9H3Y9J0VonHtNLp2lppek6q0uOOxTW8/GaeNFVazD5oEhBXc0hx8ci5aLMkVIl+whuqIJkrjR2aRqdHpZ2m40m3WI8GW0O2ctvBvtIs21Hgo+fbh1DgQ8KU2djTrf28HVVDjsO0+yeFwdRWjwZa23ZDV168j41wFIOAqJ0bDlmBijs6PQc6i4OXRp7pI1vT9i24vA3bLxiXXT8Z23I13T9llR4PQ9GsVtXBmdBtFFR4N5pcYQSzgx3ZXtvEdB5EvXX4o69laJRRe+AiO3qwiu6LP6mn9SKVZ+mbtnNyPh1RHxgOjAno0stHUDHQg5PCzp1rvmmza6PCNJRMvaONJI6dLVFSXDIt8XP4RseodfHWyPRNP1CFJLlHct+oIUkvV+TyR9R/DXEvyQVOrJrtNlTZ1fsfyXdnacXP6Z7Z83Qpr3r7kXzpT/ALPyeF1urKz4UmVH1Nc597+4hdFD9K6fc8CL+tKaoqD5HKaj2IXVb8jXL/TSGL9iX+Sw7hryRTuJPyRtjGwsEyuk/wBDKtJ+SOU2+7E2MbAMSk2ByBuAxBDbZaTEMTDkUO6Fsa2Jsa2EE2BjWFsa2ASwACAIQS5DkZkWQxejtwGwZBkAWibAIAQWiAIQBJ//2Q==";
  // The film's first picture, there at once while the film loads. It must be an <img>: Android keeps its own start screen
  // (the icon on a plain colour) on top until the page has a real picture or enough text, and counts neither a video nor a background.
  const first = new Image(); first.alt = ""; first.src = BACK;
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  let ready = false, film = null;
  const appReady = new Promise((r) => document.addEventListener("crease:ready", () => { ready = true; r(); }, { once: true }));

  // Loaded whole and played from memory: iPhones otherwise ask for a video in pieces, which the offline copy can't answer.
  // Kept with the app's other offline files (sw.js carries it over to a new version), so it is downloaded once.
  const load = () => film ||= (async () => {
    let res = await window.caches?.match(FILM).catch(() => null);
    if (!res) {
      res = await fetch(FILM);
      if (!res.ok) throw new Error(`opening film ${res.status}`);
      const copy = res.clone();
      navigator.serviceWorker?.ready.then(() => caches.keys()).then(async (all) => { const k = all.filter((n) => n.startsWith("crease-iq-")).pop(); if (k) await (await caches.open(k)).put(FILM, copy); }).catch(() => {});
    }
    return URL.createObjectURL(new Blob([await res.arrayBuffer()], { type: "video/mp4" }));
  })().catch((e) => { film = null; throw e; });

  async function play() {
    if (dialog.open || document.hidden) return;
    const listeners = new AbortController(), on = { signal: listeners.signal };
    let finished = false, shown = null;
    const finish = () => {
      if (finished) return;
      finished = true; listeners.abort(); clearTimeout(limit);
      if (dialog.open) dialog.close();
      shown?.remove(); first.remove(); dialog.classList.remove("film", "film-out"); credit?.classList.remove("is-on");
      html.classList.remove("intro-playing", "intro-covered", "launching");
      requestAnimationFrame(() => setTimeout(() => document.dispatchEvent(new Event("crease:intro-done"))));  // app.js starts its heavy panels now
    };
    // Whatever goes wrong, the app is never left behind the film. Only while the page itself is still on its way (a slow
    // connection, or the website waking up) does the finished logo stay: there is nothing behind it yet.
    const started = Date.now();
    let limit = setTimeout(function check() {
      if (document.readyState === "loading" && Date.now() - started < 75000) limit = setTimeout(check, 1000); else finish();
    }, 10000);
    document.querySelector('meta[name="theme-color"]')?.setAttribute("content", "#1a0812");  // app.js sets the theme's own at the end
    dialog.addEventListener("cancel", finish, on);
    for (const [who, what] of [[window, "hashchange"], [window, "pagehide"], [document, "visibilitychange"]]) who.addEventListener(what, finish, on);
    dialog.prepend(first); dialog.classList.add("film"); html.classList.add("intro-playing", "intro-covered");
    dialog.showModal(); html.classList.remove("launching");
    requestAnimationFrame(() => credit?.classList.add("is-on"));
    try {
      const src = await Promise.race([load(), wait(3000)]);
      if (finished) return;
      if (!src && document.readyState !== "loading") return finish();  // a slow connection: straight to the app; the film is there next time
      if (!src) { while (document.readyState === "loading" && !finished) await wait(200); return finish(); }
      const v = shown = document.createElement("video");
      v.muted = v.playsInline = true; v.disablePictureInPicture = true; v.tabIndex = -1;
      for (const a of ["muted", "playsinline"]) v.setAttribute(a, "");
      v.setAttribute("aria-hidden", "true");
      const ended = new Promise((r) => v.addEventListener("ended", r, { once: true }));
      v.src = src; first.after(v);
      try { await v.play(); await ended; } catch (e) {
        if (finished) return;
        v.remove(); shown = new Image(); shown.src = END; shown.alt = ""; await shown.decode(); if (finished) return;  // iPhone low power mode: the last picture instead
        first.after(shown); await wait(1300);
      }
      while (!ready && document.readyState === "loading" && !finished) await Promise.race([appReady, wait(200)]);
      if (!ready) await Promise.race([appReady, wait(1500)]);
      if (finished) return;
      html.classList.remove("intro-covered"); dialog.classList.add("film-out");  // film, name and credit leave together
      await wait(480); finish();
    } catch (e) { console.warn("Opening film skipped", e); finish(); }
  }

  document.addEventListener("DOMContentLoaded", () => document.getElementById("opening-preview")?.addEventListener("click", play), { once: true });
  const url = new URL(location.href), skip = url.searchParams.has("skipIntro");
  if (skip || url.searchParams.has("launch")) { url.searchParams.delete("skipIntro"); url.searchParams.delete("launch"); history.replaceState(history.state, "", url); }
  if (skip) html.classList.remove("launching"); else play();
})();
