#!/usr/bin/env python3
"""jpg2fluffy.py: turn one picture into a single HTML page showing it as a fluffy 3D object.

Usage:
    python3 jpg2fluffy.py input.jpg [output.html]           fluffy, chubby soft toy, long clumped fur (default)
    python3 jpg2fluffy.py input.jpg [output.html] --pile    short dense pile instead

Standard library only. The picture is embedded in the HTML; the browser does the rest:
  cut-out (plain background removed, or the PNG's own alpha)
  -> 2D distance field -> inflated into a 3D SDF (union of inscribed balls, smoothed)
  -> Surface Nets mesh -> shell fur (clumped strands) over a fabric body, glossy button eyes/nose
     (Three.js, loaded from jsdelivr: needs internet).
Best with a subject on a plain background, or a PNG cut-out.
Several separate objects in one picture -> one page each: output-1.html, output-2.html, ...
(splitting reads the pixels with Pillow if installed, otherwise macOS's built-in sips; PNGs need neither).
"""
import base64
import html
import mimetypes
import pathlib
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib

TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
html,body{margin:0;height:100%;overflow:hidden;background:#f2efe9}
canvas{display:block;width:100%;height:100%;touch-action:none;cursor:grab}
#msg{position:fixed;inset:0;display:grid;place-items:center;font:15px system-ui,sans-serif;color:#555;pointer-events:none}
</style>
<script type="importmap">
{"imports":{"three":"https://cdn.jsdelivr.net/npm/three@0.170.0/build/three.module.js","three/addons/":"https://cdn.jsdelivr.net/npm/three@0.170.0/examples/jsm/"}}
</script>
</head>
<body>
<canvas id="c"></canvas><div id="msg"></div>
<script type="module">
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
const STYLE = '__STYLE__';   // 'fluffy' | 'pile'
const SRC = '__IMG__';
const GLSL_HASH = 'vec3 hash3(vec3 p) { p = fract(p * vec3(0.1031, 0.1030, 0.0973)); p += dot(p, p.yxz + 33.33); return fract((p.xxy + p.yxx) * p.zyx); }';
const msg = document.getElementById('msg');
try { await main(); } catch (e) { msg.textContent = '出錯了：' + e.message; console.error(e); }

async function main() {
  const TEX = 512;      // texture resolution (longest side)
  const GRID = 160;     // geometry grid resolution (longest side)
  const ZS = STYLE === 'fluffy' ? 1.12 : 0.95;   // front-back thickness relative to a perfectly round inflation (>1: chubbier than round)

  // ---------- 1. decode ----------
  const img = await new Promise((res, rej) => { const i = new Image(); i.onload = () => res(i); i.onerror = () => rej(new Error('圖片讀不出來')); i.src = SRC; });
  const s0 = Math.min(1, TEX / Math.max(img.naturalWidth, img.naturalHeight));
  const W = Math.max(1, Math.round(img.naturalWidth * s0)), H = Math.max(1, Math.round(img.naturalHeight * s0));
  const c0 = document.createElement('canvas'); c0.width = W; c0.height = H;
  const x0 = c0.getContext('2d', { willReadFrequently: true }); x0.drawImage(img, 0, 0, W, H);
  const px = x0.getImageData(0, 0, W, H).data, N0 = W * H;

  // ---------- 2. cut-out mask ----------
  const fg = new Uint8Array(N0);
  let hasAlpha = false; for (let i = 3; i < px.length; i += 4) if (px[i] < 250) { hasAlpha = true; break; }
  if (hasAlpha) { for (let i = 0; i < N0; i++) fg[i] = px[i * 4 + 3] > 128 ? 1 : 0; }
  else {
    // background = colour of the border; flood-fill it from the edges so enclosed light areas stay in
    const rs = [], gs_ = [], bs = [], take = i => { rs.push(px[i * 4]); gs_.push(px[i * 4 + 1]); bs.push(px[i * 4 + 2]); };
    for (let x = 0; x < W; x++) { take(x); take((H - 1) * W + x); }
    for (let y = 0; y < H; y++) { take(y * W); take(y * W + W - 1); }
    const med = a => a.sort((p, q) => p - q)[a.length >> 1], R = med(rs), G = med(gs_), B = med(bs);
    const bgl = new Uint8Array(N0);
    for (let i = 0; i < N0; i++) { const dr = px[i * 4] - R, dg = px[i * 4 + 1] - G, db = px[i * 4 + 2] - B; bgl[i] = dr * dr + dg * dg + db * db < 1600 ? 1 : 0; }
    const seen = new Uint8Array(N0), st = [], seed = i => { if (bgl[i] && !seen[i]) { seen[i] = 1; st.push(i); } };
    for (let x = 0; x < W; x++) { seed(x); seed((H - 1) * W + x); }
    for (let y = 0; y < H; y++) { seed(y * W); seed(y * W + W - 1); }
    while (st.length) { const i = st.pop(), x = i % W; if (x > 0) seed(i - 1); if (x < W - 1) seed(i + 1); if (i >= W) seed(i - W); if (i < N0 - W) seed(i + W); }
    for (let i = 0; i < N0; i++) fg[i] = seen[i] ? 0 : 1;
  }
  // drop specks: keep components at least 3% the size of the largest
  const lab = new Int32Array(N0).fill(-1), areas = [], boxes = [], stk = [];
  for (let i = 0; i < N0; i++) {
    if (!fg[i] || lab[i] >= 0) continue;
    const id = areas.length; let a = 0, bx0 = 1e9, by0 = 1e9, bx1 = -1, by1 = -1; lab[i] = id; stk.push(i);
    while (stk.length) {
      const p = stk.pop(), x = p % W, y = (p / W) | 0; a++;
      if (x < bx0) bx0 = x; if (x > bx1) bx1 = x; if (y < by0) by0 = y; if (y > by1) by1 = y;
      for (const q of [x > 0 ? p - 1 : -1, x < W - 1 ? p + 1 : -1, y > 0 ? p - W : -1, y < H - 1 ? p + W : -1]) if (q >= 0 && fg[q] && lab[q] < 0) { lab[q] = id; stk.push(q); }
    }
    areas.push(a); boxes.push([bx0, by0, bx1, by1]);
  }
  if (!areas.length) throw new Error('沒找到主體：背景需要是純色，或者用帶透明背景的 PNG');
  const big = Math.max(...areas), keep = areas.map(a => a >= big * 0.03), bigId = areas.indexOf(big);
  let mx0 = 1e9, my0 = 1e9, mx1 = -1, my1 = -1;
  for (let i = 0; i < N0; i++) { fg[i] = lab[i] >= 0 && keep[lab[i]] ? 1 : 0; }
  boxes.forEach((b, id) => { if (!keep[id]) return; mx0 = Math.min(mx0, b[0]); my0 = Math.min(my0, b[1]); mx1 = Math.max(mx1, b[2]); my1 = Math.max(my1, b[3]); });

  // ---------- 3. crop with a margin ----------
  const mg = Math.round(0.08 * Math.max(mx1 - mx0, my1 - my0)) + 3;
  const ox = mx0 - mg, oy = my0 - mg, cw = mx1 - mx0 + 1 + 2 * mg, ch = my1 - my0 + 1 + 2 * mg, n = cw * ch;
  const C = new Uint8ClampedArray(n * 4), M = new Uint8Array(n);
  for (let y = 0; y < ch; y++) for (let x = 0; x < cw; x++) {
    const sx = x + ox, sy = y + oy, i = y * cw + x;
    if (sx < 0 || sy < 0 || sx >= W || sy >= H) continue;
    const j = sy * W + sx; M[i] = fg[j]; C[i * 4] = px[j * 4]; C[i * 4 + 1] = px[j * 4 + 1]; C[i * 4 + 2] = px[j * 4 + 2];
  }
  // colour mask is the cut-out minus its 1px rim, so anti-aliased background pixels never colour the fur
  const cm = new Uint8Array(n);
  for (let y = 1; y < ch - 1; y++) for (let x = 1; x < cw - 1; x++) { const i = y * cw + x; cm[i] = M[i] & M[i - 1] & M[i + 1] & M[i - cw] & M[i + cw]; }
  if (!cm.some(v => v)) cm.set(M);

  // ---------- 4. front texture = picture with colours pushed outward ----------
  fillOutward(C, cm, cw, ch);
  const frontTex = toTex(C, cw, ch);

  // ---------- 4b. small dark blobs inside the subject (eyes, nose, mouth) become glossy plastic ----------
  const GM = new Float32Array(n);
  {
    const dk = new Uint8Array(n), dl = new Int32Array(n).fill(-1), kept = new Uint8Array(n);
    let area = 0; for (let i = 0; i < n; i++) { area += M[i]; dk[i] = cm[i] && 0.299 * C[i * 4] + 0.587 * C[i * 4 + 1] + 0.114 * C[i * 4 + 2] < 72 ? 1 : 0; }
    for (let i = 0; i < n; i++) {
      if (!dk[i] || dl[i] >= 0) continue;
      const comp = [i]; let rim = false; dl[i] = 1;
      for (let h = 0; h < comp.length; h++) {
        const p = comp[h], x = p % cw;
        for (const q of [x > 0 ? p - 1 : -1, x < cw - 1 ? p + 1 : -1, p - cw, p + cw]) {
          if (q < 0 || q >= n) continue;
          if (!cm[q]) rim = true;                       // touches the outline: a drawn contour, not an eye
          if (dk[q] && dl[q] < 0) { dl[q] = 1; comp.push(q); }
        }
      }
      if (!rim && comp.length <= area * 0.05) for (const p of comp) kept[p] = 1;
    }
    // closing (dilate then erode) so the painted highlight dot inside an eye counts as eye
    const r = Math.max(2, Math.round(0.012 * Math.max(cw, ch))), r2 = r * r, d1 = edt(kept, cw, ch), nd = new Uint8Array(n);
    for (let i = 0; i < n; i++) nd[i] = d1[i] <= r2 ? 0 : 1;
    const d2 = edt(nd, cw, ch);
    for (let i = 0; i < n; i++) GM[i] = d2[i] > r2 && cm[i] ? 1 : 0;
    boxBlur(GM, cw, ch, 1);
  }
  const GT = new Uint8ClampedArray(n * 4);
  for (let i = 0; i < n; i++) { const v = GM[i] * 255; GT[i * 4] = GT[i * 4 + 1] = GT[i * 4 + 2] = v; GT[i * 4 + 3] = 255; }
  const glossTex = toTex(GT, cw, ch, false);

  // ---------- 4c. back texture = blurred front, leaving the glossy details out (the back of a plush is plain) ----------
  const pr = new Float32Array(n), pg = new Float32Array(n), pb = new Float32Array(n), pm = new Float32Array(n);
  for (let i = 0; i < n; i++) { const m = cm[i] * (1 - GM[i]); pm[i] = m; pr[i] = C[i * 4] * m; pg[i] = C[i * 4 + 1] * m; pb[i] = C[i * 4 + 2] * m; }
  const rb = Math.max(3, Math.round(0.035 * Math.max(cw, ch)));
  for (let it = 0; it < 2; it++) for (const a of [pr, pg, pb, pm]) boxBlur(a, cw, ch, rb);
  const Bk = new Uint8ClampedArray(n * 4);
  for (let i = 0; i < n; i++) {
    const m = pm[i]; Bk[i * 4 + 3] = 255;
    if (m > 1e-4) { Bk[i * 4] = pr[i] / m; Bk[i * 4 + 1] = pg[i] / m; Bk[i * 4 + 2] = pb[i] / m; }
    else { Bk[i * 4] = C[i * 4]; Bk[i * 4 + 1] = C[i * 4 + 1]; Bk[i * 4 + 2] = C[i * 4 + 2]; }
  }
  const backTex = toTex(Bk, cw, ch);

  // ---------- 5. geometry grid: coverage + luminance ----------
  const gsc = GRID / Math.max(cw, ch), gw = Math.max(8, Math.round(cw * gsc)), gh = Math.max(8, Math.round(ch * gsc)), gn = gw * gh;
  const al = new Float32Array(gn), Lg = new Float32Array(gn), Eg = new Float32Array(gn);
  for (let gy = 0; gy < gh; gy++) {
    const sy0 = Math.min(ch - 1, Math.floor(gy * ch / gh)), sy1 = Math.max(sy0 + 1, Math.floor((gy + 1) * ch / gh));
    for (let gx = 0; gx < gw; gx++) {
      const sx0 = Math.min(cw - 1, Math.floor(gx * cw / gw)), sx1 = Math.max(sx0 + 1, Math.floor((gx + 1) * cw / gw));
      let sm = 0, sl = 0, se = 0, cnt = 0;
      for (let y = sy0; y < sy1 && y < ch; y++) for (let x = sx0; x < sx1 && x < cw; x++) { const i = y * cw + x; sm += M[i]; se += GM[i]; sl += 0.299 * C[i * 4] + 0.587 * C[i * 4 + 1] + 0.114 * C[i * 4 + 2]; cnt++; }
      al[gy * gw + gx] = sm / cnt; Lg[gy * gw + gx] = sl / cnt / 255; Eg[gy * gw + gx] = se / cnt;
    }
  }
  const ins = new Uint8Array(gn), outs = new Uint8Array(gn);
  for (let i = 0; i < gn; i++) { ins[i] = al[i] >= 0.5 ? 1 : 0; outs[i] = 1 - ins[i]; }

  // ---------- 6. 2D signed distance -> inflated height (union of inscribed balls) ----------
  const dIn = edt(outs, gw, gh), dOut = edt(ins, gw, gh), S = new Float32Array(gn);
  for (let i = 0; i < gn; i++) S[i] = ins[i] ? Math.sqrt(dIn[i]) - 0.5 : -(Math.sqrt(dOut[i]) - 0.5);
  const Hh = balls(ins, S, gw, gh);
  // G(x,y) is half-thickness inside, minus the distance outside; blurring it is the smooth union
  const Gf = new Float32Array(gn); let gmax = 0;
  for (let i = 0; i < gn; i++) Gf[i] = ins[i] ? Hh[i] * ZS : S[i];
  boxBlur(Gf, gw, gh, 1); boxBlur(Gf, gw, gh, 1); if (STYLE === 'fluffy') boxBlur(Gf, gw, gh, 1);
  // the glossy blobs are inflated the same way and stand out of the front like sewn-on buttons
  const Gfr = new Float32Array(Gf);
  {
    const eye = new Uint8Array(gn), ne = new Uint8Array(gn);
    for (let i = 0; i < gn; i++) { eye[i] = ins[i] && Eg[i] > 0.45 ? 1 : 0; ne[i] = 1 - eye[i]; }
    const de = edt(ne, gw, gh), Se = new Float32Array(gn);
    for (let i = 0; i < gn; i++) Se[i] = eye[i] ? Math.sqrt(de[i]) - 0.3 : 0;
    const He = balls(eye, Se, gw, gh); boxBlur(He, gw, gh, 1);
    for (let i = 0; i < gn; i++) Gfr[i] += He[i] * 0.9;
  }
  for (let i = 0; i < gn; i++) if (Gfr[i] > gmax) gmax = Gfr[i];

  // fur gets shorter over drawn lines and details (eyes, outlines), so they stay readable
  const ct = new Float32Array(gn), fm = new Float32Array(gn);
  for (let y = 1; y < gh - 1; y++) for (let x = 1; x < gw - 1; x++) { const i = y * gw + x, l = Lg[i]; ct[i] = Math.max(Math.abs(l - Lg[i - 1]), Math.abs(l - Lg[i + 1]), Math.abs(l - Lg[i - gw]), Math.abs(l - Lg[i + gw])); }
  for (let y = 1; y < gh - 1; y++) for (let x = 1; x < gw - 1; x++) {
    const i = y * gw + x; let m = 0; for (let dy = -1; dy <= 1; dy++) for (let dx = -1; dx <= 1; dx++) m = Math.max(m, ct[i + dy * gw + dx]);
    fm[i] = 1 - 0.7 * sstep(0.05, 0.2, m);
  }
  const near = new Float32Array(Eg); boxBlur(near, gw, gh, 2); boxBlur(near, gw, gh, 2);
  for (let i = 0; i < gn; i++) fm[i] *= 1 - 0.85 * sstep(0.01, 0.2, near[i]);

  // ---------- 7. Surface Nets on F(x,y,z) = |z| - G(x,y)  (front uses the bulged G) ----------
  const Zm = Math.ceil(gmax) + 2, nz = 2 * Zm + 1, nxy = gw * gh, F = new Float32Array(nxy * nz);
  for (let k = 0; k < nz; k++) { const z = k - Zm, o = k * nxy; for (let i = 0; i < nxy; i++) F[o + i] = z > 0 ? z - Gfr[i] : -z - Gf[i]; }
  const mesh = surfaceNets(F, gw, gh, nz);
  const bil = (A, x, y) => { x = clamp(x, 0, gw - 1.001); y = clamp(y, 0, gh - 1.001); const ix = x | 0, iy = y | 0, fx = x - ix, fy = y - iy, i = iy * gw + ix;
    return (A[i] * (1 - fx) + A[i + 1] * fx) * (1 - fy) + (A[i + gw] * (1 - fx) + A[i + gw + 1] * fx) * fy; };
  let curG = Gf; const sg = (x, y) => bil(curG, x, y);
  const sf = (x, y) => { x = clamp(x, 0, gw - 1.001); y = clamp(y, 0, gh - 1.001); return fm[Math.round(y) * gw + Math.round(x)]; };

  // ---------- 8. attributes in world units (largest side = 2.2) ----------
  const nv = mesh.nv, P = mesh.P, sc = 2.2 / Math.max(gw, gh), cxg = (gw - 1) / 2, cyg = (gh - 1) / 2;
  const pos = new Float32Array(nv * 3), nor = new Float32Array(nv * 3), uv = new Float32Array(nv * 2), side = new Float32Array(nv), fur = new Float32Array(nv);
  for (let v = 0; v < nv; v++) {
    let x = P[v * 3], y = P[v * 3 + 1], z = P[v * 3 + 2] - Zm;
    for (let it = 0; it < 2; it++) {    // Newton steps onto |z| = G(x,y)
      curG = z > 0 ? Gfr : Gf;
      const gx = (sg(x + 0.5, y) - sg(x - 0.5, y)), gy = (sg(x, y + 0.5) - sg(x, y - 0.5)), gz = z / Math.sqrt(z * z + 4);
      const f = Math.abs(z) - sg(x, y), g2 = gx * gx + gy * gy + gz * gz || 1; let s = f / g2; const stp = Math.abs(s) * Math.sqrt(g2); if (stp > 0.7) s *= 0.7 / stp;
      x += gx * s; y += gy * s; z -= gz * s;
    }
    curG = z > 0 ? Gfr : Gf;
    const gx = (sg(x + 0.5, y) - sg(x - 0.5, y)), gy = (sg(x, y + 0.5) - sg(x, y - 0.5)), gz = z / Math.sqrt(z * z + 4), gl = Math.hypot(gx, gy, gz) || 1;
    pos[v * 3] = (x - cxg) * sc; pos[v * 3 + 1] = -(y - cyg) * sc; pos[v * 3 + 2] = z * sc;
    nor[v * 3] = -gx / gl; nor[v * 3 + 1] = gy / gl; nor[v * 3 + 2] = gz / gl;
    uv[v * 2] = (x + 0.5) / gw; uv[v * 2 + 1] = 1 - (y + 0.5) / gh;
    side[v] = 1 - sstep(-1.5, 1.5, z); fur[v] = sf(x, y);
  }
  const I = mesh.I; for (let t = 0; t < I.length; t += 3) { const a = I[t + 1]; I[t + 1] = I[t + 2]; I[t + 2] = a; }   // y was flipped
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(pos, 3)); geo.setAttribute('normal', new THREE.BufferAttribute(nor, 3));
  geo.setAttribute('uv', new THREE.BufferAttribute(uv, 2)); geo.setAttribute('side', new THREE.BufferAttribute(side, 1));
  geo.setAttribute('furMask', new THREE.BufferAttribute(fur, 1)); geo.setIndex(new THREE.BufferAttribute(I, 1));
  geo.computeBoundingBox(); geo.computeBoundingSphere();

  // fur scale follows the biggest single subject, so a sheet of small stickers gets proportionally short fur
  const bb = boxes[bigId], subj = Math.max(bb[2] - bb[0], bb[3] - bb[1]) * (gw / cw) * sc, fs = clamp(subj / 2, 0.15, 1.2);

  // ---------- 9. scene ----------
  const canvas = document.getElementById('c');
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2)); renderer.toneMapping = THREE.NeutralToneMapping; renderer.toneMappingExposure = STYLE === 'fluffy' ? 0.72 : 1;
  const scene = new THREE.Scene(); scene.background = new THREE.Color('#f2efe9');
  scene.environment = new THREE.PMREMGenerator(renderer).fromScene(new RoomEnvironment(), 0.04).texture; scene.environmentIntensity = 0.45;
  scene.add(new THREE.HemisphereLight('#f3f8ff', '#d9c7a8', 1.1));
  const key = new THREE.DirectionalLight('#fff1df', 2.6); key.position.set(3, 5, 5); scene.add(key);
  const fill = new THREE.DirectionalLight('#dcecff', 0.8); fill.position.set(-5, 2, 3); scene.add(fill);
  const rim = new THREE.DirectionalLight('#ffffff', 1.4); rim.position.set(-1, 4, -6); scene.add(rim);

  // ---------- 10. materials ----------
  // body: fabric colour (darker under long fur), glossy plastic where GM says so, optional short-pile bump
  const FLUFFY = STYLE === 'fluffy', PK = 40 / fs;
  const UB = { uBack: { value: backTex }, uGloss: { value: glossTex }, uPile: { value: PK }, uAmp: { value: FLUFFY ? 0 : 0.3 / PK }, uUnder: { value: FLUFFY ? 0.68 : 1 } };
  const mat = new THREE.MeshPhysicalMaterial({ map: frontTex, roughness: 1, sheen: 0.7, sheenRoughness: 0.4, sheenColor: new THREE.Color('#ffffff'), clearcoat: 1, clearcoatRoughness: 0.06 });
  mat.onBeforeCompile = sh => {
    Object.assign(sh.uniforms, UB);
    sh.vertexShader = sh.vertexShader.replace('#include <common>', `#include <common>
attribute float side; varying vec3 vBase; varying float vSide;`).replace('#include <begin_vertex>', `#include <begin_vertex>
vBase = position; vSide = side;`);
    sh.fragmentShader = sh.fragmentShader.replace('#include <common>', `#include <common>
uniform sampler2D uBack; uniform sampler2D uGloss; uniform float uPile; uniform float uAmp; uniform float uUnder;
varying vec3 vBase; varying float vSide;
${GLSL_HASH}
vec2 pile(vec3 p) {   // x: tuft height (1 on a tuft, 0 in the groove between tufts), y: per-tuft random
  vec3 ip = floor(p), fp = p - ip; float f1 = 9.0, f2 = 9.0, id = 0.0;
  for (int k = -1; k <= 1; k++) for (int j = -1; j <= 1; j++) for (int i = -1; i <= 1; i++) {
    vec3 o = vec3(float(i), float(j), float(k)), r = hash3(ip + o), dv = o + 0.3 + 0.4 * r - fp; float d = dot(dv, dv);
    if (d < f1) { f2 = f1; f1 = d; id = fract(r.x * 13.7 + r.z * 5.3); } else if (d < f2) f2 = d;
  }
  f1 = sqrt(f1); f2 = sqrt(f2);
  return vec2(0.55 * smoothstep(0.0, 0.45, f2 - f1) + 0.45 * (1.0 - smoothstep(0.0, 0.9, f1)), id);
}
vec3 pileBump(vec3 p, vec3 n, float h, float fd) {   // derivative bump mapping (Mikkelsen)
  vec3 sx = dFdx(p), sy = dFdy(p), r1 = cross(sy, n), r2 = cross(n, sx);
  float det = dot(sx, r1) * fd;
  return normalize(abs(det) * n - sign(det) * (dFdx(h) * r1 + dFdy(h) * r2));
}`)
      .replace('#include <map_fragment>', `
vec2 pl = vec2(0.6, 0.5); float pfade = 0.0;
if (uAmp > 0.0) { vec3 kp = vBase * uPile; pl = pile(kp); pfade = 1.0 - smoothstep(0.35, 0.8, length(fwidth(kp))); }   // fade before it aliases
float pileH = mix(0.6, pl.x, pfade);
float gloss = texture2D(uGloss, vMapUv).r * (1.0 - vSide);
vec3 fabric = mix(texture2D(map, vMapUv).rgb, texture2D(uBack, vMapUv).rgb, vSide);
diffuseColor.rgb *= fabric * mix(uUnder * mix(0.8, 1.03, pileH) * (1.0 + (pl.y - 0.5) * 0.12 * pfade), 1.0, gloss);`)
      .replace('#include <roughnessmap_fragment>', `float roughnessFactor = mix(roughness, 0.2, gloss);`)
      .replace('#include <normal_fragment_maps>', `#include <normal_fragment_maps>
if (uAmp > 0.0) normal = pileBump(-vViewPosition, normal, pileH * uAmp * (1.0 - gloss), faceDirection);`)
      .replace('#include <lights_physical_fragment>', `#include <lights_physical_fragment>
material.clearcoat *= gloss;
material.sheenColor *= mix(vec3(1.0), fabric / max(max(fabric.r, fabric.g), max(fabric.b, 0.04)), 0.75) * (1.0 - gloss);`);
  };
  const obj = new THREE.Mesh(geo, mat);

  // fur: shells pushed out along the normal. fluffy: soft tufts (cones around 3D Worley clump centres, edges
  // broken up by strands). pile: one short strand per 3D Worley cell; strands thinner than a pixel turn into
  // their average coverage (no sparkle).
  const FP = FLUFFY
    ? { layers: 32, len: 0.085, den: 60, clumpDen: 15, clump: 1, rad: 0, root: 0.68, bald: 0.0, far: 1, grav: -0.3 }
    : { layers: 8, len: 0.014, den: 220, clumpDen: 1, clump: 0.0, rad: 0.36, root: 0.96, bald: 0.3, far: 0, grav: 0 };
  const UF = { uLen: { value: FP.len * fs }, uLayers: { value: FP.layers }, uGravity: { value: new THREE.Vector3(0, FP.grav, 0) },
    uDen: { value: FP.den / fs }, uClumpDen: { value: FP.clumpDen / fs }, uClump: { value: FP.clump }, uRad: { value: FP.rad },
    uRoot: { value: FP.root }, uBald: { value: FP.bald }, uFar: { value: FP.far }, uBack: { value: backTex }, uGloss: { value: glossTex } };
  const fm2 = new THREE.MeshPhysicalMaterial({ map: frontTex, roughness: 0.95, alphaToCoverage: true });   // no sheen here: it adds up over the shells into a white rim
  fm2.onBeforeCompile = sh => {
    Object.assign(sh.uniforms, UF);
    sh.vertexShader = sh.vertexShader.replace('#include <common>', `#include <common>
attribute float side; attribute float furMask; uniform float uLen; uniform float uLayers; uniform vec3 uGravity;
varying vec3 vBase; varying float vH; varying float vSide;`).replace('#include <begin_vertex>', `
vH = float(gl_InstanceID + 1) / uLayers; vBase = position; vSide = side;
float fl = uLen * furMask;
vec3 transformed = position + normal * fl * vH + uGravity * fl * vH * vH;`);
    sh.fragmentShader = sh.fragmentShader.replace('#include <common>', `#include <common>
uniform float uDen; uniform float uClumpDen; uniform float uClump; uniform float uRad; uniform float uRoot; uniform float uBald; uniform float uFar;
uniform sampler2D uBack; uniform sampler2D uGloss; varying vec3 vBase; varying float vH; varying float vSide;
${GLSL_HASH}
vec4 nearest(vec3 q) {   // xyz: nearest feature point (same units as q), w: squared distance to it
  vec3 ip = floor(q), fp = q - ip; vec4 b = vec4(0.0, 0.0, 0.0, 9.0);
  for (int k = -1; k <= 1; k++) for (int j = -1; j <= 1; j++) for (int i = -1; i <= 1; i++) {
    vec3 o = vec3(float(i), float(j), float(k)), pt = o + 0.1 + 0.8 * hash3(ip + o), dv = pt - fp; float d = dot(dv, dv);
    if (d < b.w) b = vec4(ip + pt, d);
  }
  return b;
}`)
      .replace('#include <map_fragment>', `
float gloss = texture2D(uGloss, vMapUv).r * (1.0 - vSide);
if (gloss > 0.2) discard;
float cov, shade;
if (uClump > 0.0) {
  // tufts: each clump centre grows a soft cone of fur that narrows toward its tip; neighbouring cones overlap
  // at the root, so the surface reads as soft lumps. Single strands only break up the cone's edge.
  vec3 cq = vBase * uClumpDen; vec4 c = nearest(cq); vec3 ct = hash3(floor(c.xyz) + 31.0);
  float tl = 0.7 + 0.3 * ct.x, t = vH / tl;
  if (t > 1.0) discard;
  vec4 s = nearest(vBase * uDen); vec3 r = hash3(floor(s.xyz) + 17.0);
  float dc = sqrt(c.w) + (r.x - 0.5) * 0.32 * smoothstep(0.0, 0.7, t);   // wispy edge
  float R = 0.8 * (1.0 - pow(t, 1.4)) + 0.05;
  float e = 0.15 + min(length(dFdx(cq)), length(dFdy(cq)));   // soft enough that the shells don't show as terraces
  cov = smoothstep(R + e, R - e, dc);
  shade = mix(uRoot, 1.0, pow(vH, 0.6)) * mix(0.9, 1.0, clamp(1.0 - dc / R, 0.0, 1.0)) * (0.96 + 0.08 * ct.y);
} else {
  vec3 q = vBase * uDen; vec4 s = nearest(q); vec3 r = hash3(floor(s.xyz) + 17.0);
  float len = r.z < uBald ? 0.0 : 0.55 + 0.45 * r.x;
  if (vH > len) discard;
  float t = vH / max(len, 0.001), rad = uRad * pow(1.0 - t, 0.7) + 0.03;
  float px = min(length(dFdx(q)), length(dFdy(q)));            // one pixel, in strand cells
  cov = smoothstep(rad + px * 0.5, rad - px * 0.5, sqrt(s.w));
  cov = mix(cov, uFar * min(1.0, 2.4 * rad * rad), smoothstep(0.6, 1.3, px));
  shade = mix(uRoot, 1.0, pow(vH, 0.6)) * (0.97 + 0.06 * r.y);
}
if (cov < 0.03) discard;
diffuseColor.a = cov;
vec3 fabric = mix(texture2D(map, vMapUv).rgb, texture2D(uBack, vMapUv).rgb, vSide);
diffuseColor.rgb *= fabric * shade;`)
  };
  const furMesh = new THREE.InstancedMesh(geo, fm2, FP.layers);
  const id4 = new THREE.Matrix4(); for (let i = 0; i < FP.layers; i++) furMesh.setMatrixAt(i, id4);
  furMesh.frustumCulled = false; obj.add(furMesh);
  scene.add(obj);

  // soft contact shadow
  const sc2 = document.createElement('canvas'); sc2.width = sc2.height = 128;
  const g2 = sc2.getContext('2d'), gr = g2.createRadialGradient(64, 64, 0, 64, 64, 64);
  gr.addColorStop(0, 'rgba(0,0,0,1)'); gr.addColorStop(0.55, 'rgba(0,0,0,.5)'); gr.addColorStop(1, 'rgba(0,0,0,0)'); g2.fillStyle = gr; g2.fillRect(0, 0, 128, 128);
  const b3 = geo.boundingBox, shadow = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.MeshBasicMaterial({ map: new THREE.CanvasTexture(sc2), transparent: true, depthWrite: false, color: '#4a3a24', opacity: 0.28 }));
  shadow.rotation.x = -Math.PI / 2; shadow.scale.set((b3.max.x - b3.min.x) * 1.1, Math.max(0.5, (b3.max.z - b3.min.z) * 2.2), 1); shadow.position.set(0, b3.min.y - 0.03, 0); scene.add(shadow);

  const camera = new THREE.PerspectiveCamera(30, 1, 0.02, 100);
  const R = geo.boundingSphere.radius, dist = R / Math.sin(15 * Math.PI / 180) * 1.12;
  camera.position.set(0, R * 0.12, dist);
  const controls = new OrbitControls(camera, canvas);
  controls.target.set(0, 0, 0); controls.enableDamping = true; controls.autoRotate = true; controls.autoRotateSpeed = 1.2; controls.minDistance = R * 1.2; controls.maxDistance = dist * 3;
  const resize = () => { const w = canvas.clientWidth, h = canvas.clientHeight; renderer.setSize(w, h, false); camera.aspect = w / h;
    camera.position.setLength(Math.max(dist, R / Math.sin(Math.atan(Math.tan(15 * Math.PI / 180) * camera.aspect)) * 1.12)); camera.updateProjectionMatrix(); };
  new ResizeObserver(resize).observe(canvas); resize();
  renderer.setAnimationLoop(() => { controls.update(); renderer.render(scene, camera); });
}

