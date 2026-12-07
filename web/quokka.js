/* SAM Runway: the quokka.
   A small pixel quokka (after the pixel-art references: tan fur, dark paws holding a green leaf, a big smile)
   lives in a little den in the bottom-left corner. It pops out saying "hi", then travels the edges of the window:
   it hops in profile along the bottom, up and down the sides and upside down along the top, rolls round the corners,
   and stands for a moment between trips (in profile, or now and then facing you on the bottom edge), blinking. Every
   few trips it hops home and disappears into the den for a while. After you save something it may say "great job!".
   It is two fixed elements (the quokka and its den) moved only by transform animations the browser's compositor runs,
   plus a timer every few seconds, so it costs next to nothing. It never takes clicks (pointer-events: none), sits
   below popovers, the drawer, dialogs and messages, pauses while the tab is hidden, stays still at the den for people
   who ask for reduced motion, and does not print.
   A small button beside the den sends it home (it hops back at three times the speed and stays in), and brings it
   out again; that choice is kept in this browser.
   Hide it in Settings (Style card; saved in this browser) or for everyone with "quokka": false in dashboard.json.
   Sprites, drawn at twice their pixel size:
     front 46 x 36: stand, blink (23 x 36 each, feet at x 11); side 48 x 36: stand, blink (24 x 36 each, facing right,
     feet at x 12); den 40 x 22.
   The quokka element is a point at its feet: transform = translate(feet) rotate(edge) scaleX(facing). */
