// Crease IQ tooltips (22 Dec 2026): the existing title="" hints, shown as a small bubble on mouse hover and on
// keyboard focus (plain browser titles never show for keyboard users). The text stays readable by screen readers.
// Esc hides it. Nothing else on the page changes.
(() => {
  const tip = document.createElement("div");
  tip.className = "tip"; tip.id = "tip"; tip.setAttribute("role", "tooltip"); tip.hidden = true;
  document.body.append(tip);
  let owner = null, timer = 0;

  // move title -> data-tip so the browser's own tooltip doesn't show as well; keep it for screen readers
  const textOf = (el) => {
    if (el.title) {
      el.dataset.tip = el.title; el.removeAttribute("title");
      if (!el.hasAttribute("aria-describedby") && el.getAttribute("aria-label") !== el.dataset.tip) el.setAttribute("aria-description", el.dataset.tip);
    }
    return el.dataset.tip || "";
  };
  const place = () => {
    if (!owner) return;
    const r = owner.getBoundingClientRect(), t = tip.getBoundingClientRect();
    let top = r.top - t.height - 8; if (top < 8) top = r.bottom + 8;
    const left = Math.max(8, Math.min(innerWidth - t.width - 8, r.left + r.width / 2 - t.width / 2));
    tip.style.top = `${Math.round(top)}px`; tip.style.left = `${Math.round(left)}px`;
  };
  const show = (el) => {
    const text = textOf(el); if (!text) return;
    owner = el; tip.textContent = text; tip.hidden = false; place();
  };
  const hide = () => { clearTimeout(timer); tip.hidden = true; owner = null; };
  const target = (e) => e.target.closest?.("[title], [data-tip]");

  document.addEventListener("pointerover", (e) => {
    if (e.pointerType === "touch") return;
    const el = target(e); if (!el || el === owner) return;
    clearTimeout(timer); timer = setTimeout(() => show(el), 400);
  });
  document.addEventListener("pointerout", (e) => { const el = target(e); if (el && !el.contains(e.relatedTarget)) hide(); });
  document.addEventListener("focusin", (e) => { const el = target(e); if (el && el.matches(":focus-visible")) show(el); else hide(); });
  document.addEventListener("focusout", hide);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && owner) hide(); }, true);
  addEventListener("scroll", hide, { passive: true, capture: true });
  document.addEventListener("pointerdown", hide);
})();

// ---------- the card beside the form (laptops): it used to be pinned by its top, so when it was taller than the window
// its lower part (key numbers, Simple / Detailed, the full analysis) stayed out of reach until the whole form had gone by.
// Now it moves with the page until its end shows and waits there; scrolling back up brings its top back the same way.
// A new prediction slides it to its top again, so the big number is always seen.
(() => {
  const TOP = 96, GAP = 16;  // below the header bar, and the room left under the card
  function follow(card) {
    let last = scrollY, top = TOP, timer = 0;
    const pinned = () => getComputedStyle(card).position === "sticky";  // not on phones: there it is an ordinary card
    const put = () => { const v = `${Math.round(top)}px`; if (card.style.top !== v) card.style.top = v; };
    const place = () => {
      const dy = scrollY - last; last = scrollY;
      if (!pinned()) { if (card.style.top) card.style.top = ""; top = TOP; return; }
      const low = Math.min(TOP, innerHeight - card.offsetHeight - GAP);  // where its end shows; a card that fits just stays
      top = Math.max(low, Math.min(TOP, top - dy)); put();
    };
    addEventListener("scroll", place, { passive: true }); addEventListener("resize", place);
    new ResizeObserver(place).observe(card);
    return () => {
      if (!pinned() || top === TOP || card.contains(document.activeElement)) return;  // using something in the card itself: leave it
      if (!matchMedia("(prefers-reduced-motion: reduce)").matches) {
        card.style.transition = "top .35s ease"; clearTimeout(timer); timer = setTimeout(() => { card.style.transition = ""; }, 400);
      }
      top = TOP; put();
    };
  }
  const card = document.getElementById("result-panel");
  if (!("ResizeObserver" in window)) return;
  if (card) window.__resultTop = follow(card);
  document.querySelectorAll(".rp-grid .rp-find").forEach(follow);  // the match list on the Replay page
})();