// ---------- helpers ----------
function clamp(x, a, b) { return x < a ? a : x > b ? b : x; }
function sstep(a, b, x) { const t = clamp((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); }
function toTex(data, w, h, srgb = true) {
  const c = document.createElement('canvas'); c.width = w; c.height = h; c.getContext('2d').putImageData(new ImageData(data, w, h), 0, 0);
  const t = new THREE.CanvasTexture(c); if (srgb) t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 4; return t;
}
function balls(ins, S, w, h) {   // union of inscribed balls: every ridge (medial) pixel splats a hemisphere of its own radius
  const Hh = new Float32Array(w * h);
  for (let y = 1; y < h - 1; y++) for (let x = 1; x < w - 1; x++) {
    const i = y * w + x; if (!ins[i]) continue;
    const r = S[i]; if (r > Hh[i]) Hh[i] = r;
    if (r < 0.5 || r < S[i - 1] || r < S[i + 1] || r < S[i - w] || r < S[i + w]) continue;
    const R = Math.ceil(r), r2 = r * r;
    for (let dy = -R; dy <= R; dy++) { const yy = y + dy; if (yy < 0 || yy >= h) continue;
      for (let dx = -R; dx <= R; dx++) { const xx = x + dx; if (xx < 0 || xx >= w) continue;
        const v = r2 - dx * dx - dy * dy; if (v <= 0) continue; const j = yy * w + xx; if (!ins[j]) continue;
        const hv = Math.sqrt(v); if (hv > Hh[j]) Hh[j] = hv; } }
  }
  return Hh;
}
function fillOutward(C, mask, w, h) {   // multi-source BFS: every pixel outside the mask takes the colour of the nearest one inside
  const n = w * h, q = new Int32Array(n), done = new Uint8Array(n); let hd = 0, tl = 0;
  for (let i = 0; i < n; i++) { C[i * 4 + 3] = 255; if (mask[i]) { done[i] = 1; q[tl++] = i; } }
  while (hd < tl) {
    const i = q[hd++], x = i % w;
    for (const j of [x > 0 ? i - 1 : -1, x < w - 1 ? i + 1 : -1, i >= w ? i - w : -1, i < n - w ? i + w : -1]) {
      if (j < 0 || done[j]) continue; done[j] = 1; C[j * 4] = C[i * 4]; C[j * 4 + 1] = C[i * 4 + 1]; C[j * 4 + 2] = C[i * 4 + 2]; q[tl++] = j;
    }
  }
}
function boxBlur(a, w, h, r) {
  const t = new Float32Array(a.length), k = 1 / (2 * r + 1);
  for (let y = 0; y < h; y++) { const o = y * w; let s = 0; for (let x = -r; x <= r; x++) s += a[o + clamp(x, 0, w - 1)];
    for (let x = 0; x < w; x++) { t[o + x] = s * k; s += a[o + Math.min(x + r + 1, w - 1)] - a[o + Math.max(x - r, 0)]; } }
  for (let x = 0; x < w; x++) { let s = 0; for (let y = -r; y <= r; y++) s += t[clamp(y, 0, h - 1) * w + x];
    for (let y = 0; y < h; y++) { a[y * w + x] = s * k; s += t[Math.min(y + r + 1, h - 1) * w + x] - t[Math.max(y - r, 0) * w + x]; } }
}
function edt(feat, w, h) {   // exact squared Euclidean distance to the nearest feature pixel (Felzenszwalb & Huttenlocher)
  const INF = 1e20, g = new Float64Array(w * h); for (let i = 0; i < w * h; i++) g[i] = feat[i] ? 0 : INF;
  const m = Math.max(w, h), f = new Float64Array(m), d = new Float64Array(m), v = new Int32Array(m), z = new Float64Array(m + 1);
  const pass = len => { let k = 0; v[0] = 0; z[0] = -INF; z[1] = INF;
    for (let q = 1; q < len; q++) { let s = ((f[q] + q * q) - (f[v[k]] + v[k] * v[k])) / (2 * q - 2 * v[k]);
      while (s <= z[k]) { k--; s = ((f[q] + q * q) - (f[v[k]] + v[k] * v[k])) / (2 * q - 2 * v[k]); }
      k++; v[k] = q; z[k] = s; z[k + 1] = INF; }
    k = 0; for (let q = 0; q < len; q++) { while (z[k + 1] < q) k++; const t = q - v[k]; d[q] = t * t + f[v[k]]; } };
  for (let x = 0; x < w; x++) { for (let y = 0; y < h; y++) f[y] = g[y * w + x]; pass(h); for (let y = 0; y < h; y++) g[y * w + x] = d[y]; }
  for (let y = 0; y < h; y++) { for (let x = 0; x < w; x++) f[x] = g[y * w + x]; pass(w); for (let x = 0; x < w; x++) g[y * w + x] = d[x]; }
  return g;
}
function surfaceNets(F, nx, ny, nz) {
  const nxy = nx * ny, vx = nx - 1, vy = ny - 1, vz = nz - 1, V = new Int32Array(vx * vy * vz).fill(-1), pos = [], cv = new Float32Array(8);
  const off = [0, 1, nx, nx + 1, nxy, nxy + 1, nxy + nx, nxy + nx + 1], E = [[0,1],[2,3],[4,5],[6,7],[0,2],[1,3],[4,6],[5,7],[0,4],[1,5],[2,6],[3,7]];
  let nv = 0;
  for (let k = 0; k < vz; k++) for (let j = 0; j < vy; j++) for (let i = 0; i < vx; i++) {
    const b = i + nx * (j + ny * k); let mask = 0;
    for (let c = 0; c < 8; c++) { const val = F[b + off[c]]; cv[c] = val; if (val < 0) mask |= 1 << c; }
    if (mask === 0 || mask === 255) continue;
    let sx = 0, sy = 0, sz = 0, cnt = 0;
    for (let e = 0; e < 12; e++) { const a = E[e][0], bb = E[e][1], va = cv[a], vb = cv[bb]; if ((va < 0) === (vb < 0)) continue;
      const t = va / (va - vb), ax = a & 1, ay = (a >> 1) & 1, az = (a >> 2) & 1;
      sx += ax + ((bb & 1) - ax) * t; sy += ay + (((bb >> 1) & 1) - ay) * t; sz += az + (((bb >> 2) & 1) - az) * t; cnt++; }
    V[i + vx * (j + vy * k)] = nv++; pos.push(i + sx / cnt, j + sy / cnt, k + sz / cnt);
  }
  const tri = [], cell = (i, j, k) => V[i + vx * (j + vy * k)];
  const quad = (a, b, c, d, axis, sgn) => {
    if (a < 0 || b < 0 || c < 0 || d < 0) return;
    const ux = pos[c*3]-pos[a*3], uy = pos[c*3+1]-pos[a*3+1], uz = pos[c*3+2]-pos[a*3+2], wx = pos[d*3]-pos[b*3], wy = pos[d*3+1]-pos[b*3+1], wz = pos[d*3+2]-pos[b*3+2];
    const nn = axis === 0 ? uy * wz - uz * wy : axis === 1 ? uz * wx - ux * wz : ux * wy - uy * wx;
    if (nn * sgn < 0) { const t = b; b = d; d = t; }
    if (ux * ux + uy * uy + uz * uz < wx * wx + wy * wy + wz * wz) tri.push(a, b, c, a, c, d); else tri.push(a, b, d, b, c, d);
  };
  for (let k = 1; k < nz - 1; k++) for (let j = 1; j < ny - 1; j++) for (let i = 1; i < nx - 1; i++) {
    const q = i + nx * (j + ny * k), inn = F[q] < 0, sgn = inn ? 1 : -1;
    if ((F[q + 1] < 0) !== inn) quad(cell(i, j-1, k-1), cell(i, j, k-1), cell(i, j, k), cell(i, j-1, k), 0, sgn);
    if ((F[q + nx] < 0) !== inn) quad(cell(i-1, j, k-1), cell(i, j, k-1), cell(i, j, k), cell(i-1, j, k), 1, sgn);
    if ((F[q + nxy] < 0) !== inn) quad(cell(i-1, j-1, k), cell(i, j-1, k), cell(i, j, k), cell(i-1, j, k), 2, sgn);
  }
  return { P: new Float32Array(pos), I: new Uint32Array(tri), nv };
}
</script>
</body>
</html>
"""


# ---------- splitting a picture into separate objects (Python side) ----------
MAX_SIDE = 1024   # pictures are analysed and cropped at most this big; the page itself textures at 512


def load_rgba(path):
    """Return (w, h, RGBA bytearray) or None when this machine can't decode the file."""
    try:
        from PIL import Image
        im = Image.open(path).convert('RGBA')
        im.thumbnail((MAX_SIDE, MAX_SIDE))
        return im.width, im.height, bytearray(im.tobytes())
    except ImportError:
        pass
    data = path.read_bytes()
    is_png = data[:8] == b'\x89PNG\r\n\x1a\n'
    if is_png and max(struct.unpack('>II', data[16:24])) <= MAX_SIDE:
        return png_decode(data)
    if not shutil.which('sips'):   # macOS ships sips; elsewhere install Pillow
        return png_decode(data) if is_png else None
    with tempfile.TemporaryDirectory() as td:
        tmp = pathlib.Path(td) / 'in.png'
        cmd = ['sips', '-s', 'format', 'png']
        dims = subprocess.run(['sips', '-g', 'pixelWidth', '-g', 'pixelHeight', str(path)], capture_output=True, text=True).stdout.split()
        nums = [int(t) for t in dims if t.isdigit()]
        if not nums or max(nums) > MAX_SIDE:
            cmd += ['-Z', str(MAX_SIDE)]
        r = subprocess.run(cmd + [str(path), '--out', str(tmp)], capture_output=True)
        return png_decode(tmp.read_bytes()) if r.returncode == 0 and tmp.exists() else None


def png_decode(data):
    pos, idat, pal, trns = 8, [], None, None
    while pos < len(data):
        ln, typ = struct.unpack('>I4s', data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + ln]
        pos += 12 + ln
        if typ == b'IHDR':
            w, h, depth, ct, _, _, interlace = struct.unpack('>IIBBBBB', body)
        elif typ == b'PLTE':
            pal = body
        elif typ == b'tRNS':
            trns = body
        elif typ == b'IDAT':
            idat.append(body)
        elif typ == b'IEND':
            break
    if depth != 8 or interlace or ct not in (0, 2, 3, 4, 6):
        return None
    ch = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[ct]
    raw, stride = zlib.decompress(b''.join(idat)), w * ch
    px, prev, i = bytearray(h * stride), bytearray(stride), 0
    for y in range(h):
        f, line = raw[i], bytearray(raw[i + 1:i + 1 + stride])
        i += 1 + stride
        if f == 1:
            for x in range(ch, stride):
                line[x] = (line[x] + line[x - ch]) & 255
        elif f == 2:
            line = bytearray((a + b) & 255 for a, b in zip(line, prev))
        elif f == 3:
            for x in range(stride):
                line[x] = (line[x] + ((line[x - ch] if x >= ch else 0) + prev[x]) // 2) & 255
        elif f == 4:
            for x in range(stride):
                a_ = line[x - ch] if x >= ch else 0
                b_, c_ = prev[x], (prev[x - ch] if x >= ch else 0)
                pa, pb, pc = abs(b_ - c_), abs(a_ - c_), abs(a_ + b_ - 2 * c_)
                line[x] = (line[x] + (a_ if pa <= pb and pa <= pc else b_ if pb <= pc else c_)) & 255
        px[y * stride:(y + 1) * stride] = line
        prev = line
    if ct == 6:
        return w, h, px
    out = bytearray(w * h * 4)
    for k in range(w * h):
        if ct == 2:
            out[k * 4:k * 4 + 3] = px[k * 3:k * 3 + 3]; out[k * 4 + 3] = 255
        elif ct == 0:
            out[k * 4] = out[k * 4 + 1] = out[k * 4 + 2] = px[k]; out[k * 4 + 3] = 255
        elif ct == 4:
            out[k * 4] = out[k * 4 + 1] = out[k * 4 + 2] = px[k * 2]; out[k * 4 + 3] = px[k * 2 + 1]
        else:
            j = px[k]
            out[k * 4:k * 4 + 3] = pal[j * 3:j * 3 + 3]; out[k * 4 + 3] = trns[j] if trns and j < len(trns) else 255
    return w, h, out


def png_encode(w, h, rgba):
    raw = b''.join(b'\x00' + bytes(rgba[y * w * 4:(y + 1) * w * 4]) for y in range(h))
    chunk = lambda t, d: struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 6, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(raw, 9)) + chunk(b'IEND', b''))


