/* InningsMind · V2. The desktop file shows the first pose while Python starts.
   In the app, a transparent canvas reveals the actual page under the bat.
   Nothing runs between openings. All artwork is local and procedural. */
(() => {
  "use strict";
  const HIT = 3.4, END = HIT + .68;
  const still = document.getElementById("opening-still");
  if (still) {
    // start-up loading screen: one still frame of the stadium behind the loading bar (starting.html blurs it)
    const art = createScene(still, 720);
    const paint = () => { art.resize(720); art.draw(0); };
    paint();
    window.addEventListener("resize", paint);
    return;
  }

  const dialog = document.getElementById("opening");
  if (!dialog || window.creaseFilm || document.documentElement.classList.contains("public")) return;  // phones: opening-film.js
  const canvas = dialog.querySelector("canvas");
  // "Created by": a still page element beside the canvas. It fades in as the run-up starts and stays for the whole scene;
  // the round window that opens at the bat wipes it away together with the stadium.
  const credit = dialog.querySelector(".dm-credit--intro"), CREDIT_ON = .1;
  // The logo and name are a page element too, so they are as sharp as the screen (the scene itself is a 720p or 1080p
  // picture stretched to fit). Same place and size in the scene as before: they follow the window's shape.
  const brand = dialog.querySelector(".intro-brand");
  function placeBrand() {
    if (!brand) return;
    const w = innerWidth, h = innerHeight, q = Math.max(0, Math.min((w / h - .83) / .57, 1)), slim = 1 - q * q * (3 - 2 * q);
    const scale = Math.min(h / 880, w / 500) * (1.03 - .12 * slim);
    brand.style.width = `${(600 * scale).toFixed(1)}px`;
    brand.style.top = `${(h * (.854 - .05 * slim) - 45 * scale).toFixed(1)}px`;
    wipeBoxes.clear();
  }
  const wipeBoxes = new Map();
  const creditOn = (on) => {
    credit?.classList.toggle("is-on", on);
    if (!on) { for (const el of [credit, brand]) if (el) el.style.maskImage = ""; wipeBoxes.clear(); }
  };
  // hole: the window's centre and radius as shares of the screen's width, height and height
  function creditWipe([x, y, r]) {
    for (const el of [credit, brand]) {
      if (!el) continue;
      if (!wipeBoxes.has(el)) wipeBoxes.set(el, el.getBoundingClientRect());
      const box = wipeBoxes.get(el), R = r * innerHeight, X = x * innerWidth - box.left, Y = y * innerHeight - box.top;
      if (Math.hypot(Math.max(-X, X - box.width, 0), Math.max(-Y, Y - box.height, 0)) > R) continue;   // not there yet
      el.style.maskImage = `radial-gradient(circle at ${X.toFixed(1)}px ${Y.toFixed(1)}px, transparent ${R.toFixed(1)}px, #000 ${(R + 1).toFixed(1)}px)`;
    }
  }
  placeBrand();
  addEventListener("resize", placeBrand);
  const systemStill = matchMedia("(prefers-reduced-motion: reduce)");
  let ready = false;
  let resume = null;
  document.addEventListener("crease:ready", () => {
    ready = true;
    resume?.();
  }, { once: true });

  function preference(name) {
    try { return JSON.parse(localStorage.getItem("cwp." + name)); }
    catch { return null; }
  }

  function automaticHeight() {
    const small = Math.min(innerWidth, innerHeight) * devicePixelRatio <= 720;
    const modest = navigator.hardwareConcurrency <= 4 || navigator.deviceMemory <= 4;
    if (small || modest || navigator.connection?.saveData) return 720;
    return autoMemory().height === 720 ? 720 : 1080;
  }
  // Auto remembers how 1080p went on this screen: two poor plays in a row choose 720p, and after ten plays at 720p it
  // tries 1080p again. One slow frame never counts, and a choice of 720p or 1080p in Settings is never touched.
  const screenKey = () => `${innerWidth}x${innerHeight}@${devicePixelRatio}`;
  function autoMemory() {
    const m = preference("introAuto");
    return m && m.screen === screenKey() ? m : { screen: screenKey(), height: 1080, poor: 0, plays: 0 };
  }
  function rememberAuto(stats) {
    const m = autoMemory();
    if (stats.height === 1080) { m.poor = stats.late > stats.frames * .15 ? m.poor + 1 : 0; if (m.poor >= 2) { m.height = 720; m.plays = 0; } }
    else if (stats.stepped) { m.height = 720; m.plays = 0; }
    else if (m.height === 720 && ++m.plays >= 10) { m.height = 1080; m.poor = 1; }
    try { localStorage.setItem("cwp.introAuto", JSON.stringify(m)); } catch {}
  }

  // Smooth playback: the scene is drawn on its own background thread (OffscreenCanvas in a Worker), so the app
  // loading behind the intro can't freeze it. Same artwork (createScene); older browsers use the main-thread path.
  const OFF_THREAD = typeof Worker === "function" && typeof OffscreenCanvas === "function" &&
    "transferControlToOffscreen" in HTMLCanvasElement.prototype;
  let workerURL = null;
  function sceneWorkerURL() {
    if (workerURL) return workerURL;
    const source = `"use strict";
const HIT = ${HIT}, END = ${END}, CREDIT_ON = ${CREDIT_ON};
let creditShown = false;
let innerWidth = 1, innerHeight = 1;
const document = { createElement: () => new OffscreenCanvas(1, 1) };
${createScene.toString()}
let art = null, height = 720, auto = false, elapsed = 0, last = null, done = false, revealed = false, stepped = false;
const gaps = [], lateAt = [];
let data0 = { w: 0, h: 0 };
let go = false, holdSince = null, holdMs = 0;   // the scene fades in and waits for the app to finish loading (0.4 to 1.6 s)
const frame = self.requestAnimationFrame ? (f) => self.requestAnimationFrame(f) : (f) => setTimeout(() => f(performance.now()), 16);
// Before showing: draw the moments that need something new from the graphics chip (ball in flight, dust and soft
// background, the opening window), wait for the chip to finish them, and end on the first pose.
const WARM = [2.02, 3.07, HIT + .1];
let step = 0, trial = 0, slow = 0, settled = false;
// Drawing only queues work for the graphics chip. Reading one pixel back (from a copy, so the scene's own canvas stays
// on the chip) waits until that queue is empty; otherwise the leftovers would land on the first moving frames.
function settle() {
  const pixel = new OffscreenCanvas(1, 1).getContext("2d");
  pixel.drawImage(data0, 0, 0, 1, 1);
  pixel.getImageData(0, 0, 1, 1);
}
function warm(now) {
  if (done) return;
  try {
    const delta = last === null ? 0 : now - last;
    last = now;
    while (step < WARM.length) art.draw(WARM[step++]);
    // Auto at 1080p: a short hidden trial of the busiest moment; too slow means 720p from the first visible frame
    if (auto && height === 1080 && trial <= 12) {
      if (trial > 2 && delta > 23) slow++;
      if (trial++ < 12) { art.draw(2.9 + trial * .03); frame(warm); return; }
      if (slow >= 5) { height = 720; stepped = true; art.resize(height); step = 0; frame(warm); return; }
    }
    if (!settled) { settled = true; settle(); art.draw(0); frame(warm); return; }
    last = null;
    postMessage("shown");
    frame(tick);
  } catch (error) { done = true; postMessage("error: " + error.message); }
}
function tick(now) {
  if (done) return;
  try {
    const delta = last === null ? 0 : now - last;
    last = now;
    if (holdMs === 0) {
      if (holdSince === null) holdSince = now;
      const held = now - holdSince;
      if (held < 400 || (!go && held < 1600)) { frame(tick); return; }
      holdMs = Math.round(held); last = now;
      frame(tick); return;
    }
    if (delta > 0) gaps.push(delta);
    if (delta > 25) lateAt.push(elapsed.toFixed(2) + "s:" + Math.round(delta) + "ms");
    let next = elapsed + Math.min(delta, 65) / 1000;
    if (elapsed < HIT && next >= HIT) next = HIT;
    if (next >= END) {
      done = true;
      gaps.sort((x, y) => x - y);
      postMessage({ stats: { frames: gaps.length, late: gaps.filter((g) => g > 25).length, worstMs: Math.round(gaps.at(-1) || 0), medianMs: Math.round(gaps[gaps.length >> 1] || 0), height, stepped, holdMs, canvas: data0.width + "x" + data0.height, lateAt: lateAt.slice(0, 6) } });
      postMessage("done");
      return;
    }
    elapsed = next;
    if (!creditShown && elapsed >= CREDIT_ON) { creditShown = true; postMessage("credit"); }
    if (!revealed && elapsed >= HIT - .5) { revealed = true; postMessage("reveal"); }
    const hole = art.draw(elapsed);
    if (hole) postMessage({ hole });
    frame(tick);
  } catch (error) { done = true; postMessage("error: " + error.message); }
}
onmessage = ({ data }) => {
  try {
    if (data.type === "start") {
      innerWidth = data.w; innerHeight = data.h; height = data.height; auto = data.auto; data0 = data.canvas;
      art = createScene(data.canvas, height);
      art.resize(height);
      frame(warm);
    } else if (data.type === "go") {
      go = true;
    } else if (data.type === "size" && art) {
      innerWidth = data.w; innerHeight = data.h; art.resize(height); art.draw(elapsed);
    }
  } catch (error) { done = true; postMessage("error: " + error.message); }
};`;
    workerURL = URL.createObjectURL(new Blob([source], { type: "text/javascript" }));
    return workerURL;
  }

  // the last play's smoothness, shown on the Data page under the opening settings (this device only)
  function saveStats(s) {
    const info = { ...s, screen: `${innerWidth}x${innerHeight} @${devicePixelRatio}x`, at: new Date().toLocaleTimeString() };
    try { localStorage.setItem("cwp.introStats", JSON.stringify(info)); sessionStorage.setItem("crease.introStats", JSON.stringify(info)); } catch {}
    document.dispatchEvent(new Event("crease:intro-stats"));
  }
  // While the scene fills the screen, the dialog behind it is a solid colour. The real page is laid out and painted
  // underneath from the start (so nothing is left to prepare at the bat), but the browser skips anything fully behind
  // a solid colour: no glass blur or glows are redrawn. intro-covered also pauses the page's moving decorations (app.css).
  // The solid colour goes half a second before the bat opens the window onto the page. The decorations wait for the
  // very end: restarting them makes the browser restyle the whole page, which cost a frame right at the bat.
  function covered(on) {
    dialog.style.background = on ? "#14211a" : "";
    if (on) document.documentElement.classList.add("intro-covered");
    document.documentElement.classList.remove("launching");
  }
  // "intro-playing" lasts until the end; the app waits for crease:intro-done before its heavy start-up panels
  function playing(on) {
    document.documentElement.classList.toggle("intro-playing", on);
    if (!on) document.documentElement.classList.remove("intro-covered");
    // the waiting panels start after the closed intro has left the screen
    if (!on) requestAnimationFrame(() => setTimeout(() => document.dispatchEvent(new Event("crease:intro-done"))));
  }

  function playOffThread(height, auto) {
    const old = dialog.querySelector("canvas");
    const fresh = old.cloneNode(false);           // a canvas can be handed to a thread only once
    old.replaceWith(fresh);
    const offscreen = fresh.transferControlToOffscreen();
    const worker = new Worker(sceneWorkerURL());
    const listeners = new AbortController();
    const options = { signal: listeners.signal };
    let finished = false;
    function finish() {
      if (finished) return;
      finished = true;
      creditOn(false);
      covered(false);
      playing(false);
      listeners.abort();
      clearTimeout(timer);
      worker.terminate();
      dialog.classList.remove("fade-in");
      if (dialog.open) dialog.close();
      const empty = fresh.cloneNode(false);       // let go of the last full-size frame
      empty.width = empty.height = 1;
      fresh.replaceWith(empty);
    }
    worker.onmessage = ({ data }) => {
      if (data?.stats) { if (auto) rememberAuto(data.stats); saveStats({ ...data.stats, path: "thread" }); return; }
      if (finished) return;
      if (data?.hole) { creditWipe(data.hole); return; }
      if (data === "credit") { creditOn(true); return; }
      if (data === "shown") requestAnimationFrame(() => dialog.classList.remove("fade-in"));
      else if (data === "reveal") covered(false);
      else if (data === "done") finish();
      else if (String(data).startsWith("error")) { console.warn("Opening animation stopped", data); finish(); }
    };
    worker.onerror = (event) => { console.warn("Opening animation stopped", event.message); finish(); };
    dialog.addEventListener("cancel", finish, options);
    dialog.querySelector("button").addEventListener("click", finish, options);
    window.addEventListener("hashchange", finish, options);
    window.addEventListener("pagehide", finish, options);
    document.addEventListener("visibilitychange", finish, options);
    window.addEventListener("resize", () => worker.postMessage({ type: "size", w: innerWidth, h: innerHeight }), options);
    systemStill.addEventListener("change", finish, options);
    // An app error or failed script must never trap the user behind the scene.
    const timer = setTimeout(finish, 10000);
    dialog.classList.add("fade-in");              // the scene fades in from the solid colour (compositor only, never stalls)
    playing(true);
    dialog.showModal();
    covered(true);
    worker.postMessage({ type: "start", canvas: offscreen, w: innerWidth, h: innerHeight, height, auto }, [offscreen]);
    // the run-up starts once the app has finished its heavy start-up work, so nothing interrupts it
    // wait until the page is genuinely idle after loading (images decoded, panels drawn); the worker caps the wait
    const go = () => {
      // two more frames, so the last of the page's own painting is out of the way
      const send = () => requestAnimationFrame(() => requestAnimationFrame(() => worker.postMessage({ type: "go" })));
      if ("requestIdleCallback" in window) requestIdleCallback(() => requestIdleCallback(send, { timeout: 500 }), { timeout: 700 });
      else setTimeout(send, 300);
    };
    if (ready) go(); else document.addEventListener("crease:ready", go, { once: true, signal: listeners.signal });
  }

  function play(preview) {
    if (dialog.open || !dialog.showModal || document.hidden) return;
    const choice = preference("openingQuality");
    const auto = choice !== "720" && choice !== "1080";
    let height = auto ? automaticHeight() : Number(choice);
    if (OFF_THREAD) {
      try { playOffThread(height, auto); return; }
      catch (error) { console.warn("Opening animation: using the main-thread player", error); if (dialog.open) dialog.close(); }
    }
    const canvas = dialog.querySelector("canvas");
    let frame, timer, art, elapsed = 0, last = null, finished = false;
    let samples = 0, slow = 0;
    const gaps = [], lateAt = [];
    const listeners = new AbortController();
    const options = { signal: listeners.signal };

    function finish() {
      if (finished) return;
      finished = true;
      creditOn(false);
      covered(false);
      playing(false);
      resume = null;
      listeners.abort();
      cancelAnimationFrame(frame);
      clearTimeout(timer);
      if (dialog.open) dialog.close();
      canvas.width = canvas.height = 1;
      art = null;
    }
    function resize() {
      art.resize(height);
      art.draw(elapsed);
    }
    function tick(timestamp) {
      frame = null;
      if (finished) return;
      try {
        const delta = last === null ? 0 : timestamp - last;
        last = timestamp;
        if (delta > 0) { gaps.push(delta); if (delta > 25) lateAt.push(elapsed.toFixed(2) + "s:" + Math.round(delta) + "ms"); }
        // Measure the actual playback cadence. Only step down once per play,
        // so a busy machine doesn't oscillate or overwrite the saved choice.
        if (auto && height === 1080 && delta > 0) {
          if (delta > 23) slow++;
          if (++samples === 12) {
            if (slow >= 5) {
              height = 720;
              art.resize(height);
            }
            samples = slow = 0;
          }
        }
        let next = elapsed + Math.min(delta, 65) / 1000;
        // Stop at the gather on a slow launch. No looping or busy waiting.
        if (!preview && !ready && next >= 1.36) {
          elapsed = 1.36;
          art.draw(elapsed);
          last = null;
          resume = () => { resume = null; frame = requestAnimationFrame(tick); };
          return;
        }
        if (elapsed < HIT && next >= HIT) next = HIT;
        if (next >= END) {
          gaps.sort((x, y) => x - y);
          saveStats({ frames: gaps.length, late: gaps.filter((g) => g > 25).length, worstMs: Math.round(gaps.at(-1) || 0), medianMs: Math.round(gaps[gaps.length >> 1] || 0), height, path: "page", lateAt: lateAt.slice(0, 6) });
          finish(); return;
        }
        elapsed = next;
        if (elapsed >= CREDIT_ON && !credit?.classList.contains("is-on")) creditOn(true);
        if (elapsed >= HIT - .5 && dialog.style.background) covered(false);
        const hole = art.draw(elapsed);
        if (hole) creditWipe(hole);
        frame = requestAnimationFrame(tick);
      } catch (error) {
        finish();
        console.warn("Opening animation stopped", error);
      }
    }

    try {
      dialog.addEventListener("cancel", finish, options);
      dialog.querySelector("button").addEventListener("click", finish, options);
      window.addEventListener("hashchange", finish, options);
      window.addEventListener("pagehide", finish, options);
      document.addEventListener("visibilitychange", finish, options);
      window.addEventListener("resize", resize, options);
      systemStill.addEventListener("change", finish, options);
      // An app error or failed script must never trap the user behind the scene.
      timer = setTimeout(finish, 10000);
      art = createScene(canvas, height);
      resize();
      playing(true);
      dialog.showModal();
      covered(true);
      frame = requestAnimationFrame(tick);
    } catch (error) {
      finish();
      console.warn("Opening animation unavailable", error);
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    document.getElementById("opening-preview")?.addEventListener("click", () => play(true));
  }, { once: true });

  // Plays every time the app opens or is refreshed (Skip closes it). Only skipped when Skip was already pressed on the start-up page.
  const url = new URL(location.href);
  const skip = url.searchParams.has("skipIntro");
  if (skip) {
    url.searchParams.delete("skipIntro");
    history.replaceState(history.state, "", url);
  }
  // ?launch=1 comes from the start-up screen: tidy the address; the page stays dark until the intro reveals it
  if (url.searchParams.has("launch")) { url.searchParams.delete("launch"); history.replaceState(history.state, "", url); }
  if (!skip) play(false);
  else document.documentElement.classList.remove("launching");

  // The backing buffer uses the chosen 16:9 resolution, fitted to the actual
  // window without stretching either player. The scenery is painted just once.
  function createScene(canvas, height) {
    const output = canvas.getContext("2d");
    function resize(lines) {
      const w = Math.max(1, innerWidth), h = Math.max(1, innerHeight);
      const scale = Math.min(lines * 16 / 9 / Math.max(w, h), lines / Math.min(w, h));
      W = canvas.width = Math.max(1, Math.round(w * scale));
      H = canvas.height = Math.max(1, Math.round(h * scale));
      fixed = null;
    }

    const PI=Math.PI,D=PI/180,T=2*PI,cos=Math.cos,sin=Math.sin,sq=x=>x*x;
    let c=output,W,H;
    const G=600, RELEASE=1.96, BOUNCE=2.79;
    let arena,softArena,turf,grain;
    const clamp=(n,l=0,h=1)=>Math.max(l,Math.min(n,h)), lerp=(a,b,q)=>a+(b-a)*q;
    const prog=(a,b,t)=>clamp((t-a)/(b-a)), smooth=x=>x*x*(3-2*x), step=(a,b,t)=>smooth(prog(a,b,t)), ease=x=>1-(1-x)**3;
    const add=(a,b)=>[a[0]+b[0],a[1]+b[1]], sub=(a,b)=>[a[0]-b[0],a[1]-b[1]], polar=(a,l)=>[l*cos(a*D),l*sin(a*D)],at=(p,a,l)=>add(p,polar(a,l)), mix=(p,q,t)=>[lerp(p[0],q[0],t),lerp(p[1],q[1],t)], dis=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1]);
    function samp(K,t){
      if(t<=K[0][0])return K[0].slice(1);
      let i=1;while(i<K.length&&K[i][0]<t)i++;
      if(i===K.length)return K[i-1].slice(1);
      let p=K[i-1],q=K[i],a=K[i-2]||p,b=K[i+1]||q,dt=q[0]-p[0],u=(t-p[0])/dt;
      return p.slice(1).map((n,j)=>{j++;let m=q[j],v1=(m-a[j])/(q[0]-a[0]),v2=(b[j]-n)/(b[0]-p[0]);if((m-n)*(n-a[j])<=0)v1=0;if((m-n)*(b[j]-m)<=0)v2=0;return lerp(n,m,smooth(u))+u*(1-u)*dt*((1-u)*v1-u*v2)});
    }
    function line(ps,col,w=1){c.beginPath();for(let p of ps)c.lineTo(...p);c.strokeStyle=col;c.lineWidth=w;c.stroke()}
    function poly(ps,col,s=null,w=1){c.beginPath();for(let p of ps)c.lineTo(...p);c.closePath();paint(col,s,w)}
    function paint(col,s,w=1){if(col){c.fillStyle=col;c.fill()}if(s){c.strokeStyle=s;c.lineWidth=w;c.stroke()}}
    // Fixed outlines are parsed once and kept; outlines that follow a limb's length are made fresh by live().
    const outlines=new Map();
    function path(p,col,s=null,w=1){let b=outlines.get(p);if(!b)outlines.set(p,b=new Path2D(p));fillPath(b,col,s,w)}
    function live(p,col){fillPath(new Path2D(p),col)}
    function fillPath(b,col,s=null,w=1){if(col){c.fillStyle=col;c.fill(b)}if(s){c.strokeStyle=s;c.lineWidth=w;c.stroke(b)}}
    function ell(x,y,a,b,col,s=null,w=1){c.beginPath();c.ellipse(x,y,Math.max(0,a),Math.max(0,b),0,0,T);paint(col,s,w)}
    function dot(p,r,col,s=null,w=1){ell(...p,r,r,col,s,w)}
    function rect(x,y,w,h,f,r=0){c.fillStyle=f;if(!r)c.fillRect(x,y,w,h);else{c.beginPath();c.roundRect(x,y,w,h,r);c.fill()}}
    function strokeRect(x,y,w,h,r,s,l=1){c.beginPath();c.roundRect(x,y,w,h,r);paint(null,s,l)}
    function grad(g,stops){stops.forEach((z,i)=>Array.isArray(z)?g.addColorStop(z[0],z[1]):g.addColorStop(i/(stops.length-1),z));return g}
    const lg=(x,y,X,Y,...a)=>grad(c.createLinearGradient(x,y,X,Y),a),vg=(y,Y,...a)=>lg(0,y,0,Y,...a),rg=(x,y,r,...a)=>grad(c.createRadialGradient(x,y,0,x,y,r),a);
    function glow(x,y,r,...st){rect(x-r,y-r,2*r,2*r,rg(x,y,r,...st))}
    function go(x,y,a=0,s=1,v=s){c.save();c.translate(x,y);c.rotate(a*D);c.scale(s,v)}
    function back(){c.restore()}
    function lettering(txt,x,y,px,f,spacing=0,weight=600,font='Segoe UI',hscale=1,align='center'){
     go(x,y,0,hscale,1);c.letterSpacing=spacing+'px';c.font=weight+' '+px+'px "'+font+'",Arial,sans-serif';c.textAlign=align;c.textBaseline='alphabetic';c.fillStyle=f;c.fillText(txt,0,0);back()
    }
    function rng(seed){return()=>{seed=(Math.imul(seed,1664525)+1013904223)>>>0;return seed/4294967296}}
    function newLayer(w,h,scale=1){let tmp=document.createElement('canvas');tmp.width=Math.ceil(w*scale);tmp.height=Math.ceil(h*scale);let old=c;c=tmp.getContext('2d');c.scale(scale,scale);c.lineJoin='round';c.lineCap='round';return()=>{c=old;return tmp}}


    /* A painted cut-paper ground. Static layers are shared across frames. */
    function buildArena(){
     const done=newLayer(2400,1000,height===720?.8:1.12),rnd=rng(83734);
     c.translate(400,400);
     rect(-400,-400,2400,1000,vg(-90,520,"#051416",[.34,"#0a292d"],[.59,"#18443d"],[.85,"#54735a"],"#c99148"));
     glow(800,461,730,"#efc77664","#f1c06110","#ddba7800");
     for(let i=0;i<350;i++){
      let x=rnd()*1920-160,y=rnd()*460-120,r=.3+rnd()**3*1.15;
      c.globalAlpha=.18+rnd()*.55;dot([x,y],r,'#fff5c8');
      if(r>1.28){glow(x,y,7,'#ffe9a74c','#fff6c400');line([[x-3,y],[x+3,y]],'#ffe9b08a',.5);line([[x,y-4],[x,y+4]],'#ffe9b08a',.6)}
     }c.globalAlpha=1;
     glow(995,120,82,'#ffe8a81e','#ffe8a800');
     go(995,120,-28);path('M-5 -21 A22 22 0 1 0 21 6 A21 21 0 0 1 -5 -21Z','#ffedbc');back();
     // Long ribbons of cloud in the last light.
     for(let i=0;i<24;i++){
      let x=rnd()*1800-160, y=155+rnd()*177, k=90+rnd()*490;
      go(x,y,-3, k/400,.35+rnd()*.8);
      path('M-160 12 Q-110 9 -61 6 Q-43 1 -10 2 Q38 -16 96 -8 L124 -4 Q165 -6 198 2 L317 6 Z',i%2?'#f4d7960a':'#092a2a18');back();
     }
     for(let i=0;i<3;i++){
      let base=352+i*32;
      for(let x=-300;x<1900;){
       let w=10+rnd()*47,h=8+rnd()**3*78, y=base-h;
       let col=['#2f5246','#294b43','#203f37'][i];
       c.globalAlpha=.40+.2*i;
       rect(x,y,w,h+42,col);
       if(rnd()>.5){rect(x+w*.18,y-6,w*.55,7,col);rect(x+w*.55,y-14,1.5,12,col)}
       if(rnd()>.72)for(let a=0;a<5;a++)rect(x+3,y+7+a*5,w*.6,1.8,'#ffdb8633');
       x+=w+1;
      }
     }c.globalAlpha=1;
     // pavilion with a clock over the long room
     go(800,0);
     for(let side of [-1,1]){
      go(0,0,0,side,1);
      for(let i=0;i<3;i++){
       let x=87+i*74, y=340+i*13;
       rect(x-36,y,74,110,'#203d34');
       poly([[x-44,y+2],[x-33,y-5],[x,y-31],[x+34,y-5],[x+42,y+2]],'#132f2c');
       line([[x-44,y+2],[x,y-31],[x+42,y+2]],'#acc09776',2);
       line([[x,y-31],[x,y-63]],'#193c35',1.3);

       for(let j=-2;j<=2;j++)rect(x+j*12-4,y+10,8,18,j%2?'#c29e5c66':'#0e302a',2)
      }back();
     }
     rect(-61,310,122,115,'#1c3831');
     for(let i=-4;i<5;i++)rect(i*12-4,331,8,34,'#ad9056a1',4);
     rect(-68,319,136,5,'#baaa6d');
     poly([[-74,317],[0,280],[74,317]],'#132f2d');
     line([[-74,317],[0,280],[74,317]],'#a4ac77',2);
     rect(-23,273,46,56,'#29473c');
     rect(-27,271,54,5,'#b9b877');
     poly([[-32,272],[0,234],[32,272]],'#132d2b');line([[-32,272],[0,234],[32,272]],'#bbac76',1.5);
     line([[0,245],[0,202]],'#18382d',2);

     dot([0,298],16,'#102d28','#8e9261',2);dot([0,298],13,'#c9bf88');
     for(let i=0;i<12;i++)line([at([0,298],30*i,10),at([0,298],30*i,12)],'#30493c',1.2);
     line([[-6,294],[0,298],[7,290]],'#243c30',1.8);
     back();
     // Paired cantilever floodlights, tapered truss and a restrained haze.
     for(let side of [-1,1]){
      go(800+side*588,0,0,-side,1);
      for(let j=0;j<2;j++){
       let a=(j*2-1);
       line([[a*19,410],[a*11,142]],'#112c28',6);
       line([[a*18+3,398],[a*10+2,151]],'#708474',1.4);
      }
      for(let i=0;i<11;i++){let w=11+i*.7,y=155+i*23;line([[-w,y],[w,y],[-w-1,y+23]],'#182f2b',2);line([[-w,y],[w+1,y+23]],'#173730',2)}
      line([[-49,156],[0,202],[47,167]],'#122f2c',5);
      poly([[-77,114],[76,143],[615,520],[291,562]],lg(0,122,345,524,"#ffe4a233","#f8e29c08","#fcebad00"));
      poly([[-70,113],[73,139],[327,523],[60,562]],lg(0,127,186,490,"#f3ebba1c","#fff3cf00"));
      go(0,131,12);
      rect(-85,-36,170,73,'#102422',5);strokeRect(-85,-36,170,73,5,'#50645a',1.4);
      for(let u=-1;u<=1;u++)rect(u*55-25,-30,50,59,'#596151',2);
      for(let i=0;i<12;i++)for(let j=0;j<4;j++){
        let x=(i-5.5)*13.7,y=(j-1.5)*14;
        rect(x-5,y-5,10,10,'#f2d994',2);dot([x,y],4.8,'#fff9cd');glow(x,y,14,'#ffeda894','#fee99200')
      }
      rect(-86,-2,172,4,'#dfd4994d');glow(0,0,185,'#fff0ac6b','#fae19223','#f7faca00');back();back()
     }
     const arc=x=>-110*sq((x-800)/905);
     // layered terraces and ribbons of warm lights, interrupted by concrete stairs
     function band(y1,y2,f,mag=1){
      c.beginPath();c.moveTo(-410,y1+mag*arc(-410));c.quadraticCurveTo(800,y1-mag*arc(-410),2010,y1+mag*arc(2010));c.lineTo(2010,y2+mag*arc(2010));c.quadraticCurveTo(800,y2-mag*arc(-410),-410,y2+mag*arc(-410));c.closePath();paint(f)
     }
     band(378,536,vg(300,524,'#1b3834','#0a2220'));
     for(let side of [-1,1]){
      go(800,0,0,side,1);
      for(let k=0;k<6;k++){
       let x=224+k*140,a=350-89*sq(x/800),b=350-89*sq((x+140)/800);
       line([[x+24,a+64],[x+24,a-22]],'#1a3832',4);
       line([[x+24,a-44],[x+24,a+16]],'#143932',1.5);
       line([[x,a],[x+24,a-44],[x+137,b]],'#183c36',1.8);
       poly([[x-8,a+14],[x-2,a],[x+55,a-10],[x+140,b-3],[x+145,b+10],[x+18,a+21]],'#152f2b');
       line([[x-4,a],[x+57,a-10],[x+140,b-3]],'#66816b',2.2);
       line([[x+4,a+5],[x+130,b+2]],'#d0c38d89',2);
       for(let j=0;j<9;j++)dot([x+10+j*14,lerp(a,b,j/9)+11],1.9,'#e9db9a91')
       line([[x+80,b+8],[x+80,b+70]],'#173632',5)
      }back();
     }
     band(383,390,'#081f1f');band(389,392,'#8a986a');
     band(431,520,'#102824',.74);
     for(let row=0;row<17;row++){
      let low=row>=8,y=low?457+5.6*(row-8):394+row*5.7;
      for(let x=-360;x<1990; x+=4+rnd()*5){
       if((x+400)%117<9)continue;
       let h=y+arc(x)*(low?.47:.84)+rnd()*5;
       if(h>503)continue;
       let col=['#48705a','#23473d','#597458','#b6b57b','#526d58','#638363','#e3b96c','#e8d7aa'][Math.floor(rnd()**1.65*8)];
       c.globalAlpha=.18+rnd()*.56;ell(x,h,1+rnd()*.95,1.6+rnd()*.9,col);
       if(rnd()>.979){c.globalAlpha=.85;glow(x,h,6,'#fff4b988','#f3d99300');dot([x,h],1.18,'#fffcd9')}
      }
     }c.globalAlpha=1;
     band(434,454,'#173630',.73);band(432,435,'#758160',.73);band(438,447,'#0a231e',.73);band(447,448.3,'#beae6c',.73);
     for(let x=-300;x<1900;x+=12)rect(x,440+arc(x)*.73,7,3.6,rnd()>.5?'#dcb7708a':'#57806888');
     band(501,524,'#153a30',.28);band(501,502.8,'#8b9566',.28);
     for(let i=-20;i<21;i++){let x=800+i*66;let y=512+arc(x)*.28;line([[x-24,y],[x+24,y-4*(x-800)/800]],i%3?'#a4ac7266':'#e3bf726e',3.5)}
     band(519,582,'#536d3d',.2);band(519,521,'#d4c780',.2);
     rect(-400,220,2400,330,vg(220,550,'#0b282200','#061d1f10','#071e1c39'));
     return done();
    }


    function buildPitch(){
     const done=newLayer(2400,690,height===720?.8:1.16),rnd=rng(72);c.translate(400,-482);
     // Elliptical boundary with mown alternations.
     c.beginPath();c.moveTo(-400,510);c.quadraticCurveTo(800,539,2000,510);c.lineTo(2000,1200);c.lineTo(-400,1200);c.closePath();c.clip();
     rect(-400,480,2400,700,vg(510,856,'#a3a960',[.115,'#819650'],[.34,'#526f3d'],[.56,'#244a34'],[.9,'#09241f'],'#071e1c'));
     for(let i=0;i<1500;i++){
      let x=1920*rnd()-180,y=535+rnd()**.67*300,r=(.35+rnd())*(y-485)/57;
      line([[x,y],[x+.4*r,y-r]],i%2?'#1c462739':'#e8da7c37',.45+r*.12)
     }
     for(let i=-16;i<16;i+=2)poly([[800+i*75,521],[875+i*75,521],[800+(i+1)*340,1000],[800+i*340,1000]],'#11292219');
     for(let i=0;i<6000;i++){let x=rnd()*2200-300,y=rnd()*250+516;rect(x,y,rnd()*10+1,.5+rnd(),rnd()<.52?'#ffde9512':'#12321d1b')}
     for(let y of [528,556]){c.beginPath();c.moveTo(-360,y+31);c.quadraticCurveTo(800,y-33,1960,y+31);paint(null,y===528?'#fcf0b1b3':'#e4e4b85c',y===528?2:1)}
     const pitch=[[300,564],[1402,564],[1505,645],[203,645]];poly(pitch,vg(562,644,'#bca26d','#dfbd81','#c9a36a'));line([[203,645],[1505,645]],'#806640',2);
     c.save();c.beginPath();for(const p of pitch)c.lineTo(...p);c.closePath();c.clip();for(let j=0;j<2650;j++){
      let x=180+rnd()*1390,y=563+rnd()*86;c.globalAlpha=.08+rnd()*.27;
      rect(x,y,1+rnd()**3*16,rnd()*.95+.26,rnd()>.5?'#ffe2a3':'#896537');
     }c.globalAlpha=1;
     for(let x of [361,449,1190,1324])for(let j=0;j<55;j++) {
      let y=rnd()*43+578;ell(x+72*(rnd()+rnd()-1),y,rnd()*12,rnd()*1.8,'#93652f29')
     }
     for(let side of [-1,1]){
      go(side<0?918:886,600,0,side,1);
      for(let x of [366,528])line([[x-23,-42],[x+24,48]],'#fff6d9d9',x===366?4.1:2.7);
      for(let y of [-20,22])line([[528+y*.54,y],[579+y*.54,y]],'#f6e5b7d4',2.5);
      back()
     }
     c.restore();
     rect(-400,615,2400,450,vg(615,865,'#00131000','#04191616','#04171693'));
     return done()
    }
    function stumps(x,y){
     go(x,y);ell(-4,1,31,3,'#49341752');
     for(const side of [-1,1])for(let i=-1;i<=1;i++)line([[9*i,1+1.9*i],[9*i+side*53,10+1.9*i]],lg(0,0,side*56,0,'#392c2066','#68391607'),3.8);
     for(let i=0;i<3;i++){
      let d=(i-1)*9;
      go(d,d*.21);
      rect(-3,-96,6,97,lg(-3,0,3,0,'#805624','#f7d083','#fee3a4','#bc7734'),1.5);
      rect(-3,-77,6,14,'#21342a');rect(-3,-52,6,16,'#20382d');rect(-3,-30,6,4,'#d36236');
      rect(-3,-92,6,2,'#912a16');back();
     }
     line([[-13,-100],[12,-95]],'#59381d',3.4);
     for(let i=-1;i<=0;i++) {let X=i*10+5;go(X,-98+X*.20,11);rect(-4,-1.9,8,4,'#f4d48e',1);back()}
     back()
    }
    function makeGrain(){
     const done=newLayer(220,220),r=rng(562);
     const pix=c.createImageData(220,220);
     for(let i=0;i<pix.data.length;i+=4){
     let g=r()>.5?252:5;pix.data[i]=g;pix.data[i+1]=g;pix.data[i+2]=g;pix.data[i+3]=r()*10
     }c.putImageData(pix,0,0);return done()
    }
    function ball(x,y,a=0,k=1){
     go(x,y,0,k);dot([0,0],10.3,'#671c15a6');
     dot([0,0],9.8,rg(-3.5,-4.7,15,'#ff7958','#ed3227','#980b16'),'#ff985a',.7);
     go(0,0,a);
     path('M-9 -3 Q0 -1 9 -3 M-9 2 Q0 4 9 2',null,'#8b0f14',.8);
     c.setLineDash([1.55,1.6]);path('M-9 -2 Q0 0 9 -2 M-9 1 Q0 3 9 1',null,'#ffe5bd',1.1);c.setLineDash([]);
     back();ell(-3.6,-5.6,2.7,1.15,'#ffddb380');path('M-9 1 Q-7 9 2 9',null,'#ff815080',.85);back()
    }


    /* Articulated players. Joint distances stay constant between the planted poses. */
    const skin={hi:'#f6a65c',main:'#b95a30',mid:'#923d24',lo:'#5b2b21',wind:'#eb8244'},
     gold={hi:'#fff0a4',main:'#f5b638',mid:'#cf7222',lo:'#934717',wind:'#ffe08a'},
     linen={hi:'#fffddf',main:'#f4eed2',mid:'#cbcbaf',lo:'#9aaa94',wind:'#fffce2'},
     jade={hi:'#75a694',main:'#22524b',mid:'#153934',lo:'#0c2829',wind:'#477966'},
     night={hi:'#557a70',main:'#153732',mid:'#0a2728',lo:'#091b1e',wind:'#295044'},
     batwood={hi:'#ffeca5',main:'#f7c568',mid:'#d59842',lo:'#9d6229'};
    function shade(p){return {hi:p.wind,main:p.mid,mid:p.lo,lo:p.lo,wind:p.main}}
    function knee(a,b,r,s,side){
     const dx=b[0]-a[0],dy=b[1]-a[1],d=Math.max(1,Math.hypot(dx,dy));
     // Ease into full extension to avoid a sudden change in knee or elbow angle.
     const reach=r+s,k=reach*.932,span=d>k?k+(reach-k)*(1-Math.exp(-(d-k)/(reach-k))):d;
     const u=clamp((span*span+r*r-s*s)/(2*span),0,Math.min(r,span)),h=Math.sqrt(Math.max(0,r*r-u*u))*side;
     const extension=(d-span)*.5;
     return [a[0]+(dx*(u+extension)-dy*h)/d,a[1]+(dy*(u+extension)+dx*h)/d]
    }
    function along(a,b,fn){go(...a,Math.atan2(b[1]-a[1],b[0]-a[0])/D);fn(dis(a,b));back()}
    function leg(hip,foot,angle,side,kit,far=false,pads=false,l=65){
     let j=knee(hip,foot,l,l-1,-side);
     const p=far?shade(kit):kit,w=pads?1.14:1;
     along(hip,j,L=>{
      c.scale(1,w);let a=L;
      live('M-6 -14 Q11 -19 '+a*.65+' -12 L'+a+' -10 Q'+(a+14)+' -4 '+(a+7)+' 6 L'+(a-5)+' 11 L'+a*.3+' 15 Q-17 20 -15 -1 Q-15 -9 -6 -14Z',p.main);
      poly([[1,15],[a,9],[a+5,0],[a*.61,3],[a*.47,1],[a*.2,8],[-5,7]],p.mid);
      line([[0,-12],[a*.62,-10],[a-3,-8]],p.hi,1.7);
      if(pads){line([[3,-8],[a*.62,-7],[a-9,-6]],far?'#a57930':'#e4b04a',2.2)}
      else{line([[0,-8],[a*.56,-7],[a-2,-6]],p.mid,1.15)}
      poly([[a-4,7],[a-19,-5],[a-6,3],[a-11,-6],[a+4,5]],p.mid)
     });
     along(j,foot,L=>{
       live('M-4 -10 Q8 -9 18 -11 Q30 -12 '+(L-13)+' -7 L'+(L-4)+' -8 L'+(L+3)+' -6 L'+(L+2)+' 7 L'+(L-9)+' 8 L'+(L-14)+' 7 Q25 13 10 11 Q-16 10 -9 -5Z',p.main);
       poly([[-4,8],[10,5],[20,7],[L-10,1],[L-3,7],[19,11],[1,10]],p.mid);
       line([[7,-8],[17,-9],[L-7,-6]],p.hi,1.5);
       poly([[L-3,6],[L-15,-2],[L-9,0],[L-12,-4],[L,3]],p.mid);
     });
     // shoe and spikes
     go(...foot,side*angle,side,1);
     path('M-8 -8 L4 -8 Q11 -5 17 -1 L27 3 Q32 6 30 10 L-9 10 Q-13 3 -8 -8Z',far?'#c5cbb6':'#fff8df');
     path('M-9 -6 L-4 -4 L2 3 L26 6 L30 9 L-9 9Z',far?'#899988':'#d4d5be');
     path('M-10 6 L29 6 L30 9 Q19 13 3 11 L-10 11Z',pads?'#db822c':'#183a32');
     path('M-1 -5 L9 1 L20 1 L6 5Z',pads?'#224940':'#ba4e2c');
     line([[9,-4],[5,-1]],'#fff9e1',1.9);line([[14,-2],[10,1]],'#fff9e1',1.5);
     for(let x of [-6,1,15,23])rect(x,10,2.5,2,'#8e7144');
     back();
     if(pads)along(j,foot,L=>{
      c.scale(1,side); // outer edge is on the front of the shin
      let s=far?shade(linen):linen;
      for(let u of [.21,.7]){rect(u*L,-14,6,26,s.lo,1.5);rect(u*L,-14,5.1,22,s.mid,1)}
      c.scale(L/67,1);
      path('M-10 2 Q-15 -5 -7 -15 Q16 -20 39 -16 L64 -13 L65 5 L43 5 L22 7 L5 7Z',s.main,'#b0a674',.75);
      path('M-9 0 Q-12 -5 -5 -13 L3 -14 L4 4Z',s.hi);
      path('M0 -14 L58 -11 L64 -9 L57 -6 L7 -9Z',s.hi);
      rect(7,-17,3,23,s.lo,.7);rect(12,-16,2,22,s.mid,.8);
      for(let y of [-12,-7,-2,3]){line([[16,y],[60,y*.82]],s.mid,1);line([[16,y+1.3],[56,y*.82+1]],s.hi,1)}
      line([[14,4.7],[60,4.3]],far?'#7c8064':'#a9ae8a',1);
      line([[4,-14],[4,4]],'#b7b899',1);
      rect(51,-13,6,8,'#235045',1);rect(52,-10,4,1.4,'#ffe3a2');rect(60,-13,3,18,s.mid,1);
     });
     return j
    }
    function shoulders(h,tilt,len=78){return at(h,tilt-90,len)}
    function jersey(h,s,p,side,number){
     let a= Math.atan2(s[0]-h[0],h[1]-s[1])/D;go(...h,a,side,dis(h,s)/78);
     path('M-18 -77 Q-1 -91 16 -80 Q25 -71 23 -50 L17 -31 L19 -15 L17 -6 L22 1 Q0 8 -23 3 L-20 -10 L-23 -14 L-21 -25 Q-28 -54 -26 -65 Q-25 -73 -18 -77Z',p.main);
     path('M-21 -67 L-10 -61 Q-15 -37 -7 -20 L-14 -19 L0 -12 L-14 -11 L8 1 L-21 3 L-19 -8 L-23 -14 L-20 -24 L-24 -49Z',p.mid);
     path('M16 -75 Q24 -71 22 -52 L15 -34 L16 -28 L10 -17 L15 -13 L7 -6 L16 -2 L20 0 Q13 -10 17 -16 L16 -30 L23 -47 Q27 -69 16 -75Z',p.wind);
     path('M-23 -70 Q-20 -80 -3 -84 Q15 -85 21 -70 Q-9 -80 -23 -65',p.hi);
     path('M-18 -21 L-13 -29 L2 -24 L-11 -24 L-5 -19 L-10 -14Z',p.mid);
     path('M-17 5 L-20 -43 L-16 -37 L-12 -1Z',p===gold?'#265245':'#c0ae67');
     if(number){
        lettering(number,-1,-32,38,'#21493c',-.9,900,'Impact',.88);
        path('M-14 -68L10 -68 L7 -65 L-14 -65Z','#79784a')
     }else{
       path('M-20 -68 Q-12 -50 -15 -34 L-7 -34 L-13 -30 L-9 -20 L-20 -26Z','#e38b20');
       for(let i=0;i<4;i++)line([[-9+i*3,-33],[1+i*3,-26]],'#ffdc645e',1.5);
       path('M5 -79 L18 -78 L16 -55 Z','#c66b22');
       path('M-13 -62 L-2 -63 L-2 -55 Q-4 -49 -7 -50 Q-14 -52 -13 -62Z','#224c40','#ffdf90',1);
       line([[-10,-59],[-9,-54],[-6,-59],[-5,-54]],'#efc75f',1)
     }
     line([[-18,-2],[-3,-1],[13,-4]],p===gold?'#e69a29':'#dddbc0',1.3);
     path('M-12 -83 Q1 -76 15 -80 L18 -76 Q-2 -71 -15 -79Z','#1c483f');
     back()
    }
    function arm(A,B,P,kit,far=false,glove=false){
     let skinp=far?shade(skin):skin, col=far?shade(kit):kit;
     along(A,B,L=>{
      line([[0,0],[L,0]],skinp.main,15);line([[9,4],[L,4]],skinp.mid,6);
      let a=L*.62;
      live('M-9 -11 Q8 -19 '+a+' -10 L'+(a-2)+' 11 Q11 15 -3 15 Q-17 14 -16 -1 Q-15 -8 -9 -11Z',col.main);
      poly([[-12,6],[a-11,5],[a,0],[a,10],[0,14],[-10,12]],col.mid);
      line([[-9,-10],[3,-13],[a-4,-10]],col.hi,2.3);
      line([[a-3,-10],[a-4,10]],'#2a5847',3.4);
      line([[a-6,-10],[a-7,10]],kit===gold?'#fff1a9':'#d8a358',1.6);
     });
     along(B,P,L=>{
      live('M-5 -6 Q9 -11 '+(L-14)+' -6 L'+L+' -5 L'+L+' 5 L'+(L-13)+' 6 Q8 12 -4 7 Q-10 3 -5 -6',skinp.main);
      poly([[-5,1],[L-3,2],[L,5],[11,8],[-4,6]],skinp.mid);
      line([[2,-7],[13,-7.7],[L-5,-5]],skinp.hi,1.45);
      if(glove||!far){rect(L-(glove?14:12),-7,glove?15:9,14,far?'#c1c7ad':'#f7f1d0',2);rect(L-8,-7,2,14,glove?'#1f493d':'#dd9f38')}
      if(!glove){ell(L+2,0,9.8,6.7,skinp.main);live('M'+L+' -4 l 4 -5 l 7 2 l-6 4Z',skinp.hi)}
     })
    }
    function glove(p,a,far){
     go(...p,a);
     let g=far?shade(linen):linen;
     path('M-11 -6 Q-3 -13 7 -10 Q14 -6 11 6 Q4 12 -6 10 Q-14 7 -11 -6Z',g.mid,'#605c40',1);
     for(let i=-2;i<=1;i++){rect(4.6*i,-9,4.3,15,g.main,2);rect(4.6*i,-7,4.2,5,g.hi,1.6);rect(4.6*i,-1,4.2,1.4,'#ae8c4e',.5)}
     rect(-9,6,16,3,'#164b3d',1);ell(7,1,4,8,g.hi);back()
    }
    function face(s,tilt,dir,helmet=false,look=0){
     let base=at(s,tilt-90,9),neck=at(base,tilt-90,14),pos=add(neck,[dir*7,-6]);
     line([s,add(pos,[-dir*6,6])],skin.mid,18);go(...pos,look*dir,dir,1);
     path('M-15 -13 Q-2 -26 12 -14 L15 -7 L15 0 L20 6 L16 8 L15 16 Q13 22 6 21 L-6 16 L-14 5 L-19 0Z',skin.main);
     path('M2 -13 L13 -11 L15 0 L20 6 L14 5 L9 14 L4 13 L7 4Z',skin.wind);
     path('M-15 -12 Q-12 -20 0 -19 L12 -11 L7 -8 L1 -5 L-3 8 L-10 11 L-16 1Z',skin.mid);
     path('M-3 5 Q0 13 9 11 L12 9 L16 10 L15 17 Q15 24 5 22 Q-8 19 -10 8 L-9 -2 L-4 -3Z','#301f19');
     path('M5 -3 L15 -2 L15 0 L6 0Z','#35251e');path('M8 1.8 L14 .9 L13 3.8 L10.5 3.6Z','#fff0be');dot([12.35,2.23],1.38,'#241914');dot([12.8,1.7],.37,'#faf2cc');line([[12,13],[15,13]],'#f2ac72',1.1);
     ell(-7,3.2,4.3,6.5,skin.wind);ell(-8,3.5,1.9,3.7,skin.main);
     if(!helmet){
      path('M-15 12 L-18 6 Q-24 -6 -19 -13 L-21 -16 L-16 -16 Q-14 -25 -2 -23 Q6 -28 13 -21 Q22 -22 19 -14 L16 -9 Q11 -8 3 -10 L-3 -5 L-5 3 L-8 -1 Q-14 -3 -13 8Z','#101f1c');
      path('M-18 -11 Q-14 -25 -3 -22 Q2 -26 10 -21 L16 -21 L12 -18 L-2 -17 L-12 -11Z','#2f4133');
      path('M-9 10 Q-1 23 10 21 L6 23 L0 21Z','#271c18');
      path('M-7 -14 Q4 -19 12 -17 M-18 -5 L-13 -10',null,'#4c5340',.94);
      path('M-15 -17 Q-6 -26 -2 -22 M5 -23 L13 -21',null,'#b18142',1.6);
     }else{
      path('M-24 -3 Q-26 -25 -8 -29 Q14 -34 19 -12 L20 -6 L34 -3 L34 0 L14 -1 L6 -1 L0 13 L-10 17 L-20 9Z',lg(-15,-27,4,16,'#336563','#183c3a','#0c2729'),'#071e1d',1.4);
      path('M-22 -11 Q-18 -29 1 -28 Q13 -27 17 -16 Q-1 -27 -22 -11Z','#588478');
      path('M-23 -7 Q-5 -10 19 -6 L35 -2 L32 -1 L16 -3 Q-5 -7 -22 -4Z','#efbe59');
      path('M8 -19 L16 -19 L15 -13 L12 -10 L9 -13Z','#efb94e');
      for(let z=0;z<3;z++){go(-12+z*5.3,-13-1.9*z,-31);rect(-1,-1.45,4.8,2.9,'#0b2929',1.3);line([[-1,1.45],[3.8,1.45]],'#507564',.65);back()}
      path('M2 -27 Q6 -20 4 -8',null,'#b5b67477',.8);
      path('M-22 -12 Q-24 -2 -17 7 L-15 10',null,'#82ab95',1);
      dot([-7,4],8,'#163231','#456253',1);dot([-7,4],2,'#bda96e');
      for(let y of [6,12,18])line([[0,y-4],[25,y-1],[26,y]],'#dece94',1.35);
      line([[-1,1],[10,22],[24,24],[27,6],[21,0]],'#ead8a1',1.65);
      line([[14,2],[16,22]],'#cbc49a',1.3);
      path('M-23 -9 Q-10 -31 9 -23',null,'#ffe9aa82',1.35)
     }
     back()
    }


    // Foot plant, mid-stance, toe-off, flight. The planted foot stays in world space.
    // Time is seconds; the camera and the players use the same simulation clock.
    const period=.552, plant=1.36;
    function track(t){return 104+184*t+23.03633*t*t}
    function runnerFoot(t,delay){
     const n=(t-plant-delay)/period, f=n-Math.floor(n);
     const t0=t-period*f,x0=track(t0)+35, stride=track(t0+period)-track(t0);
     const [x,y,a]=samp([
       [0,0,587,-7],[.08,0,588,0],[.24,0,588,0],[.34,3,577,24],
       [.41,1,564,56],[.52,-12,536,79],[.615,0,513,68],
       [.69,29,510,50],[.775,stride*.52,524,23],
       [.86,stride*.875,553,-2],[.937,stride+6,572,-14],[1,stride,587,-7]
     ],f);
     let lift=toeLevel(a);
     return [x0+x,Math.min(y,lift),a]
    }
    function toeLevel(a){return 600-12*cos(a*D)-(a<0?-8:27)*sin(a*D)}
    function drive(q){
     const r=(q+1)%1;
     return samp([[0,-20,55],[.11,-14,60],[.23,18,52],[.395,49,12],[.53,52,-5],[.645,39,4],[.8,10,35],[.94,-17,52],[1,-20,55]],r)
    }
    // belt and upper body, rear & front ankles, bowling and leading hand offsets
    const delivery=[
     [1.035,319,478,14,278,532,65,354,588,0,52,6,-24,55],
     [1.154,347,482,12,325,520,50,354,588,0,49,-1,5,45],
     [1.265,373,468,10,404,551,0,352,557,51,44,-8,27,29],
     [1.36,397,475,8,432,587,-7,356,534,64,42,-8,35,-5],
     [1.415,411,478,3,432,588,0,377,521,54,37,-4,40,-25],
     [1.485,428,456,-3,432,579,18,418,518,32,20,25,48,-52],
     [1.57,448,438,-9,432,560,23,473,506,18,-15,56,41,-69],
     [1.66,462,453,-14,441,570,14,506,518,8,-55,50,31,-78],
     [1.72,469,473,-15,451,588,0,523,538,-5,-74,31,28,-79],
     [1.78,478,479,-12,451,588,0,538,565,-13,-86,-1,48,-64],
     [1.837,487,473,-6,451,586,6,541,586,-7,-76,-45,71,-34],
     [1.887,496,469,5,455,580,20,540,588,0,-47,-76,67,9],
     [RELEASE,512,467,21,463,566,45,540,588,0,28,-86,39,59],
     [2.034,529,472,36,458,550,58,540,588,0,89,-14,-1,71],
     [2.12,548,476,46,456,517,76,540,588,0,49,67,-42,58],
     [2.23,575,479,41,506,515,76,540,588,0,-28,60,-58,43],
     [2.34,601,468,31,609,551,9,545,577,28,-55,39,-26,55],
     [2.40,617,470,24,648,570,-5,548,565,41,-51,41,5,46],
     [2.455,631,475,18,662,587,-6,552,554,50,-45,43,28,15],
     [2.531,647,484,15,662,588,0,575,529,58,-22,57,43,9],
     [2.68,678,471,11,662,588,0,662,543,27,23,61,17,54],
     [2.84,700,473,9,664,584,10,733,587,-7,43,41,-10,67],
     [2.98,709,479,8,667,580,19,733,588,0,40,53,-18,68],
     [3.24,718,472,5,678,588,0,733,588,0,19,78,-10,78],
     [3.52,723,473,5,678,588,0,733,588,0,12,79,-9,77],
     [3.95,728,477,9,678,588,0,733,588,0,18,76,-16,73]
    ];
    function bowlingPose(t){
     const f=((t-plant)/period+4)%1;
     let x=track(t),y=476+8.1*cos(T*(2*f-.275));
     let run=[x,y,13.5+1.85*sin(T*f),...runnerFoot(t,0),...runnerFoot(t,period/2),...drive(f),...drive(f+.5)];
     let fin=samp(delivery,t),w=step(1.095,1.35,t);
     let [hx,hy,angle,ax,ay,aa,bx,by,ba,rx,ry,lx,ly]=run.map((v,i)=>lerp(v,fin[i],w));
     const h=[hx,hy],s=shoulders(h,angle);
     const reach=step(1.49,1.92,t)-step(2.04,2.42,t);
     const A=add(s,[-5-3*cos(T*f)*(1-w),1-8*reach]),B=add(s,[8,1+5*reach]);
     // Straight overarm delivery. A continuous arc keeps the hand moving through release.
     const a=samp([[1.68,144],[1.74,166],[1.805,197],[1.884,237],[RELEASE,288],[2.034,351],[2.118,410],[2.205,465]],t)[0];
     const arc=step(1.678,1.805,t)*(1-step(2.04,2.15,t));
     const P=add(A,mix([rx,ry],polar(a,89),arc)),Q=add(B,[lx,ly]);
     const K=mix(knee(A,P,44,45,1),mix(A,P,.49),arc),J=knee(B,Q,43,44,1);
     const ballp=at(P,Math.atan2(P[1]-K[1],P[0]-K[0])/D,8);
     return {h,s,angle,A,B,P,Q,K,J,foot:[ax,Math.min(ay,toeLevel(aa))],fore:[bx,Math.min(by,toeLevel(ba))],aa,ba,ballp}
    }

    // Fine earth curls backwards off a planting spike or skids ahead from the bounce.
    function dirt(x,age,power,dir){
     if(age<=0||age>.52)return;
     let u=age/.52,g=rng(229+Math.round(x));c.save();
     c.globalAlpha=power*.42*step(0,.045,age)*(1-smooth(u));
     for(let j=0;j<6;j++){
       let px=x+dir*(9*g()+u*(22+g()*51)-3),py=598-(6+g()*18)*u;
       glow(px,py,7+15*u,'#ffdfa2aa','#ffdb9200')
     }
     for(let j=0;j<16;j++){
       let w=u/(.36+g()*.64), speed=g(),h=g(),r=.4+g()*1.35,spread=g();
       if(w>1) continue;
       let px=x+dir*((speed-.33)*83*w+4*spread),py=598-(6+30*h)*w*(1-w)*4;
       c.globalAlpha=clamp(power*.86*(1-w));
       ell(px,py,1.25*r,.87*r,j%4===1?'#955b2e':'#ffe3ab')
     }back()
    }
    function scuffs(t){
     for(let [x,start,p] of [[432,1.373,.28],[451,1.726,.36],[539,1.85,.62],[664,2.46,.26],[732,2.85,.15]])dirt(x,t-start,p,-1);
     dirt(1174,t-3.015,.25,1)
    }
    function playerShadow(x,y,w,k=1){
     go(x,y,0,k,1);ell(0,0,w,7,'#422f1b2e');ell(-4,-1,w*.68,4,'#3b241b44');back()
    }
    function bowler(t,pose){
     let {h,s,angle,A,B,P,Q,K,J,foot,fore,aa,ba,ballp}=pose;
     playerShadow(h[0]-8,601,76);
     for(let p of [foot,fore]){c.save();c.globalAlpha=clamp((p[1]-515)/74);ell(p[0]+6,600,22,3.3,'#49301c75');back()}
     arm(B,J,Q,linen,true);
     leg(add(h,[6,-1]),fore,ba,1,linen,true);
     leg(add(h,[-4,0]),foot,aa,1,linen);
     jersey(h,s,linen,1,'7');
     face(s,angle,1,false,lerp(6,-5,step(1.4,1.94,t))+step(2,2.45,t)*10);
     arm(A,K,P,linen,false);
     if(t<RELEASE){ball(...ballp,45+t*150,.9);
       go(...P,Math.atan2(P[1]-K[1],P[0]-K[0])/D);
       path("M-2 -5 Q2 -10 9 -8 L10 -6 Q5 -6 5 -3 L3 0 L6 4 L3 6 L-3 4Z",skin.mid);
       path("M-2 -6 Q6 -11 11 -7 M1 -4 Q6 -7 11 -5",null,skin.hi,2.15);back()}
    }
    const BAT=[
     // time, belt, torso tilt, left ankle, pivot on right toe, gloves, bat
     [0,1317,478,-18,1274,588,0,0,1289,484,44],
     [.29,1316,482,-21,1274,588,0,0,1285,492,56],
     [.42,1316,482,-21,1274,588,0,0,1284,492,56],
     [.86,1316,478,-18,1274,588,0,0,1288,483,34],
     [1.18,1315,483,-23,1274,588,0,0,1284,492,56],
     [1.24,1315,483,-23,1274,588,0,0,1284,492,56],
     [1.58,1317,480,-21,1274,588,0,0,1287,479,35],
     [1.95,1320,474,-15,1275,586,0,1,1294,458,-1],
     [2.29,1321,472,-13,1274,583,3,1,1301,445,-29],
     [2.58,1319,473,-15,1264,573,3,0,1303,434,-53],
     [2.77,1306,474,-19,1234,571,-6,3,1291,423,-69],
     [2.89,1289,477,-24,1200,579,-12,9,1269,422,-67],
     [3.01,1271,481,-28,1185,587,-5,18,1243,437,-34],
     [3.12,1258,484,-33,1185,588,0,27,1211,453,16],
     [3.22,1251,485,-36,1185,588,0,34,1187,465,56],
     [3.31,1247,486,-37,1185,588,0,38,1171,468,83],
     [HIT,1246,486,-37,1185,588,0,40,1159,466,102],
     [3.475,1245,485,-36,1185,588,0,41,1142,456,127],
     [3.55,1245,482,-31,1185,588,0,43,1137,426,165],
     [3.64,1248,478,-24,1185,588,0,44,1151,392,201],
     [3.76,1255,473,-16,1185,588,0,44,1196,347,245],
     [3.913,1260,465,-8,1185,588,0,42,1247,336,319],
     [4.08,1263,466,-8,1185,588,0,38,1253,341,349]
    ];
    function batPose(t){
     const [x,y,a,fx,fy,fa,heel,gx,gy,ang]=samp(BAT,t),h=[x,y],s=shoulders(h,a,78),gr=[gx,gy];
     const rear=add([1319,600],[-(-28*cos(heel*D)+11*sin(heel*D)),-(28*sin(heel*D)+11*cos(heel*D))]);
     return {h,s,a,front:[fx,Math.min(fy,toeLevel(fa))],rear,fa,ra:heel,gr,ang}
    }
    function willow(g,a){
     go(...g,a);
     rect(-24,-3.6,67,7.2,'#143734',3);
     rect(-24,-4.3,4,8.6,'#eab34d',1);
     for(let i=-18;i<31;i+=4)line([[i,-2.7],[i+1.5,2.7]],'#47806a',1.5);
     path('M24 -4 L33 -5 Q39 -10.8 46 -10.8 L116 -12 Q123 -12 123 -7 L123 8 Q123 12 116 12 L47 11 Q38 10.5 33 5 L24 4Z',lg(0,-11,0,12,'#fff2bb','#f6d88f','#cf8c3c'),'#9d5a29',1.1);
     path('M34 0 L43 -6 L121 -8 L121 1 L44 4Z','#ffecab');
     path('M39 -9 L70 -10 L61 -2 L51 2 L66 9 L43 8 L35 0Z','#194537');
     path('M54 -9 L74 -10 L68 -6 L45 -2Z','#cf4326');
     line([[70,7],[113,6]],'#b9833c',1.35);line([[70,4],[116,3]],'#bd864330',1.5);
     // Grain in the willow, plus a bevel along the toe.
     for(let i=0;i<5;i++){
      let h=-6+2.34*i;
      line([[65+3*(i%3),h],[96,h-.5],[113,h-1]],'#ab5a261f',.54)
     }
     line([[66,-9.8],[117,-11.1],[121,-10]],'#fff2c4',1.6);
     rect(114,-11,3,21,'#104239');rect(118,-10.5,1.8,21,'#cf5638');back()
    }
    function batter(t,pose){
     let {h,s,a,front,rear,fa,ra,gr,ang}=pose;
     const A=add(s,[10,4]),B=add(s,[-11,2]);
     let p=at(gr,ang,14),q=at(gr,ang,-6);
     let b=knee(B,q,45,46,1),k=knee(A,p,45,46,-1);
     const guiding=samp([[1.5,1248,434],[2.25,1248,417],[2.71,1235,406],[2.88,1210,410],[3.08,1164,416],[3.36,1142,421],[3.48,1139,420],[3.57,1149,401],[3.66,1177,387],[3.76,1215,370],[3.91,1255,362]],t);
     b=mix(b,guiding,step(1.47,2.42,t));
     const drive=samp([[1.92,1347,439],[2.38,1354,420],[2.72,1331,412],[2.88,1312,403],[3.01,1275,415],[3.13,1248,443],[3.26,1226,457],[HIT,1204,462],[3.46,1195,462],[3.55,1189,442],[3.67,1191,401],[3.88,1234,382]],t);
     k=mix(k,drive,step(1.74,2.24,t)*(1-step(3.55,3.7,t)));
     playerShadow((front[0]+rear[0])/2,602,106);playerShadow(front[0]-5,600,32,1-prog(0,19,588-front[1])*.8);playerShadow(rear[0]-17,601,28);
     leg(add(h,[10,-1]),rear,ra,-1,jade,true,true,63);
     leg(add(h,[-8,1]),front,fa,-1,jade,false,true,63);
     arm(B,b,q,gold,true,true);
     jersey(h,s,gold,-1);
     const incline=samp([[0,6],[1.2,8],[1.95,1],[2.26,6],[2.78,21],[3.24,30],[3.4,32],[3.55,24],[3.86,-7]],t)[0];
     face(s,a,-1,true,incline);
     willow(gr,ang);
     glove(q,ang,true);
     arm(A,k,p,gold,false,true);
     glove(p,ang,false)
    }
    const launch=bowlingPose(RELEASE).ballp,ground=[961,590],strike=batPose(HIT);
    const impact=at(at(strike.gr,strike.ang,88),strike.ang+90,11.65);
    const contact=at(impact,strike.ang+90,9.85);
    function flight(t){
     if(t<=RELEASE)return launch;
     if(t>HIT){let u=t-HIT;return[contact[0]-1110*u-1060*u*u,contact[1]-430*u-185*u*u]}
     if(t<=BOUNCE){
       let q=prog(RELEASE,BOUNCE,t),u=(q+.125*(1-Math.exp(-22*q)))/1.125;
       return [lerp(launch[0],ground[0],u),lerp(launch[1],ground[1],u)-113*u*(1-u)]
     }
     let q=prog(BOUNCE,HIT,t),u=q*(1.46-.46*q);
     return [lerp(ground[0],contact[0],u),lerp(ground[1],contact[1],u)-66*u*(1-u)]
    }
    function flyingBall(t){
     if(t<RELEASE)return;
     let p=flight(t);
     dirt(ground[0],t-BOUNCE,1.06,1);
     const v=clamp((p[1]-290)/300);
     ell(p[0]+2*(1-v),600,19-8*v,3,'rgba(52,25,12,'+(.035+.29*v**3)+')');
     if(v>.84)ell(p[0],599.7,8*v,1.85,'rgba(72,32,10,'+(.31*prog(.84,1,v)**2)+')');
     // A tapered trace drawn as a single path with no overlapping segments.
     let end=Math.max(t>HIT?HIT:RELEASE,t-lerp(.092,.05,step(BOUNCE,HIT,t)));
     if(t>end+.004){
      let head=[],tail=[];
      for(let j=0;j<=16;j++){
       const q=lerp(end,t,j/16),f=flight(q),v=sub(flight(Math.min(t,q+.001)),flight(Math.max(q-.001,end)));
       const a=Math.atan2(v[1],v[0])/D+90,half=(.1+4.8*(j/16)**1.2);
       head.push(at(f,a,half));tail.unshift(at(f,a,-half))
      }
      poly(head.concat(tail),lg(...flight(end),...p,'#ffca6f00','#fab15138','#f25c2b9e'))
     }
     glow(...p,22,'#ff804740','#f5471400');
     // Spin decelerates in proportion to the visual time ramp, then reverses on the drive.
     let roll=45+RELEASE*150+(p[0]-launch[0])*1.18;
     const compression=.055*Math.exp(-sq((t-BOUNCE)/.015));
     go(...p,0,1+compression,1-compression);
     ball(0,0,roll,.90+.10*step(RELEASE,RELEASE+.15,t));back()
    }


    // Project the moving limbs on the turf beneath the two banks of lamps.
    function castShadow(p,isBat){
     const h=p.h,foot=p.foot||p.front,fore=p.fore||p.rear;
     const side=isBat?-1:1,len=isBat?63:65;
     for(let dir of [-1,1]){
      let map=([x,y])=>[x+(G-y)*dir*.62,G+(G-y)*.080];
      let a=map(h),b=map(p.s);
      c.save();c.globalAlpha=dir*side>0?.32:.51;
      const ink=lg(h[0],G,h[0]+dir*170,G+20,'#3c271738','#3f301823','#73452b04');
      line([a,b],ink,6.9);
      ell(...map(at(p.s,(p.a||p.angle)-90,29)),14,3.5,ink);
      for(const end of [foot,fore]){
       let mid=knee(h,end,len,len-1,-side);
       line([map(end),map(mid),a],ink,3)
      }
      if(isBat)line([map(p.gr),map(at(p.gr,p.ang,121))],ink,3);
      back()
     }
    }
    function pennants(t){
     function flag(x,y,w,h,k,flip,ink){
       go(x,y,0,flip,1);
       const bend=u=>h*u*(.128*sin(4*t-5*u+k)+.062*sin(8*t-7.5*u+k));
       let top=[],bot=[],ray=[];
       for(let i=0;i<=12;i++){
        const u=i/12,r=bend(u);
        let px=w*u*(1+.048*cos(3.8*t+k));
        top.push([px,r+(k===0?0:u*h*.5)]);
        bot.unshift([px,h+r-(k===0?0:u*h*.5)]);
        ray.push([px,top[i][1]+.9])
       }
       if(k===0) top.push([w*.73,h*.5+bend(.73)]);
       poly(top.concat(bot),ink);
       line(ray,'#ffe29991',.89);back()
     }
     flag(801,201,37,15,0,1,'#e3a74d');
     for(let side of [-1,1])for(let i=0;i<3;i++)flag(800+side*(87+i*74),277+13*i,23,10,1+i+.4*side,side,i%2?'#c08046':'#e0ba6c')
    }
    function atmosphere(t,f){
     for(let z=0;z<68;z++){
       let x=(z*497.7)%1680-40,y=400+(z*67)%92-46*sq((x-800)/800);
       let gl=Math.max(0,cos(z*1.726+t*2.6))**14;
       if(gl>.07){c.save();c.globalAlpha=gl*(.66-.35*f);dot([x,y],1.4+1.5*f,"#ffebad");glow(x,y,7+4*f,"#ffe9a099","#fbe99900");back()}
     }
     for(let z=0;z<68;z++){
       let drift=sin(z*2.63+t*.88),d=cos(z*.81+t*1.35);
       let y=172+z*79.3%291+8*drift-t*6;
       let x=(z%2)?200+y*.43:1400-y*.43;x+=-152+z*187.63%290+12*d+t*12;
       const a=Math.max(0,sin(8*z+1.6*t))*.32;
       if(a>.04){c.save();c.globalAlpha=a;dot([x,y],.52+(z%5)*.23,'#ffe8a4');back()}
     }
    }
    function softFocus(){
     const done=newLayer(1656,690);
     c.filter='blur(2.2px)';c.drawImage(arena,0,0,1656,690);
     return done()
    }
    function camera(t){
     const ratio=W/H,slim=1-step(.83,1.4,ratio);
     // One travelling shot. Pull back to include the batter, then follow the delivery in.
     const [cx,z,baseline]=samp([
      [0,257,1.66,.692],[.4,369,1.55,.688],[.89,590,1.194,.674],
      [1.36,790,.989,.659],[1.69,837,.993,.656],[1.96,885,1.041,.668],
      [2.21,937,1.113,.679],[2.53,1012,1.25,.686],[2.79,1069,1.393,.698],
      [3.06,1121,1.641,.711],[3.4,1154,1.904,.711],[3.69,1160,1.922,.718],[4.09,1162,1.961,.71]
     ],t);
     const [tx,tz]=samp([[0,151,1.16],[.68,304,1.09],[1.43,463,1.02],[1.8,584,.97],
      [1.96,640,.956],[2.28,800,.92],[2.64,962,.891],[2.94,1099,.938],[3.24,1184,1.11],[3.47,1206,1.16],[4.11,1210,1.16]],t);
     const scale=lerp(Math.min(H/800,W/1422)*z,Math.min(H/857,W/348)*tz,slim);
     return {center:lerp(cx,tx,slim),scale,base:H*(baseline-.045*slim),slim};
    }
    // Full-screen light, film grain and the point of contact depend only on the canvas size: made once per size.
    let fixed=null;
    function fixedLight(){
     const lock=camera(HIT),r=Math.hypot(W/2,H/2);
     return {
      night:vg(0,H,'#051416','#0b2721','#071d19'),
      foot:vg(H*.728,H,'#01110f00','#041d18c2','#061916'),
      vignette:rg(W*.5,H*.505,r,'#00120900',[.61,'#00120900'],'#00100f82'),
      grain:c.createPattern(grain,'repeat'),
      spot:[W/2+(impact[0]-lock.center)*lock.scale,lock.base+(impact[1]-G)*lock.scale]
     }
    }
    // hole: radius of the window already open onto the page; everything inside it is erased after drawing
    function scene(t,hole){
     const {center,scale,base,slim}=camera(t);
     const screenWidth=W/scale;
     // Can any of this area (generous bounds, shadows included) end up on the screen?
     const seen=(x,y,X,Y)=>{
      if(X<center-screenWidth/2||x>center+screenWidth/2)return false;
      const far=Math.max(...[x,X].flatMap(p=>[y,Y].map(q=>Math.hypot(W/2+(p-center)*scale-fixed.spot[0],base+(q-G)*scale-fixed.spot[1]))));
      return far>hole-4
     };
     rect(0,0,W,H,fixed.night);
     c.save();c.translate(W/2,base);c.scale(scale,scale);c.translate(-center,-G);
     // The terraces travel more slowly than the players. Rack focus as the ball skids on.
     let focus=step(2.28,3.42,t)+.54*(1-step(.14,1.31,t));
     let k=Math.max(screenWidth/1940,lerp(.98,screenWidth/1450,.43));
     let skyW=k,skyY=lerp(.96,k,.82);
     go(center+(800-center)*.54,525,0,skyW,skyY);
     c.drawImage(arena,-1200,-925,2400,1000);
     if(focus>.001){
      c.save();c.globalAlpha=focus*.92;c.drawImage(softArena,-1200,-925,2400,1000);back()
     }
     c.translate(-800,-525);
     c.save();c.globalAlpha=1-focus*.81;pennants(t);back();
     atmosphere(t,focus);back();
     // Continue the outfield beyond the matte for ultrawide windows.
     if(screenWidth>1530){let w=screenWidth/2;rect(center-w,525,screenWidth,630,vg(525,856,'#899951','#526f3d','#244a34','#09241f'))}
     c.drawImage(turf,-400,482,2400,690);
     const bowling=bowlingPose(t),batting=batPose(t);
     const bowlerSeen=seen(bowling.h[0]-330,250,bowling.h[0]+330,640),batterSeen=seen(970,250,1590,640);
     if(bowlerSeen)castShadow(bowling,false);
     if(batterSeen)castShadow(batting,true);
     if(seen(300,480,480,620))stumps(390,591);
     if(seen(1324,480,1504,630))stumps(1414,600);
     scuffs(t);
     if(bowlerSeen)bowler(t,bowling);
     if(batterSeen)batter(t,batting);
     flyingBall(t);back();
     rect(0,0,W,H,fixed.foot);
     rect(0,0,W,H,fixed.vignette);
     c.save();c.globalAlpha=.43;c.fillStyle=fixed.grain;c.fillRect(0,0,W,H);back();
    }

    function drawFrame(t){
     c=output;c.setTransform(1,0,0,1,0,0);c.lineCap='round';c.lineJoin='round';
     if(!fixed)fixed=fixedLight();
     const spot=fixed.spot,u=prog(HIT,END,t),burst=1-(1-prog(0,.33,u))**2.6;
     const dist=Math.hypot(Math.max(spot[0],W-spot[0]),Math.max(spot[1],H-spot[1]));
     const radius=(H*.0018+dist*(.062*u+.938*smooth(u)))*1.018;
     scene(t,t<HIT?0:radius);
     if(t<HIT)return;
     // The light starts at the actual point of contact. Keep the seam and blade visible.
     go(...spot);
     if(burst<1){
       c.globalAlpha=1-burst;
       glow(0,0,H*(.043+.09*burst),'#fffedbbe','#ffdc6c44','#ffbd2a00');
       dot([0,0],H*.0052,'#fffbdc');
       for(const [a,l] of [[-114,.049],[-60,.031],[-24,.062],[39,.034],[86,.046],[127,.027]]){
         let x=H*(.007+burst*l*2.7);
         go(0,0,a);
         poly([[x,0],[x+H*.01,H*.0023],[x+l*H*(1+burst),0],[x+H*.01,-H*.0023]],'#fff5be');back()
       }
     }
     // Two fine rows of stitching on the expanding ring echo the cricket ball.
     c.globalAlpha=step(.025,.14,u)*(1-step(.15,.78,u));
     const outer=radius+H*(.007+.028*ease(u));
     dot([0,0],outer,null,'#ffde95',Math.max(.75,H*.0012));
     c.rotate(u*.56);c.setLineDash([H*.007,H*.011]);
     dot([0,0],outer-H*.007,null,'#f7cf80',Math.max(.75,H*.00165));
     back();
     // Open a circular window through the canvas, centred on the point of contact.
     c.save();
     c.globalCompositeOperation='destination-out';
     dot(spot,radius,'#000');
     back();
     dot(spot,radius,null,'rgba(248,218,153,'+(.95*(1-u))+')',Math.max(H*.005*(1-u),1));
     return [spot[0]/W,spot[1]/H,radius/H];
    }

    arena = buildArena();
    softArena = softFocus();
    turf = buildPitch();
    grain = makeGrain();
    return { resize, draw: drawFrame };
  }
})();
