// The winner's banners (31 Dec 2026), the same file in all four apps: when a chase is won or lost, three cloth banners
// unroll from brass rods on a clubhouse wall, sway, and come to rest. winnerBanner.show(box, { c1, c2, code, logo }, move)
(() => {
  const END = 9000, rgb = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
  const mix = (a, b, k) => { const x = rgb(a), y = rgb(b); return `#${x.map((v, i) => Math.round(v + (y[i] - v) * k).toString(16).padStart(2, "0")).join("")}`; };
  const light = (h) => { const [r, g, b] = rgb(h); return (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255; };
  const far = (a, b) => Math.hypot(...rgb(a).map((v, i) => v - rgb(b)[i]));
  const clamp = (v) => Math.min(1, Math.max(0, v)), out = (k) => 1 - (1 - clamp(k)) ** 3, both = (k) => { k = clamp(k); return k * k * (3 - 2 * k); };
  const sheet = (w, h) => { const c = document.createElement("canvas"); c.width = w; c.height = h; return [c, c.getContext("2d", { willReadFrequently: false })]; };
  let seed = 7; const rand = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const brass = (x, x0, y0, x1, y1) => { const g = x.createLinearGradient(x0, y0, x1, y1); [[0, "#8a6420"], [.22, "#e8cd82"], [.45, "#b98a30"], [.7, "#f3dfa0"], [1, "#7f5a1a"]].forEach((s) => g.addColorStop(...s)); return g; };

  // ---- cloth: threads one by one, so it stays woven when you look closely
  let weaveTile = null;
  function weave() {
    if (weaveTile) return weaveTile; seed = 7;
    const [c, x] = sheet(256, 256), d = x.createImageData(256, 256), warp = Array.from({ length: 128 }, () => rand() - .5), weft = Array.from({ length: 128 }, () => rand() - .5);
    for (let j = 0; j < 256; j++) for (let i = 0; i < 256; i++) {
      const a = i >> 1, b = j >> 1, over = (a + b) % 4 < 2, edge = over ? (i & 1) : (j & 1), v = (over ? warp[a] : weft[b]) * 34 + (edge ? -15 : 13) + (over ? 5 : -5) + (rand() - .5) * 16, k = (j * 256 + i) * 4;
      d.data[k] = d.data[k + 1] = d.data[k + 2] = v > 0 ? 255 : 0; d.data[k + 3] = Math.min(70, Math.abs(v) * 1.15);
    }
    x.putImageData(d, 0, 0); return (weaveTile = c);
  }
  function finishCloth(x, w, h) {  // worn, not flat: soft uneven dye, then the weave
    x.save(); x.globalCompositeOperation = "source-atop"; seed = 31;
    for (let i = 0; i < 46; i++) { const r = w * (.12 + rand() * .3), px = rand() * w, py = rand() * h, g = x.createRadialGradient(px, py, 0, px, py, r), t = rand() > .5 ? "255,255,255" : "0,0,0"; g.addColorStop(0, `rgba(${t},.05)`); g.addColorStop(1, `rgba(${t},0)`); x.fillStyle = g; x.fillRect(px - r, py - r, 2 * r, 2 * r); }
    x.fillStyle = x.createPattern(weave(), "repeat"); x.fillRect(0, 0, w, h); x.restore();
  }
  // a thread-filled shape: base colour, slanted stitches inside it, a raised edge
  function stitched(x, path, base, hi, lo, angle, step, box) {
    x.save(); x.shadowColor = "rgba(0,0,0,.42)"; x.shadowBlur = 5; x.shadowOffsetX = 1.5; x.shadowOffsetY = 3; x.fillStyle = base; path(); x.fill(); x.restore();
    x.save(); path(); x.clip(); const [cx, cy, r] = box; x.translate(cx, cy); x.rotate(angle); x.lineWidth = step * .46;
    for (let k = -r; k < r; k += step) { x.strokeStyle = (Math.round(k / step) & 1) ? hi : lo; x.globalAlpha = .5; x.beginPath(); x.moveTo(k, -r); x.lineTo(k, r); x.stroke(); } x.restore();
  }
  function wreath(x, cx, cy, r, s, dark) {
    const [base, hi, lo] = dark ? ["#80590f", "#b48a35", "#563a06"] : ["#d2a647", "#f7e2a0", "#a2782a"];
    x.save(); x.translate(cx, cy);
    for (const side of [-1, 1]) {
      x.save(); x.scale(side, 1); x.lineCap = "round"; x.strokeStyle = lo; x.lineWidth = 5 * s; x.beginPath(); x.arc(0, 0, r, Math.PI * .47, -Math.PI * .36, true); x.stroke(); x.strokeStyle = hi; x.lineWidth = 1.6 * s; x.stroke();
      for (let i = 0; i < 12; i++) {
        const a = Math.PI * .45 - i * Math.PI * .8 / 11.4, z = s * (1.06 - i * .03);
        for (const o of [-1, 1]) {
          x.save(); x.translate(Math.cos(a) * r, Math.sin(a) * r); x.rotate(a + o * .58);
          const leaf = () => { x.beginPath(); x.moveTo(0, 0); x.bezierCurveTo(10 * z, -8 * z, 9 * z, -26 * z, 0, -37 * z); x.bezierCurveTo(-9 * z, -26 * z, -10 * z, -8 * z, 0, 0); };
          stitched(x, leaf, base, hi, lo, .7 * o, 3, [0, -16 * z, 26 * z]); x.strokeStyle = lo; x.lineWidth = 1.3; x.beginPath(); x.moveTo(0, -2 * z); x.lineTo(0, -28 * z); x.stroke(); x.restore();
        }
      }
      x.restore();
    }
    const bow = () => { x.beginPath(); x.moveTo(0, r - 3 * s); x.bezierCurveTo(-14 * s, r - 20 * s, -34 * s, r - 12 * s, -30 * s, r + 6 * s); x.bezierCurveTo(-24 * s, r + 14 * s, -8 * s, r + 4 * s, 0, r + 2 * s); x.bezierCurveTo(8 * s, r + 4 * s, 24 * s, r + 14 * s, 30 * s, r + 6 * s); x.bezierCurveTo(34 * s, r - 12 * s, 14 * s, r - 20 * s, 0, r - 3 * s); };
    stitched(x, bow, base, hi, lo, .5, 3, [0, r, 44 * s]); x.restore();
  }
  function crest(x, t, cx, cy, r) {
    x.save(); x.shadowColor = "rgba(0,0,0,.5)"; x.shadowBlur = 12; x.shadowOffsetY = 5; x.fillStyle = brass(x, cx - r, cy - r, cx + r, cy + r); x.beginPath(); x.arc(cx, cy, r + 13, 0, 7); x.fill(); x.restore();
    x.lineWidth = 11; for (let a = 0; a < 200; a++) { x.strokeStyle = a & 1 ? "rgba(255,238,180,.55)" : "rgba(92,62,10,.42)"; x.lineWidth = (r + 8) * Math.PI * 2 / 200 * .62; const q = a / 200 * Math.PI * 2; x.beginPath(); x.moveTo(cx + Math.cos(q) * r, cy + Math.sin(q) * r); x.lineTo(cx + Math.cos(q + .035) * (r + 13), cy + Math.sin(q + .035) * (r + 13)); x.stroke(); }
    x.save(); x.beginPath(); x.arc(cx, cy, r, 0, 7); x.fillStyle = "#fff"; x.fill(); x.clip();
    if (t.pic) { const w = t.pic.naturalWidth, h = t.pic.naturalHeight, k = 2 * r / Math.min(w, h) * 1.01; x.imageSmoothingQuality = "high"; x.drawImage(t.pic, cx - w * k / 2, cy - h * k / 2, w * k, h * k); }
    else { x.fillStyle = light(t.c1) > .55 ? "#26231a" : t.c1; x.font = `800 ${r * .86}px 'Big Shoulders Display', sans-serif`; x.textAlign = "center"; x.textBaseline = "middle"; x.fillText(t.code, cx, cy + 5); }
    const g = x.createRadialGradient(cx, cy, r * .82, cx, cy, r); g.addColorStop(0, "rgba(0,0,0,0)"); g.addColorStop(1, "rgba(0,0,0,.28)"); x.fillStyle = g; x.fillRect(cx - r, cy - r, 2 * r, 2 * r); x.restore();
  }
  function outline(x, W, H, k, main, fringe) {  // the banner's shape, k inside its edge
    const side = H - fringe - (main ? 150 : 40), tip = main ? H - fringe - 12 : H - fringe - 190; x.beginPath(); x.moveTo(k, k ? k + 26 : 0); x.lineTo(W - k, k ? k + 26 : 0); x.lineTo(W - k, side - k * (main ? .55 : 1.4)); x.lineTo(W / 2, tip - k * 1.15); x.lineTo(k, side - k * (main ? .55 : 1.4)); x.closePath(); return { side, tip };
  }
  function banner(t, main) {
    const W = 1024, H = 2048, [c, x] = sheet(W, H), base = main ? t.c1 : t.c2, other = main ? t.c2 : t.c1, F = main ? 74 : 60, pale = light(base) > .52, M = 10;
    // the fringe hangs below the cloth: single threads, each a little different
    const s = outline(x, W, H, 0, main, F); seed = 91; x.lineCap = "round";
    for (let i = M; i < W - M; i += 5) { const q = Math.abs(i - W / 2) / (W / 2), y = s.tip + (s.side - s.tip) * q, len = F * (.78 + rand() * .2), dx = (rand() - .5) * 5; x.strokeStyle = ["#e3bf65", "#b98a30", "#f1d78f", "#9c7022"][Math.floor(rand() * 4)]; x.lineWidth = 4.4; x.beginPath(); x.moveTo(i, y - 10); x.quadraticCurveTo(i, y + len * .5, i + dx, y + len); x.stroke(); }
    x.save(); outline(x, W, H, 0, main, F); x.clip(); const g = x.createLinearGradient(0, 0, 0, H); g.addColorStop(0, mix(base, "#ffffff", .05)); g.addColorStop(1, mix(base, "#17140c", .1)); x.fillStyle = g; x.fillRect(0, 0, W, H);
    const seam = (y, h, w0 = 0, w1 = W) => { x.save(); x.shadowColor = "rgba(0,0,0,.35)"; x.shadowBlur = 6; x.shadowOffsetY = 3; x.fillStyle = other; x.fillRect(w0, y, w1 - w0, h); x.restore(); };
    if (main) { seam(176, 40); seam(234, 11); }
    else { x.save(); x.shadowColor = "rgba(0,0,0,.4)"; x.shadowBlur = 10; x.fillStyle = other; x.fillRect(W / 2 - 150, 0, 300, H); x.restore(); for (const e of [-172, 154]) { x.fillStyle = brass(x, 0, 0, 0, H); x.fillRect(W / 2 + e, 0, 18, H); x.fillStyle = "rgba(60,38,0,.35)"; for (let y = 0; y < H; y += 7) x.fillRect(W / 2 + e, y, 18, 2.6); } }
    x.restore();
    // a corded gold edge and a run of hand stitches inside it
    x.save(); outline(x, W, H, 0, main, F); x.clip(); x.lineJoin = "round"; x.lineWidth = 58; x.strokeStyle = "rgba(0,0,0,.24)"; outline(x, W, H, 2, main, F); x.stroke(); x.lineWidth = 48; x.strokeStyle = brass(x, 0, 0, W, H); x.stroke();
    x.lineWidth = 48; x.setLineDash([4, 6]); x.strokeStyle = "rgba(74,48,4,.2)"; x.stroke(); x.setLineDash([]); x.restore();
    x.lineJoin = "round"; x.lineWidth = 5.5; x.setLineDash([22, 15]); x.save(); x.translate(1, 3); outline(x, W, H, 54, main, F); x.strokeStyle = "rgba(0,0,0,.35)"; x.stroke(); x.restore(); outline(x, W, H, 54, main, F); x.strokeStyle = pale ? "rgba(70,50,8,.72)" : "rgba(255,248,225,.8)"; x.stroke(); x.setLineDash([]);
    if (main) {
      wreath(x, W / 2, 830, 344, 2.1, pale); crest(x, t, W / 2, 830, 246);
      x.font = "800 176px 'Big Shoulders Display', sans-serif"; x.textAlign = "center"; x.textBaseline = "alphabetic";
      x.save(); x.shadowColor = "rgba(0,0,0,.45)"; x.shadowBlur = 5; x.shadowOffsetY = 5; x.fillStyle = pale ? "#2b2413" : "#fbf4df"; x.fillText("WINNERS", W / 2, 1492); x.restore();
      const [tc, tx] = sheet(W, 240); tx.font = x.font; tx.textAlign = "center"; tx.fillText("WINNERS", W / 2, 190); tx.globalCompositeOperation = "source-in"; tx.fillStyle = pale ? "rgba(150,122,60,.34)" : "rgba(120,92,40,.3)"; const [hc, hx] = sheet(W, 240); hx.strokeStyle = "#000"; hx.lineWidth = 2.4; for (let i = -240; i < W; i += 6) { hx.beginPath(); hx.moveTo(i, 240); hx.lineTo(i + 90, 0); hx.stroke(); }
      tx.fillRect(0, 0, W, 240); tx.globalCompositeOperation = "destination-in"; tx.drawImage(hc, 0, 0); x.drawImage(tc, 0, 1302);
      const bar = () => { x.beginPath(); x.moveTo(W / 2 - 190, 1562); x.quadraticCurveTo(W / 2, 1552, W / 2 + 190, 1562); x.quadraticCurveTo(W / 2, 1584, W / 2 - 190, 1562); }; stitched(x, bar, pale ? "#80590f" : "#d2a647", pale ? "#b48a35" : "#f7e2a0", pale ? "#563a06" : "#a2782a", .5, 5, [W / 2, 1566, 200]);
    }
    finishCloth(x, W, H); return c;
  }

  // ---- the wall
  function wall(x, w, h, rods) {
    const g = x.createLinearGradient(0, 0, 0, h); g.addColorStop(0, "#efe7d3"); g.addColorStop(1, "#dccfb2"); x.fillStyle = g; x.fillRect(0, 0, w, h);
    const board = Math.max(44, w / 13), foot = h - Math.max(20, h * .085), start = (w / 2) % board - board; seed = 17;
    for (let i = start; i < w; i += board) {
      x.fillStyle = `rgba(${rand() > .5 ? "255,250,235" : "120,96,56"},${(.03 + rand() * .06).toFixed(3)})`; x.fillRect(i, 0, board, foot);
      for (let k = 0; k < 9; k++) { const gx = i + rand() * board; x.strokeStyle = `rgba(110,84,44,${(.03 + rand() * .05).toFixed(3)})`; x.lineWidth = .6; x.beginPath(); x.moveTo(gx, 0); x.bezierCurveTo(gx + rand() * 5 - 2.5, foot * .3, gx + rand() * 6 - 3, foot * .7, gx + rand() * 4 - 2, foot); x.stroke(); }
      x.fillStyle = "rgba(94,70,34,.3)"; x.fillRect(i, 0, 1, foot); x.fillStyle = "rgba(255,252,240,.6)"; x.fillRect(i + 1, 0, 1, foot);
    }
    const lamp = x.createRadialGradient(w / 2, h * .16, 10, w / 2, h * .3, Math.max(w, h) * .62); lamp.addColorStop(0, "rgba(255,246,214,.6)"); lamp.addColorStop(.5, "rgba(255,240,200,.1)"); lamp.addColorStop(1, "rgba(66,44,14,.2)"); x.fillStyle = lamp; x.fillRect(0, 0, w, h);
    const oak = (y0, y1) => { const o = x.createLinearGradient(0, y0, 0, y1); [[0, "#9b6f45"], [.12, "#7a5230"], [.8, "#553619"], [1, "#3f2711"]].forEach((s) => o.addColorStop(...s)); x.fillStyle = "rgba(50,30,8,.22)"; x.fillRect(0, y0 - (y0 ? 3 : 0), w, 3); x.fillStyle = o; x.fillRect(0, y0, w, y1 - y0);
      for (let k = 0; k < (y1 - y0) * 1.2; k++) { const y = y0 + rand() * (y1 - y0), a = rand() * w, l = 40 + rand() * 180; x.strokeStyle = `rgba(${rand() > .5 ? "30,16,4" : "214,164,108"},${(.06 + rand() * .12).toFixed(3)})`; x.lineWidth = .7; x.beginPath(); x.moveTo(a, y); x.quadraticCurveTo(a + l / 2, y + rand() * 2 - 1, a + l, y); x.stroke(); } };
    oak(foot, h); oak(0, 9); x.fillStyle = "rgba(50,30,8,.2)"; x.fillRect(0, 9, w, 3);
    for (const [left, y, wide] of rods) {
      const mid = left + wide / 2, r = Math.max(2.4, wide * .024), a = left - r * 2.2, b = left + wide + r * 2.2;
      for (const [dx, dy, col, lw] of [[3, 5, "rgba(60,38,10,.25)", 3], [0, 0, "#8a6526", 2.1], [0, 0, "#e2c680", .7]]) { x.strokeStyle = col; x.lineWidth = lw; x.beginPath(); x.moveTo(left + r * 2 + dx, y + dy); x.lineTo(mid + dx, 9 + dy); x.lineTo(left + wide - r * 2 + dx, y + dy); x.stroke(); }
      x.fillStyle = "#6f4d17"; x.beginPath(); x.arc(mid, 8.5, 3.6, 0, 7); x.fill(); x.fillStyle = "#f0d793"; x.beginPath(); x.arc(mid - .8, 7.6, 1.5, 0, 7); x.fill();
      x.save(); x.shadowColor = "rgba(50,30,6,.45)"; x.shadowBlur = 6; x.shadowOffsetX = 3; x.shadowOffsetY = 6; x.fillStyle = brass(x, 0, y - r, 0, y + r); x.beginPath(); x.roundRect(a, y - r, b - a, 2 * r, r); x.fill(); x.restore(); x.fillStyle = brass(x, 0, y - r, 0, y + r); x.fillRect(a, y - r, b - a, 2 * r);
      for (const [e, s] of [[a, -1], [b, 1]]) { x.fillStyle = "#8a6420"; x.fillRect(e - (s > 0 ? 0 : 2), y - r * 1.5, 2, r * 3); const cx = e + s * r * 1.5, q = x.createRadialGradient(cx - r * .6, y - r * .8, .4, cx, y, r * 1.9); [[0, "#fff6d6"], [.35, "#e0b954"], [1, "#77531a"]].forEach((v) => q.addColorStop(...v)); x.fillStyle = q; x.beginPath(); x.arc(cx, y, r * 1.6, 0, 7); x.fill(); }
    }
  }

  // ---- cloth in motion: a fine net bent into hanging folds, lit from the upper left, with its shadow on the wall
  const VS = `attribute vec2 a;uniform float T,open,sway,shade,roll,own;uniform vec4 box;uniform vec2 view;varying vec2 u;varying float li,ao,back;
float z(vec2 p){float r=smoothstep(0.,1.,p.y);return .38*(.2+.8*r)*sin(p.x*10.5+own+.9*sin(p.y*2.1+T*.55)-T*.42)+.2*(.35+.65*r)*sin(p.x*19.+1.3+own*2.3+p.y*1.4+T*.31)+.42*r*sway*sin(p.y*4.6-T*1.5+p.x*1.4)+.1*sin(p.y*9.+p.x*3.)*(1.-r);}
void main(){vec2 p=a;if(shade>.5){p.x=(a.x-.5)*1.24+.5;p.y=a.y*1.08;}float e=.008,h=z(p);vec2 d=vec2(z(p+vec2(e,0.))-z(p-vec2(e,0.)),(z(p+vec2(0.,e))-z(p-vec2(0.,e)))*.55)/(2.*e);
vec3 n=normalize(vec3(-d.x*.105,-d.y*.1,1.));vec3 l=normalize(vec3(-.55,-.42,.9));float q=p.y;back=0.;float lit=dot(n,l)/l.z;
if(p.y>open&&shade>.5)q=open;else if(p.y>open){float g=(p.y-open)/roll;back=g>3.14159?2.:1.;g=min(g,3.14159);q=open+roll*sin(g*.5)*1.6;lit=.42+.95*sin(g*.95+.12);}
li=lit;ao=.5+.5*h;vec2 s=vec2(p.x+h*.011*p.y+(p.x-.5)*-.02*p.y,q+h*.004);s.x+=sway*.035*sin(T*1.05)*q*q;
s=box.xy+s*box.zw;if(shade>.5)s+=vec2(5.+9.*q,8.+7.*q)*box.z/150.;u=p;gl_Position=vec4(s.x/view.x*2.-1.,1.-s.y/view.y*2.,0.,1.);}`;
  const FS = `precision highp float;varying vec2 u;varying float li,ao,back;uniform sampler2D m;uniform float shade;void main(){if(back>1.5)discard;
if(shade>.5){float a=0.;for(int i=-2;i<3;i++)for(int j=-2;j<3;j++)a+=texture2D(m,clamp(u+vec2(float(i)*.022,float(j)*.011),0.,1.),3.5).a;a/=25.;a*=smoothstep(-.1,.08,u.x)*smoothstep(-.1,.08,1.-u.x)*smoothstep(1.02,.9,u.y);gl_FragColor=vec4(.16*a*.34,.09*a*.34,.02*a*.34,a*.34);return;}
vec4 c=texture2D(m,u);float k=clamp(li,.4,1.4)*mix(.9,1.1,ao)*mix(1.1,.98,u.y);if(u.y<.034&&back<.5)k*=.7+.5*sin(u.y/.034*2.9);else k*=mix(.8,1.,smoothstep(.034,.05,u.y));vec3 r=c.rgb*(k<1.?mix(vec3(.4,.29,.24),vec3(1.),k):vec3(1.)+(k-1.)*vec3(.62,.58,.5))+c.a*max(k-1.,0.)*.1;
if(back>.5)r=r*.62+c.a*vec3(.03,.025,.01);gl_FragColor=vec4(r,c.a);}`;
  const places = (w, h) => {  // rods: left, height, width; then how long the cloth is
    const small = w < 460, y = small ? 29 : 32, b = Math.min(w * (small ? .33 : .3), h * .415), s = b * (small ? .6 : .64), gap = small ? w * .075 : Math.min(78, w * .09);
    return [["side", w / 2 - b / 2 - gap - s, y, s, s * 2], ["main", w / 2 - b / 2, y, b, b * 2], ["side", w / 2 + b / 2 + gap, y, s, s * 2]];
  };
  // The loom bends the cloth. It works out of sight, there is one for the whole page, and it is put away when the banners hang still.
  // What you see is an ordinary picture, so nothing goes blank when the browser takes the graphics back (it may, at any time)
  let loom = null, noLoom = 0;
  function getLoom() {
    if (loom && !loom.g.isContextLost()) return loom; loom = null; if (noLoom > 2) return null;  // three times lost: no more tries on this page
    try {
      const c = document.createElement("canvas"), g = c.getContext("webgl", { antialias: true, premultipliedAlpha: true, preserveDrawingBuffer: true }); if (!g) { noLoom = 9; return null; }
      const P = g.createProgram(); for (const [k, s] of [[g.VERTEX_SHADER, VS], [g.FRAGMENT_SHADER, FS]]) { const o = g.createShader(k); g.shaderSource(o, s); g.compileShader(o); g.attachShader(P, o); } g.linkProgram(P); if (!g.getProgramParameter(P, g.LINK_STATUS)) { noLoom = 9; return null; } g.useProgram(P);
      const X = 72, Y = 120, v = [], ix = []; for (let j = 0; j <= Y; j++) for (let i = 0; i <= X; i++) { v.push(i / X, j / Y); if (i < X && j < Y) { const n = j * (X + 1) + i; ix.push(n, n + 1, n + X + 1, n + 1, n + X + 2, n + X + 1); } }
      g.bindBuffer(g.ARRAY_BUFFER, g.createBuffer()); g.bufferData(g.ARRAY_BUFFER, new Float32Array(v), g.STATIC_DRAW); g.bindBuffer(g.ELEMENT_ARRAY_BUFFER, g.createBuffer()); g.bufferData(g.ELEMENT_ARRAY_BUFFER, new Uint16Array(ix), g.STATIC_DRAW);
      const a = g.getAttribLocation(P, "a"); g.enableVertexAttribArray(a); g.vertexAttribPointer(a, 2, g.FLOAT, false, 0, 0); g.enable(g.BLEND); g.blendFunc(g.ONE, g.ONE_MINUS_SRC_ALPHA);
      const me = { c, g, n: ix.length, u: {}, tex: {}, by: null }; for (const n of ["T", "open", "sway", "shade", "roll", "own", "box", "view"]) me.u[n] = g.getUniformLocation(P, n);
      c.addEventListener("webglcontextlost", () => { if (loom !== me) return; loom = null; noLoom++; const by = me.by; if (by?.el.isConnected) by.draw(by.ms); });  // taken back halfway: the same moment, drawn without it
      return (loom = me);
    } catch { noLoom = 9; return null; }
  }
  function putAway(by) { if (loom && loom.by === by) { const g = loom.g; loom = null; g.getExtension("WEBGL_lose_context")?.loseContext(); } }
  function hung(src) {  // the same banner with its folds painted on, for when there is no loom
    const [c, x] = sheet(src.width, src.height); x.drawImage(src, 0, 0); x.globalCompositeOperation = "source-atop";
    const g = x.createLinearGradient(0, 0, src.width, 0); for (let i = 0; i <= 24; i++) { const v = Math.sin(i / 24 * 10.5 + 2.2) * .7 + Math.sin(i / 24 * 19 + 1) * .3; g.addColorStop(i / 24, v > 0 ? `rgba(255,250,235,${(v * .15).toFixed(3)})` : `rgba(30,18,10,${(-v * .3).toFixed(3)})`); } x.fillStyle = g; x.fillRect(0, 0, src.width, src.height); return c;
  }
  class Scene {
    constructor(el) {
      this.el = el; this.wall = document.createElement("canvas"); this.cloth = document.createElement("canvas"); el.replaceChildren(this.wall, this.cloth);
      for (const c of [this.wall, this.cloth]) { c.style.cssText = "position:absolute;inset:0;width:100%;height:100%"; c.addEventListener("contextrestored", () => { if (this.team && this.el.isConnected) { const ms = this.ms; if (this.fit()) this.draw(ms ?? END); } }); }  // the page's own pictures can be taken back too: painted again
    }
    dress(team) { this.team = team; this.flat = null; if (loom?.by === this) loom.by = null; }
    fit() {
      const d = Math.min(2.5, Math.max(1.5, devicePixelRatio || 1)), w = this.w = this.el.clientWidth, h = this.h = this.el.clientHeight; if (!w) return false;
      for (const c of [this.wall, this.cloth]) { c.width = Math.round(w * d); c.height = Math.round(h * d); } this.at = places(w, h);
      const x = this.wall.getContext("2d"); x.setTransform(d, 0, 0, d, 0, 0); wall(x, w, h, this.at.map((b) => b.slice(1, 4))); return true;
    }
    draw(ms) {
      this.ms = ms; if (!this.at) return; const x = this.cloth.getContext("2d"), L = getLoom(), ok = L && this.weave(L, ms) && !L.g.isContextLost();
      x.setTransform(1, 0, 0, 1, 0, 0); x.clearRect(0, 0, this.cloth.width, this.cloth.height); if (ok) x.drawImage(L.c, 0, 0); else this.plain(x, ms);
    }
    when(ms, i) { const wait = i === 1 ? 250 : 650 + i * 90, k = clamp((ms - wait) / (i === 1 ? 1500 : 1300)); return [k >= 1 ? 1.01 : .035 + .975 * (k < .5 ? 2 * k * k : 1 - (1 - k) ** 2 * 2), Math.max(0, ms - wait - 1200) / 1000]; }
    plain(x, ms) {
      if (!this.flat) { this.flat = {}; for (const kind of ["main", "side"]) this.flat[kind] = hung(banner(this.team, kind === "main")); }
      const d = this.cloth.width / this.w; x.setTransform(d, 0, 0, d, 0, 0);
      this.at.forEach(([kind, left, y, w, len], i) => { const [open] = this.when(ms, i), top = y - w * .034; x.save(); x.beginPath(); x.rect(left - 40, top - 10, w + 80, open >= 1 ? len + 60 : 10 + len * open); x.clip(); x.shadowColor = "rgba(66,44,14,.4)"; x.shadowBlur = 14 * d; x.shadowOffsetX = 6 * d; x.shadowOffsetY = 9 * d; x.drawImage(this.flat[kind], left, top, w, len); x.restore(); });
    }
    weave(L, ms) {
      const { g, u, tex, c } = L;
      if (L.by !== this) {
        L.by = this;
        for (const kind of ["main", "side"]) {
          if (tex[kind]) g.deleteTexture(tex[kind]); const t = tex[kind] = g.createTexture(); g.bindTexture(g.TEXTURE_2D, t); g.pixelStorei(g.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true); g.texImage2D(g.TEXTURE_2D, 0, g.RGBA, g.RGBA, g.UNSIGNED_BYTE, banner(this.team, kind === "main")); g.generateMipmap(g.TEXTURE_2D);
          g.texParameteri(g.TEXTURE_2D, g.TEXTURE_MIN_FILTER, g.LINEAR_MIPMAP_LINEAR); for (const w of [g.TEXTURE_WRAP_S, g.TEXTURE_WRAP_T]) g.texParameteri(g.TEXTURE_2D, w, g.CLAMP_TO_EDGE); const q = g.getExtension("EXT_texture_filter_anisotropic"); if (q) g.texParameterf(g.TEXTURE_2D, q.TEXTURE_MAX_ANISOTROPY_EXT, 8);
        }
      }
      if (c.width !== this.cloth.width || c.height !== this.cloth.height) { c.width = this.cloth.width; c.height = this.cloth.height; } g.viewport(0, 0, c.width, c.height);
      g.clearColor(0, 0, 0, 0); g.clear(g.COLOR_BUFFER_BIT); g.uniform2f(u.view, this.w, this.h);
      const s = Math.min(ms, END) / 1000, rest = END / 1000, slow = 4, T = s < rest - slow ? s : (rest - slow) + (s - rest + slow) - (s - rest + slow) ** 2 / (2 * slow);  // time itself runs down, so it comes to rest instead of stopping
      this.at.forEach(([kind, left, y, w, len], i) => {
        const [open, after] = this.when(ms, i);
        g.bindTexture(g.TEXTURE_2D, tex[kind]); g.uniform1f(u.T, T * 1.25 + i * 1.9); g.uniform1f(u.open, open); g.uniform1f(u.roll, .016 + .036 * Math.sqrt(Math.max(0, 1.01 - open))); g.uniform1f(u.sway, both(after * 1.6) * (.16 + 1.15 * Math.exp(-after * .75))); g.uniform1f(u.own, [2.2, 0, 4.1][i]); g.uniform4f(u.box, left, y - w * .034, w, len);
        for (const shade of [1, 0]) { g.uniform1f(u.shade, shade); g.drawElements(g.TRIANGLES, L.n, g.UNSIGNED_SHORT, 0); }
      });
      return true;
    }
    rest() { clearTimeout(this.idle); this.idle = setTimeout(() => putAway(this), 1500); }  // hanging still: the graphics go back to the computer
    play(move) {
      const run = this.run = {}; clearTimeout(this.idle); if (!this.fit()) return; if (!move) { this.draw(END); this.rest(); return; }
      const t0 = performance.now(), step = (t) => { if (this.run !== run || !this.el.isConnected) return; this.draw(Math.max(0, t - t0)); if (this.ms < END) requestAnimationFrame(step); else this.rest(); }; this.draw(0); requestAnimationFrame(step);
    }
  }
  const pics = {};
  async function show(el, team, move = true) {
    const s = el._banner ||= new Scene(el), t = { ...team }, ask = el._ask = {};
    if (far(t.c1, t.c2) < 60) t.c2 = light(t.c1) > .5 ? "#2b2a24" : "#efe6cf";
    if (t.logo) { const p = pics[t.logo] ||= Object.assign(new Image(), { src: t.logo }); try { await p.decode(); t.pic = p; } catch { /* its letters instead */ } }
    try { await document.fonts?.load("800 176px 'Big Shoulders Display'"); } catch { /* the plain face */ }
    if (el._ask !== ask) return; s.dress(t); s.play(move);
  }
  function drop(el) { el._ask = null; const s = el._banner; el._banner = null; if (s) { s.run = null; clearTimeout(s.idle); putAway(s); } }
  window.winnerBanner = { show, drop, END, again: (el) => el._banner?.play(true), still: (el, ms = END) => { const s = el._banner; if (s) { s.run = null; if (s.fit()) { s.draw(ms); s.rest(); } } } };
})();
