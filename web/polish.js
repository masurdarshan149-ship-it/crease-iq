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