def split_objects(w, h, px):
    """Cut-out like the page does (PNG alpha, or the border colour flood-filled from the edges), then one
    entry per separate object: big pieces are objects; small pieces join the nearest object or are dropped.
    Returns cropped RGBA PNGs (alpha = that object only), in reading order."""
    n = w * h
    if any(px[k * 4 + 3] < 250 for k in range(n)):
        fg = bytearray(1 if px[k * 4 + 3] > 128 else 0 for k in range(n))
    else:
        border = [k for k in range(w)] + [(h - 1) * w + k for k in range(w)] + [k * w for k in range(h)] + [k * w + w - 1 for k in range(h)]
        med = [sorted(px[k * 4 + c] for k in border)[len(border) // 2] for c in range(3)]
        bgl = bytearray(1 if (px[k * 4] - med[0]) ** 2 + (px[k * 4 + 1] - med[1]) ** 2 + (px[k * 4 + 2] - med[2]) ** 2 < 1600 else 0 for k in range(n))
        fg = bytearray(b'\x01') * n
        st = [k for k in border if bgl[k]]
        for k in st:
            fg[k] = 0
        while st:
            k = st.pop()
            x = k % w
            for q in (k - 1 if x > 0 else -1, k + 1 if x < w - 1 else -1, k - w, k + w):
                if 0 <= q < n and bgl[q] and fg[q]:
                    fg[q] = 0
                    st.append(q)
    lab, comps = [-1] * n, []
    for k0 in range(n):
        if not fg[k0] or lab[k0] >= 0:
            continue
        cid, st, area, x0, y0, x1, y1 = len(comps), [k0], 0, w, h, -1, -1
        lab[k0] = cid
        while st:
            k = st.pop()
            x, y = k % w, k // w
            area += 1
            x0, x1, y0, y1 = min(x0, x), max(x1, x), min(y0, y), max(y1, y)
            for q in (k - 1 if x > 0 else -1, k + 1 if x < w - 1 else -1, k - w, k + w):
                if 0 <= q < n and fg[q] and lab[q] < 0:
                    lab[q] = cid
                    st.append(q)
        comps.append([area, x0, y0, x1, y1])
    if not comps:
        return []
    big = max(c[0] for c in comps)
    objs = [[i] for i, c in enumerate(comps) if c[0] >= big * 0.08]
    gap = lambda a, b: max(0, max(a[1], b[1]) - min(a[3], b[3]), max(a[2], b[2]) - min(a[4], b[4]))
    for i, c in enumerate(comps):
        if c[0] >= big * 0.08 or c[0] < big * 0.003:
            continue
        d, o = min((gap(c, comps[o[0]]), o) for o in objs)
        if d <= 0.04 * max(w, h):
            o.append(i)
    boxes = []
    for o in objs:
        bx = [min(comps[i][1] for i in o), min(comps[i][2] for i in o), max(comps[i][3] for i in o), max(comps[i][4] for i in o)]
        boxes.append((bx, set(o)))
    # reading order: rows by centre height, then left to right
    mh = sorted(b[3] - b[1] for b, _ in boxes)[len(boxes) // 2]
    boxes.sort(key=lambda t: (t[0][1] + t[0][3]) / 2)
    rows, ordered = [], []
    for t in boxes:
        cy = (t[0][1] + t[0][3]) / 2
        if rows and cy - rows[-1][0] < mh * 0.5:
            rows[-1][1].append(t)
        else:
            rows.append([cy, [t]])
    for _, r in rows:
        ordered += sorted(r, key=lambda t: t[0][0])
    pngs = []
    for (x0, y0, x1, y1), ids in ordered:
        m = round(0.06 * max(x1 - x0, y1 - y0)) + 4
        x0, y0, x1, y1 = max(0, x0 - m), max(0, y0 - m), min(w - 1, x1 + m), min(h - 1, y1 + m)
        cw, ch = x1 - x0 + 1, y1 - y0 + 1
        crop = bytearray(cw * ch * 4)
        for y in range(ch):
            for x in range(cw):
                k, j = (y + y0) * w + x + x0, (y * cw + x) * 4
                crop[j:j + 3] = px[k * 4:k * 4 + 3]
                crop[j + 3] = 255 if lab[k] in ids else 0
        pngs.append(png_encode(cw, ch, crop))
    return pngs


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    flags = {a for a in sys.argv[1:] if a.startswith('--')}
    if not args or flags & {'-h', '--help'}:
        print(__doc__)
        sys.exit(0 if args or flags else 1)
    src = pathlib.Path(args[0]).expanduser()
    out = pathlib.Path(args[1]).expanduser() if len(args) > 1 else src.with_suffix('.html')
    style = 'pile' if '--pile' in flags else 'fluffy'
    decoded = load_rgba(src)
    pieces = split_objects(*decoded) if decoded else []
    if not decoded:
        print('（這台機器讀不了這種圖片，沒法拆分多個物體：整張圖生成一個頁面。裝 Pillow 後可以拆分）', file=sys.stderr)
    if len(pieces) > 1:   # several objects: one page each, name-1.html, name-2.html, ...
        pages = [(f'{out.stem}-{k}', out.with_name(f'{out.stem}-{k}.html'), 'image/png', png) for k, png in enumerate(pieces, 1)]
    else:
        pages = [(src.stem, out, mimetypes.guess_type(src.name)[0] or 'image/jpeg', src.read_bytes())]
    for title, path, mime, raw in pages:
        page = (TEMPLATE.replace('__TITLE__', html.escape(title)).replace('__STYLE__', style)
                .replace('__IMG__', f'data:{mime};base64,{base64.b64encode(raw).decode("ascii")}'))
        path.write_text(page, encoding='utf-8')
        print(path)


if __name__ == '__main__':
    main()
