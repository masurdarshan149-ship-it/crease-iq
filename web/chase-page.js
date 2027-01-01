// Live chase shows only what a chase needs (1 Jan 2027), the same file in all four apps. The photo banner goes, and teams,
// ground, pitch and XIs fold into one line with a Change button. The dew buttons stay in view under it: dew is the one
// condition that still moves a chase. The numbers and the buttons are the page's own; nothing here works anything out.
// Phones whose steps already fold one at a time (html.m-phone) keep their own layout.
(() => {
  const $ = (s, r = document) => r.querySelector(s), html = document.documentElement;
  const form = $("#predict-form"), chase = $("#chase-step"), toggle = form && $(".stage-toggle", form), real = $("#conditions"); if (!form || !chase || !toggle || !real) return;
  const bar = document.createElement("div"); bar.className = "cp-bar";
  bar.innerHTML = `<div class="cp-line"><div><b class="cp-teams"></b><span class="cp-where"></span></div><button type="button" class="cp-change" aria-expanded="false">Change</button></div>
    <div class="cp-dew" role="group" aria-label="Dew in this chase"><span>Dew</span><button type="button" data-cp-dew="none">None</button><button type="button" data-cp-dew="light">Light</button><button type="button" data-cp-dew="heavy">Heavy</button><button type="button" data-cp-dew="slowing">Pitch slows</button></div>
    <p class="cp-note" aria-live="polite" hidden></p>`;
  toggle.after(bar);
  const change = $(".cp-change", bar), note = $(".cp-note", bar), put = (sel, t) => { const e = $(sel, bar); if (e.textContent !== t) e.textContent = t; };
  const name = (sel) => $(sel)?.selectedOptions[0]?.textContent.trim() || "";
  const pressed = (sel) => $(`${sel}.active`, real);
  const picked = (side) => { const m = ($(`[data-xi-bar="${side}"]`)?.textContent || "").match(/(\d+)\s*\/\s*11/); return m ? +m[1] : null; };
  function paint() {
    put(".cp-teams", `${name("#batting-select")} v ${name("#chasing-select")}`);
    const ground = ($("#venue-input")?.value || "Any ground").split(",")[0], pitch = pressed("[data-pitch]"), xi = [picked("bat"), picked("chase")];
    put(".cp-where", [ground, pitch && pitch.dataset.pitch !== "balanced" ? `${pitch.textContent.trim()} pitch` : "", xi.includes(null) ? "" : xi.every((n) => n === 11) ? "both XIs ready" : "check the XIs"].filter(Boolean).join(" · "));
    const dew = pressed("[data-dew]")?.dataset.dew || "none";
    bar.querySelectorAll("[data-cp-dew]").forEach((b) => { const on = b.dataset.cpDew === dew; b.classList.toggle("active", on); b.setAttribute("aria-pressed", String(on)); });
    if (dew === "none") note.hidden = true;
  }
  const open = (on) => { form.classList.toggle("cp-open", on); change.textContent = on ? "Done" : "Change"; change.setAttribute("aria-expanded", String(on)); };
  change.addEventListener("click", () => open(!form.classList.contains("cp-open")));
  bar.addEventListener("click", (e) => { const b = e.target.closest("[data-cp-dew]"); if (b) $(`[data-dew="${b.dataset.cpDew}"]`, real)?.click(); });
  // what the dew button did to this chase, in the answer's own points
  document.addEventListener("crease:chase-result", (e) => {
    const r = e.detail?.result, d = r?.status === "live" ? r.conditions?.dew : null; note.hidden = !d;
    if (d) { const p = Math.round(d.chase_pts * 10) / 10; note.textContent = `${d.label}: ${r.chasing_team} ${p > 0 ? "+" : p < 0 ? "−" : ""}${Math.abs(p)} point${Math.abs(p) === 1 ? "" : "s"} now. It fades as the chase goes on.`; }
  });
  const stage = () => { const on = !chase.hidden; form.classList.toggle("cp-chase", on); html.classList.toggle("cp-on", on); if (on) paint(); else open(false); };
  new MutationObserver(stage).observe(chase, { attributes: true, attributeFilter: ["hidden"] });
  // anything that changes the match changes the line; an error about a folded part opens it
  let due = 0; const later = () => { clearTimeout(due); due = setTimeout(() => { if (!chase.hidden) paint(); }, 60); };
  for (const n of ["change", "input", "click"]) form.addEventListener(n, later);
  for (const n of ["crease:match-changed", "crease:chase-result"]) document.addEventListener(n, later);
  new MutationObserver(later).observe(real, { subtree: true, attributes: true, attributeFilter: ["class"] });
  const xis = $("#xi-step"); if (xis) new MutationObserver(later).observe(xis, { subtree: true, childList: true, characterData: true });
  const wrong = $("#form-error");
  if (wrong) new MutationObserver(() => { if (!chase.hidden && !wrong.hidden && /\b(teams?|grounds?|venue|XIs?|players?|par)\b/i.test(wrong.textContent)) open(true); }).observe(wrong, { attributes: true, childList: true });
  document.addEventListener("click", (e) => { if (["xi", "t20", "odi"].includes(e.target.closest("[data-home-go]")?.dataset.homeGo)) open(true); }, true);  // a link straight to one of the folded parts
  stage();
})();