(function () {
  'use strict';
  var SAM = window.SAM;
  var KEY = 'sam:quokka';
  var KEY_HOME = 'sam:quokka:home';    // '1' while it has been sent home with the button
  var FRONT = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAC4AAAAkCAYAAAD2IghRAAAD5klEQVR42r2ZTUwTQRTH/7v2oFQTqLbSQpRClFgTTQyNgpJ4syEc5CIeiFEPRkQvRrgZouIFiCcUTkiMB+FSQoCQGBMSEFAIUaIlkEhrw5aGRtqoi8aD9QAz7He3zazv0pn9+L3pm3lv3pvlYFKqSpxp0p6KJDgwlFzYnJmXq0qc6Rd3zyIuJOGrKEdtczCrwVvBtpGXhzvqAAAba+u48uRtWvpQe70P07OrW525paytaQXbRhoba+uIC0kAALGAVLweO8IxMaelYAWbl1pkdDaBwqICAJD9knalv5gql06/GWuzZvPSzvWLR2U3fRXltC1VprSYGWHN5qciCa62Oaj7gMPtgsPtQu/gMuJCEnEhSRVlEivZMovHhSTK7gQRaBtXPfj4zWdcff4RhUUFcLhdGO6oMzWlUraRkKVkls0rLxw5WECt0dk9ic7uSdl14my5SKBtHIG2cRV74FMMA59iWbFt0mkDgL5rJ+l0fYh9BwA03B/F+6eXVODhjjrUNgfTmeKuFWxZVFEpzNsFAHj5qCbnHdEqNq+3Hm8/GKMKOrsnaV9qwVyEFZvXu/Hwxin8/ZNGV0MTIus/0dUaYJabsGDLwqHD7ZKFo67WANqH+1Di2kvXILHIxtp6Rkeykm3TukgUhOaWUON30rYyrJmNuVawOaUjSfMKIiSPIDlFpb9YthYzZXRWsG2KaU03Vh/W/ZfhmAivx561c1rBVjmn12OH12NX9bmmA3hX/VtzCtvrfaZ2UZZsm9Z0KhOeSN0ew5QVALatqblhWMHm9XY5kj+8KvtG+2dOFGN6dhUjQ/MyrzfrpCzZvN6/7B1cRjQlItXzAwAws7CKsVuLWBQ2sShsondwmT5LrJdpybBk80owsUo0pa5I8m/uQzQlIpoSUeN3UihxrExVEEu2qnBtr/cBAHpeR7YyumfHMLOwSp85PbGbOpaetPSHNItilmybVlgCgAvHnaqXLn/ZjzBEzQ3FTN7Nkq0aeKW/GHEhSZWUBH9hpmwLLLWGtPQym6ezZHN6KajWLkcsQNZqaG5JpkT6jnS5WMG2mQldes6WS67Cis0bhS2igBS1DrcLcSFJkyK9ARidkbBi83oVeUhxqiRNNUlRq3XoE46J6J74KosqVrB5o6kcGZqnioyOD7IpnlmxdSsgX0U5vB77zrne9jTphTtyXWltq9i80QEOscDobEKWM/cOLqvA4ZhouLZZszUzufOlWxsEqVBa+kP0PsmpF4VN3Gs8Z7i2rWSrtuVSRx7tr2xsqs60ifJoSsSh/J2teXwlkXHQLNmc3gG80dcB6SC0BpDpcJ8Fm/tfnz5Ys/8Bhj6vz0jNoLoAAAAASUVORK5CYII=';
  var SIDE = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAADAAAAAkCAYAAADPRbkKAAADdUlEQVR42rWZPUwUQRTH/7PZWEBMuDN33nGGz6iRWgpBEjoTYiGVVBQ0iqEiYmKnDYUQCguOihgKg8REYpCQ2JDw0YBocQHBeMDFPRYu3F40R7Q6i2M2c8Pu3uzs7ksumd2b/N7svDfvvZkBJKWjKVLqaIqUEJCI8lVRGG2vH+QIbbeEawCU/2PfywxWlq+KwBfGerG9uYtYIoT+ibUSAAx2NaK5vhZTnw+Qzp95mmkvfCKiYGa4E7pmYD9bxJ32a9A1o6LPuWIpK3jlK26U7WhnJpD96ZqBmeFOeF0TMnzhD1jcyGHgwQ2E41GE41EAMGcqlgghHI9iYaxX+iNk+UTUzK8etiGWCAEAwvEo8kcnAIDp+T3MpbL4cWzAeP8IAHB/5IMrd6rGp/J08O4FvrAF6CywcF0zcCtRAwC4fjVk9pWxhBN/LpXFXCprySeiUYIVqoAXavrx5Cq+ZX+XXeP7LxIkX8gCPJCC7N5lCkWhwfvBV+GjDL1cMtuFv/98z85WfEUWxkcKAFAuEUwODOFtKkO8ZGY3fCELUAhvWv759fN76BkZcz1YL3xVNELomlERl3nl/RNrkK2JvPCJm/hM0z0ANNfXmu3kyqF0GeGVr7pJLuF4FLGjkwq/bK6vlS7i/OATJziVtts3bUOfrhmYbT3F1uixsBX85JNqcDZL8jKeXC0PYLQBADDZ96XqR/jNV9xECR6eKRSRKRSx9GTH3IDIFHNe+Eq12bHLljQbyvi9n3zCw/ezRXPhsNGBNTeVF2++AgDqHl8uZ8epP0jnzyzdKCg+cfJLXTMsldD6vac9AgCYbT0FANuFFiRfcUosbIlLIwWNzRQeS4TQ9/OKqyjkJ1+tVp9T3zSVbO5W9Jme38NyOuc6kfnFJx1NkdJgV6OZNNjEwi4w/pnt47QDC5qv8BlP1wzboooFW8VtJwmKr/DpOpYIIX90YrsrsnsvMvgg+Aq7cOgMWSUWdqa2N3ddKQqSr6wf5Ehy5dBUwipzUkKl2glE0HzFzV7VD3fym6/wpmYXm5V8+rjl+H81V/Kbr7BmtvJXvsCiA1jcyFUcOjlJkHxidczd3RIxMyGF0QKroa72QrFFT49FSmm/+So/U+fN0nI6h+6WyAVYT3sEz95tS/l8EHwievFQvmyAbbXp9WJDlq8Kzph5U+Kn+MH/DyrgKq+NVb65AAAAAElFTkSuQmCC';
  var DEN = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAACgAAAAWCAYAAACyjt6wAAABt0lEQVR42u2WPWvCUBSG3wSXfgw1ViiUglZscHLoImonFdzawW6CLl1KR39Cx/yDLhYcOjg4CtbJWFwFQRSCnUSoNQ7q0OV2SkpiEnONtlB8l9yvnPucc+5JLrDTTv9IUZ+XWM2XWmlCa9O1SZBCJgyh3DacCz5wAICcwJPnQo+xu5ethaVWmmQjVUYBK2TC1E4J5TYA4O39g6F5b+XinMCTVNyPmjjA9ejMdF2l0VfbN1cXGwNl7KQynwjg2H1oCfba+1THkrzHEnQsz1CsS7h/uUQ2UmXWOoNRn5fkEwFL7yqNvgZM0c9Y3xTS7plk7MLpI2gGp1eS9yxBjuWZpl+sS6Ypd5nB7d8dYfE01RgdTeY44Q6oC0QPpFc+EQDqIEaQrBFcMyQDgPpUpMCJnaGt6CnpFjtDtT+azE0hjT5fhmcw1nVj0Z0iBvfSnNkGdkWbAZamKNbZwEg0UWT/4pdI4yS7KnpOU+o0iuxvpNSJXdaJt9uKIjXgtgrDjl12k96u4+Qqu65SK01q4gBNyFBuLQCW2pIoQ8IXUnE/GFEGHimuTLd7lvbP46ea8WCIQxAcScX9+AYzcMlK3c+PcAAAAABJRU5ErkJggg==';
  var FW = 46, SW = 48, H = 72;        // drawn frame sizes (front, side; both 72 tall)
  var FFEET = 22, SFEET = 24;          // feet, from the frame's left edge
  var DW = 80, DH = 44, DEN_X = 6;     // the den, drawn size and distance from the left edge of the window
  var HOP_MS = 460;                    // one hop
  var SPEED = 95;                      // pixels a second
  var CORNER_MS = 280;                 // rolling round a corner
  var SINK_MS = 560;                   // going into or coming out of the den
  var DASH = 3;                        // how much faster it hops home when sent there with the button
  var M = 2;                           // feet this far from the window edge
  var C = 42;                          // corners are turned this far in, so the sprite never pokes out of the window
  var node = null, den = null, bubble = null, btn = null;
  var s = 0, dir = 1, timer = null, blinkTimer = null, sayTimer = null, target = null;
  var moving = null, kind = null, trip = null;   // the animation in progress, which sort it is (hop, enter, emerge), the hop's plan
  var mode = 'home';                   // home (in the den), out (resting or hopping), going (on its way home)
  var running = false, standing = false, wired = false, lastG = null;
  var tripsOut = 0, homeUntil = 0, lastCheer = 0, cheerWanted = 0;
  var keepHome = false;                // sent home with the button: it stays in the den until the button is pressed again

  function lsGet(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
  function lsSet(k, v) { try { if (v === null) localStorage.removeItem(k); else localStorage.setItem(k, v); } catch (e) { /* private mode */ } }
  function offForEveryone() { var cfg = (SAM.cfg && SAM.cfg()) || {}; return cfg.quokka === false; }
  function allowed() { return !offForEveryone() && lsGet(KEY) !== 'off'; }
  function still() { return !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches); }
  function mod(a, n) { return ((a % n) + n) % n; }

  // ---------------------------------------------------------------- the path round the window
  // s runs along the edges in the forward direction: bottom left to right, right side bottom to top,
  // top right to left, left side top to bottom. Edge e faces forward with rotate(-90 * e).
  function geo() {
    var d = document.documentElement;
    var vw = d.clientWidth || window.innerWidth || 800, vh = d.clientHeight || window.innerHeight || 600;
    var lh = Math.max(40, vw - 2 * C), lv = Math.max(40, vh - 2 * C);
    return { vw: vw, vh: vh, len: [lh, lv, lh, lv], b: [0, lh, lh + lv, 2 * lh + lv, 2 * lh + 2 * lv], P: 2 * lh + 2 * lv };
  }
  function edgeOf(x, g) { x = mod(x, g.P); return x < g.b[1] ? 0 : x < g.b[2] ? 1 : x < g.b[3] ? 2 : 3; }
  function onEdge(e, d, g) {          // feet point at offset d along edge e
    if (e === 0) return { x: C + d, y: g.vh - M };
    if (e === 1) return { x: g.vw - M, y: g.vh - C - d };
    if (e === 2) return { x: g.vw - C - d, y: M };
    return { x: M, y: C + d };
  }
  function at(x, g) { x = mod(x, g.P); var e = edgeOf(x, g); return onEdge(e, x - g.b[e], g); }
  function tf(p, ang, flip) {
    return 'translate(' + p.x.toFixed(1) + 'px,' + p.y.toFixed(1) + 'px) rotate(' + ang + 'deg) scaleX(' + flip + ')';
  }
  function denS() { return Math.max(0, DEN_X + DW / 2 - C); }   // the den's doorway, on the bottom edge
  // the same spot in a new window size: the same edge, the same share of the way along it
  function rescale(x, from, g) {
    x = mod(x, from.P);
    var e = edgeOf(x, from);
    return g.b[e] + (x - from.b[e]) * g.len[e] / from.len[e];
  }

  // keyframes from s to s + dir * dist, turning corners on the way (x is the distance round the edges at each frame);
  // k speeds it up (k = DASH when it is sent home)
  function plan(from, dist, d, g, k) {
    k = k || 1;
    var e = edgeOf(from, g), off = mod(from, g.P) - g.b[e], ang = -90 * e, t = 0, gone = 0, frames = [];
    frames.push({ p: onEdge(e, off, g), ang: ang, t: 0, x: from });
    var left = dist;
    while (left > 0.5) {
      var toEnd = d > 0 ? g.len[e] - off : off;
      if (left < toEnd - 0.01) {                   // ends on this edge (a trip ending exactly at a corner turns it)
        off += d * left; t += left / (SPEED * k); gone += left;
        frames.push({ p: onEdge(e, off, g), ang: ang, t: t, x: from + d * gone });
        break;
      }
      off += d * toEnd; t += toEnd / (SPEED * k); left -= toEnd; gone += toEnd;
      frames.push({ p: onEdge(e, off, g), ang: ang, t: t, x: from + d * gone });
      e = mod(e + d, 4); ang -= 90 * d; t += CORNER_MS / 1000 / k;
      off = d > 0 ? 0 : g.len[e];
      frames.push({ p: onEdge(e, off, g), ang: ang, t: t, x: from + d * gone });
    }
    return frames;
  }

  // ---------------------------------------------------------------- drawing
  function css() {
    if (document.getElementById('quokka-css')) return;
    var st = document.createElement('style');
    st.id = 'quokka-css';
    st.textContent = [
      '.quokka { position: fixed; left: 0; top: 0; width: 0; height: 0; transform-origin: 0 0; z-index: 45; pointer-events: none; will-change: transform; }',
      '.quokka.home { visibility: hidden; }',
      '.quokka i, .qk-den { display: block; image-rendering: crisp-edges; image-rendering: pixelated; }',
      '.quokka i { position: absolute; top: -' + H + 'px; height: ' + H + 'px; }',
      '.quokka .qk-front { left: -' + FFEET + 'px; width: ' + FW + 'px; background: url("' + FRONT + '") 0 0 / ' + (FW * 2) + 'px ' + H + 'px no-repeat; }',
      '.quokka .qk-side { left: -' + SFEET + 'px; width: ' + SW + 'px; background: url("' + SIDE + '") 0 0 / ' + (SW * 2) + 'px ' + H + 'px no-repeat; transform-origin: ' + SFEET + 'px ' + H + 'px; }',
      '.quokka.front .qk-side, .quokka:not(.front) .qk-front { display: none; }',
      '.quokka.blink .qk-front { background-position: -' + FW + 'px 0; }',
      '.quokka.blink .qk-side { background-position: -' + SW + 'px 0; }',
      '.quokka.run .qk-side { animation: quokka-hop ' + HOP_MS + 'ms linear infinite; }',
      '.quokka.run.dash .qk-side { animation-duration: ' + Math.round(HOP_MS / 2) + 'ms; }',
      // squash on the ground, stretch and lean forward in the air
      '@keyframes quokka-hop { 0%, 100% { transform: translateY(0) scale(1.07, 0.9); } 18% { transform: translateY(-8px) rotate(7deg) scale(0.95, 1.07); }' +
        ' 50% { transform: translateY(-17px) rotate(10deg) scale(0.97, 1.05); } 82% { transform: translateY(-7px) rotate(4deg) scale(1, 1); } }',
      '.qk-den { position: fixed; left: ' + DEN_X + 'px; bottom: 0; width: ' + DW + 'px; height: ' + DH + 'px; z-index: 46; pointer-events: none;' +
        ' background: url("' + DEN + '") 0 0 / ' + DW + 'px ' + DH + 'px no-repeat; }',
      '.qk-say { position: fixed; left: 0; top: 0; z-index: 47; pointer-events: none; padding: 4px 8px 5px; background: #fff; color: #3a2015;' +
        ' border: 2px solid #3a2015; box-shadow: 3px 3px 0 rgba(58, 32, 21, 0.35); font: 700 13px/1.15 ui-monospace, Consolas, "Courier New", monospace;' +
        ' letter-spacing: 0.5px; white-space: nowrap; opacity: 0; transition: opacity 0.18s; }',
      '.qk-say::after { content: ""; position: absolute; left: var(--qk-tail, 10px); bottom: -8px; width: 8px; height: 8px; background: #fff;' +
        ' border-left: 2px solid #3a2015; border-bottom: 2px solid #3a2015; transform: skewY(-35deg); }',
      '.qk-say.below::after { top: -8px; bottom: auto; border-bottom: 0; border-top: 2px solid #3a2015; transform: skewY(35deg); }',
      '.qk-say.on { opacity: 1; }',
      '.qk-btn { position: fixed; left: ' + (DEN_X + DW + 4) + 'px; bottom: 6px; z-index: 46; width: 28px; height: 28px; margin: 0; padding: 0;' +
        ' display: flex; align-items: center; justify-content: center; border: 2px solid #3a2015; border-radius: 6px; background: #d9a066;' +
        ' box-shadow: 2px 2px 0 rgba(58, 32, 21, 0.35); font: 14px/1 "Segoe UI Emoji", "Apple Color Emoji", "Noto Color Emoji", sans-serif;' +
        ' cursor: pointer; opacity: 0.8; transition: opacity 0.15s, transform 0.1s; }',
      '.qk-btn:hover, .qk-btn:focus-visible { opacity: 1; }',
      '.qk-btn:active { transform: translateY(1px); }',
      '.qk-btn:focus-visible { outline: 2px solid #2563eb; outline-offset: 2px; }',
      '@media print { .quokka, .qk-den, .qk-say, .qk-btn { display: none; } }'
    ].join('\n');
    document.head.appendChild(st);
  }

  function place(x, g) {
    g = g || geo();
    s = mod(x, g.P); lastG = g;
    var e = edgeOf(s, g);
    if (node) node.style.transform = tf(at(s, g), -90 * e, dir);
    return e;
  }

  function blink() {
    if (!node) return;
    node.classList.add('blink');
    setTimeout(function () { if (node) node.classList.remove('blink'); }, 170);
  }

  // a speech bubble by the quokka's head, kept inside the window; only while it stands still in a tab you can see,
  // and it stays put until the bubble has gone
  function say(text) {
    if (!node || !bubble || mode !== 'out' || moving || document.hidden || !document.body.contains(node)) return false;
    bubble.textContent = text;
    if (!placeBubble()) return false;
    bubble.classList.add('on');
    clearTimeout(sayTimer);
    sayTimer = setTimeout(hush, 2600);
    if (running && timer) { clearTimeout(timer); timer = setTimeout(go, 2900 + Math.random() * 1500); }
    return true;
  }
  // put the bubble by the quokka's head for where it stands now (also after the window changes size)
  function placeBubble() {
    var g = geo(), e = edgeOf(s, g), f = at(s, g);
    var lx = node.classList.contains('front') ? 0 : 14 * dir, ly = -60;   // the head, from the feet, before turning
    var a = -Math.PI / 2 * e, c = Math.cos(a), sn = Math.sin(a);
    var hx = f.x + lx * c - ly * sn, hy = f.y + lx * sn + ly * c;
    var sprite = node.querySelector(node.classList.contains('front') ? '.qk-front' : '.qk-side');
    if (!sprite) return false;
    var r = sprite.getBoundingClientRect();         // clear of the whole sprite, above it or (top edge, no room) below it
    var bw = bubble.offsetWidth, bh = bubble.offsetHeight;
    var below = e === 2 || r.top - bh - 14 < 6;
    bubble.classList.toggle('below', below);
    var x = Math.min(g.vw - bw - 6, Math.max(6, hx - 16));
    var y = below ? Math.min(g.vh - bh - 12, r.bottom + 14) : r.top - bh - 14;
    bubble.style.setProperty('--qk-tail', Math.round(Math.min(bw - 22, Math.max(6, hx - x - 5))) + 'px');
    bubble.style.transform = 'translate(' + Math.round(x) + 'px,' + Math.round(y) + 'px)';
    return true;
  }
  function hush() {
    clearTimeout(sayTimer); sayTimer = null;
    if (bubble) bubble.classList.remove('on');
  }

  // ---------------------------------------------------------------- behaviour
  function clearTimers() {
    clearTimeout(timer); clearTimeout(blinkTimer); timer = blinkTimer = null;
  }

  // one animation at a time; its next step runs only if it is still the current one
  function animate(frames, ms, easing, k, then) {
    var m = node.animate(frames, { duration: Math.max(1, ms), easing: easing, fill: 'forwards' });
    moving = m; kind = k;
    m.onfinish = function () {
      if (moving !== m) { m.cancel(); return; }    // dropped or replaced in the meantime
      moving = null; kind = null;
      then(m);
    };
  }
  function halt() {                                 // drop the animation in progress without carrying on from it
    if (moving) { var m = moving; moving = null; kind = null; m.onfinish = null; m.cancel(); }
    if (node) node.classList.remove('run', 'dash');
  }

  function curY() {                                 // its feet's height on screen right now, mid-animation included
    if (!node || !document.body.contains(node) || !window.DOMMatrix) return undefined;
    try { return new DOMMatrix(getComputedStyle(node).transform).f; } catch (e) { return undefined; }
  }

  function standFor(wait) {                         // stand for a while, blink once, then set off
    clearTimers();
    if (!running) return;
    blinkTimer = setTimeout(blink, 500 + Math.random() * Math.max(100, wait - 700));
    timer = setTimeout(go, wait);
  }

  function rest() {
    if (!running || !node) return;
    var e = place(s);
    node.classList.remove('run');
    node.classList.toggle('front', mode === 'out' && e === 0 && Math.random() < 0.3);   // now and then it faces you on the floor
    standFor(1200 + Math.random() * 3300);
    cheerIfWanted();
  }
  // a save while it could not speak (moving, or the tab hidden): say it now if that was under 15 s ago
  function cheerIfWanted() {
    if (cheerWanted && Date.now() - cheerWanted < 15000) {
      if (say('great job!')) { lastCheer = Date.now(); cheerWanted = 0; }
    } else cheerWanted = 0;
  }

  function pick(g) {
    var e = edgeOf(s, g), off = s - g.b[e];
    if (Math.random() < 0.3) {                     // a short trip along the same edge
      var to = off + (Math.random() < 0.5 ? -1 : 1) * (120 + Math.random() * 280);
      to = Math.min(g.len[e] - 4, Math.max(4, to));
      return { dist: Math.abs(to - off), dir: to >= off ? 1 : -1 };
    }
    var r = Math.random();                         // somewhere else: mostly the sides and the top, seldom the floor
    var ne = r < 0.1 ? 0 : r < 0.4 ? 1 : r < 0.7 ? 2 : 3;
    var dest = g.b[ne] + 10 + Math.random() * Math.max(0, g.len[ne] - 20);
    return route(dest, g, true);
  }

  function route(dest, g, wander) {
    var fwd = mod(dest - s, g.P), back = mod(s - dest, g.P);
    var d = fwd <= back ? 1 : -1;
    if (wander && Math.random() < 0.2) d = -d;     // now and then the long way round
    return { dist: d > 0 ? fwd : back, dir: d };
  }

  function hop(t, then, k) {
    var g = geo();
    dir = t.dir;
    var frames = plan(s, t.dist, dir, g, k), total = frames[frames.length - 1].t;
    hush();
    node.classList.remove('front', 'blink');
    node.classList.add('run');
    node.classList.toggle('dash', (k || 1) > 1);
    target = s + dir * t.dist;
    trip = { frames: frames };
    animate(frames.map(function (f) { return { transform: tf(f.p, f.ang, dir), offset: total ? f.t / total : 1 }; }),
      total * 1000, 'linear', 'hop', function (m) {
        node.classList.remove('run', 'dash');
        place(target);
        m.cancel();
        then();
      });
  }

  // how far round the edges a hop has got, from its plan and the animation's clock
  function whereNow(m) {
    var f = trip && trip.frames, ct = Math.max(0, (m.currentTime || 0) / 1000);
    if (!f || !f.length) return s;
    for (var i = 1; i < f.length; i++) {
      if (ct <= f[i].t) {
        var a = f[i - 1], b = f[i], k = b.t > a.t ? (ct - a.t) / (b.t - a.t) : 1;
        return a.x + (b.x - a.x) * k;
      }
    }
    return f[f.length - 1].x;
  }

  function go() {
    timer = null;
    if (!running || !node || moving || mode === 'home') return;
    if (!node.animate) { rest(); return; }
    var g = geo();
    if (keepHome || mode === 'going' || (tripsOut >= 2 && Math.random() < 0.16)) {   // time to go home for a while
      mode = 'going';
      var t = route(denS(), g, false);
      if (t.dist < 4) enter(); else hop(t, enter, keepHome ? DASH : 1);
      return;
    }
    var next = pick(g);
    if (next.dist < 40) { rest(); return; }
    tripsOut++;
    hop(next, rest);
  }

  // down into the den (the den is drawn in front, so it disappears behind the mound), then out again later
  function enter(fromY) {                           // fromY: it was part of the way out, so it goes down from there
    if (!node) return;
    hush(); clearTimers();
    mode = 'going';
    var p = at(s, geo()), low = p.y + H + 8, y0 = fromY > p.y ? Math.min(fromY, low) : p.y;
    node.classList.remove('run', 'blink');
    if (y0 === p.y) node.classList.remove('front');
    animate([{ transform: tf({ x: p.x, y: y0 }, 0, dir) }, { transform: tf({ x: p.x, y: low }, 0, dir) }],
      SINK_MS * (low - y0) / (H + 8), 'ease-in', 'enter', function (m) { m.cancel(); inDen(); });
  }
  function inDen() {
    clearTimers(); hush();
    mode = 'home'; tripsOut = 0;
    node.classList.add('home');
    node.classList.remove('run', 'front', 'blink');
    place(denS());
    if (keepHome) { homeUntil = 0; return; }       // sent home with the button: stays in until it is pressed again
    var stay = 5000 + Math.random() * 7000;
    homeUntil = Date.now() + stay;                 // a quick tab switch does not cut the stay short
    if (running) timer = setTimeout(emerge, stay);
  }

  function emerge(fromY) {                          // fromY: it was part of the way down, so it comes up from there
    timer = null;
    if (!node || !running || mode !== 'home' || keepHome) return;
    var g = geo();
    dir = 1;
    place(denS(), g);
    var p = at(s, g), low = p.y + H + 8, y0 = fromY < low ? Math.max(fromY, p.y) : low;
    mode = 'out';
    node.classList.remove('home', 'run', 'blink');
    node.classList.add('front');
    if (!node.animate) { outOfDen(); return; }
    animate([{ transform: tf({ x: p.x, y: y0 }, 0, dir) }, { transform: tf(p, 0, dir) }], SINK_MS * (y0 - p.y) / (H + 8), 'ease-out', 'emerge',
      function (m) { place(s); m.cancel(); outOfDen(); });
  }
  function outOfDen() {                             // just out: blink, say hi, and set off after a moment
    clearTimers();
    if (!running) return;
    blinkTimer = setTimeout(blink, 900);
    timer = setTimeout(go, 2400 + Math.random() * 1600);
    say('hi');
  }

  // reduced motion: no animation at all, it just stands facing you beside the den
  function standStill() {
    clearTimers(); halt();
    running = false;
    if (!standing) hush();
    standing = true;
    dir = 1;
    node.classList.remove('run', 'dash', 'blink');
    if (keepHome) { mode = 'home'; place(denS()); node.classList.add('home'); node.classList.remove('front'); return; }
    mode = 'out';
    place(denS() + 50);
    node.classList.remove('home');
    node.classList.add('front');
  }

  function start() {
    if (!node) return;
    if (still()) { standStill(); return; }
    standing = false;
    if (running) return;
    running = true;
    if (moving) {
      var end = moving.effect && moving.effect.getComputedTiming().endTime;
      if (moving.currentTime != null && end != null && moving.currentTime >= end) moving.finish();   // it ended just as the tab went away: carry on from the end
      else { if (kind === 'hop') node.classList.add('run'); moving.play(); }
    }
    else if (mode === 'home') { if (!keepHome) timer = setTimeout(emerge, Math.max(900, homeUntil - Date.now())); }
    else if (keepHome) go();                       // sent home while away: off it goes
    else { standFor(1200 + Math.random() * 3300); cheerIfWanted(); }   // carry on resting as it was
  }

  function stop() {
    running = false;
    clearTimers();
    if (moving) moving.pause();
    if (node) node.classList.remove('run', 'blink');
  }

  // the window (or the page's scrollbar) changed size: keep its place along the edges, in the new size, straight away
  // (a cheap transform write; it returns at once when the size has not changed)
  function onResize() { reflow(); }
  function reflow() {
    if (!node || !document.body.contains(node)) return;
    var g = geo(), old = lastG;
    if (old && old.vw === g.vw && old.vh === g.vh) return;
    if (standing) { place(keepHome ? denS() : denS() + 50, g); if (bubble && bubble.classList.contains('on')) placeBubble(); return; }
    if (!moving && mode !== 'home') {               // standing between trips: same spot in the new size, bubble and timers kept
      place(old && old.P ? rescale(s, old, g) : s, g);
      if (edgeOf(s, g) !== 0) node.classList.remove('front');
      if (bubble && bubble.classList.contains('on')) placeBubble();
      return;
    }
    hush();
    if (mode === 'home' && !moving) { place(denS(), g); return; }
    var x = s;
    if (moving) {
      var k = kind, m = moving;
      if (k === 'hop') x = whereNow(m);
      halt();
      if (k === 'enter') { inDen(); return; }
      if (k === 'emerge') { place(denS(), g); outOfDen(); return; }
    }
    place(old && old.P ? rescale(x, old, g) : x, g);
    if (edgeOf(s, g) !== 0) node.classList.remove('front');
    if (running) standFor(keepHome ? 250 : 600 + Math.random() * 1200);   // then carry on (home, if it was on its way there)
  }

  // ---------------------------------------------------------------- the button by the den
  function paintButton() {
    if (!btn) return;
    btn.textContent = keepHome ? '\uD83D\uDC3E' : '\uD83C\uDFE0';   // paw prints : house
    var label = keepHome ? 'Let Sam out to hop around' : 'Send Sam home to his den';
    btn.title = label;
    btn.setAttribute('aria-label', label);
  }

  function sendHome() {
    hush(); cheerWanted = 0;
    if (standing) { standStill(); return; }
    if (kind === 'enter') return;                  // already going in; it stays in
    if (mode === 'home' && !moving) { clearTimers(); homeUntil = 0; return; }
    if (kind === 'emerge') { var y = curY(); halt(); mode = 'out'; place(denS()); enter(y); return; }   // goes back down from where it is
    if (moving && kind === 'hop') { var x = whereNow(moving); halt(); place(x); }
    clearTimers();
    mode = 'going';
    if (running) go();                             // hops home at speed (start() sends it when the tab is back)
  }

  function letOut() {
    if (standing) { standStill(); return; }
    var y;
    if (kind === 'enter') { y = curY(); halt(); inDen(); }   // on its way in: comes straight back up from where it is
    if (mode === 'home') {
      clearTimers(); homeUntil = 0;
      if (running) emerge(y);
      return;
    }
    if (moving && kind === 'hop') { var x = whereNow(moving); halt(); place(x); }   // on its way home: carries on as usual
    mode = 'out';
    if (running) rest();
  }

  function toggleHome() {
    keepHome = !keepHome;
    lsSet(KEY_HOME, keepHome ? '1' : null);
    paintButton();
    if (!node) return;
    if (keepHome) sendHome(); else letOut();
  }

  function wire() {
    if (wired) return;
    wired = true;
    document.addEventListener('visibilitychange', function () {
      if (!node || !document.body.contains(node)) return;
      if (document.hidden) stop(); else start();
    });
    window.addEventListener('resize', onResize);
    window.addEventListener('storage', function (ev) {   // the button pressed in another tab of the dashboard
      if (ev.key !== KEY_HOME || (ev.newValue === '1') === keepHome) return;
      keepHome = !keepHome;
      paintButton();
      if (node && document.body.contains(node)) { if (keepHome) sendHome(); else letOut(); }
    });
    if (window.ResizeObserver) new ResizeObserver(onResize).observe(document.documentElement);
    var mq = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)');
    var onMotion = function () {
      if (!node || !document.body.contains(node)) return;
      stop();
      if (!document.hidden) start();
    };
    if (mq && mq.addEventListener) mq.addEventListener('change', onMotion);
    else if (mq && mq.addListener) mq.addListener(onMotion);
    // "great job!" after a save, at most about once a minute
    if (SAM.toast && !SAM.toast.quokka) {
      var toast = SAM.toast;
      SAM.toast = function (msg, isErr) {
        var out = toast.apply(this, arguments);
        try {
          if (!isErr && /^(Saved|Approved|Wrote)\b|written to the tracker/i.test(String(msg || '')) && Date.now() - lastCheer > 60000) {
            if (say('great job!')) lastCheer = Date.now(); else if (!keepHome) cheerWanted = Date.now();   // or at its next stop
          }
        } catch (e) { /* the quokka must never break a save */ }
        return out;
      };
      SAM.toast.quokka = true;
    }
  }

  // called after every page build (the shell clears the body): put the quokka and its den back, or take them away.
  // An animation keeps running while the quokka is briefly out of the page and simply carries on when it is back.
  function mount() {
    if (!allowed()) {
      var k = kind;
      if (moving && k === 'hop') place(whereNow(moving));
      stop(); halt(); hush();
      if (node && (k === 'enter' || k === 'emerge')) { inDen(); if (k === 'emerge') homeUntil = 0; }
      [node, den, bubble, btn].forEach(function (el) { if (el && el.parentNode) el.parentNode.removeChild(el); });
      return;
    }
    css();
    if (!node) {
      node = document.createElement('div');
      node.className = 'quokka home';
      node.setAttribute('aria-hidden', 'true');
      var fr = document.createElement('i'); fr.className = 'qk-front';
      var sd = document.createElement('i'); sd.className = 'qk-side';
      node.appendChild(fr); node.appendChild(sd);
      den = document.createElement('div'); den.className = 'qk-den'; den.setAttribute('aria-hidden', 'true');
      bubble = document.createElement('div'); bubble.className = 'qk-say'; bubble.setAttribute('aria-hidden', 'true');
      btn = document.createElement('button'); btn.type = 'button'; btn.className = 'qk-btn';
      btn.addEventListener('click', toggleHome);
      keepHome = lsGet(KEY_HOME) === '1';
      paintButton();
      mode = 'home';
      place(denS());
    }
    wire();
    [den, node, bubble, btn].forEach(function (el) { if (!document.body.contains(el)) document.body.appendChild(el); });
    if (!running) reflow();                        // back after Hide: the window may have changed size meanwhile
    if (!running && !document.hidden) start();
  }

  function set(on) {
    lsSet(KEY, on ? null : 'off');
    mount();
  }

  SAM.quokka = { mount: mount, set: set, allowed: allowed, offForEveryone: offForEveryone };
})();
