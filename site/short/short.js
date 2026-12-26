/* IndiaLithoSoil v0.2 — Deterministic 40s 9:16 vertical Short renderer */
(function () {
  "use strict";

  const TOTAL_S = 40.0;
  let GRID = null, SOI = null, TR = null, DISTS = null, LAYERS = {};

  function b64ToU8(b64) {
    const bin = atob(b64);
    const out = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
    return out;
  }
  function hexRgb(h) {
    h = h.replace("#", "");
    return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)];
  }
  function ramp(t, stops) {
    const x = Math.max(0, Math.min(1, t));
    for (let i = 0; i < stops.length - 1; i++) {
      const a = stops[i], b = stops[i + 1];
      if (x >= a[0] && x <= b[0]) {
        const u = (x - a[0]) / Math.max(b[0] - a[0], 1e-6);
        return [
          Math.round(a[1][0] + (b[1][0] - a[1][0]) * u),
          Math.round(a[1][1] + (b[1][1] - a[1][1]) * u),
          Math.round(a[1][2] + (b[1][2] - a[1][2]) * u),
        ];
      }
    }
    return stops[stops.length - 1][1];
  }

  function drawIndiaMap(layerName) {
    const canvas = document.getElementById("mapCanvas");
    const ctx = canvas.getContext("2d");
    const { rows, cols, lon_min, lon_max, lat_min, lat_max, legends, scales } = GRID;
    const W = canvas.width, H = canvas.height;
    const off = document.createElement("canvas");
    off.width = cols; off.height = rows;
    const octx = off.getContext("2d");
    const img = octx.createImageData(cols, rows);
    const data = img.data;
    const valid = LAYERS.valid;
    const pal = {};
    if (layerName === "sgfu") {
      for (const [k, v] of Object.entries(legends.sgfu.colors)) pal[+k] = hexRgb(v);
    }
    const graceStops = [[0, [158, 28, 32]], [0.38, [224, 128, 72]], [0.55, [232, 228, 214]], [0.78, [72, 148, 160]], [1, [24, 72, 118]]];
    for (let i = 0; i < rows * cols; i++) {
      const p = i * 4;
      if (!valid[i]) { data[p] = 239; data[p + 1] = 234; data[p + 2] = 224; data[p + 3] = 255; continue; }
      let rgb;
      if (layerName === "sgfu") {
        rgb = pal[LAYERS.sgfu[i]] || [205, 198, 184];
      } else {
        const q = LAYERS.grace[i];
        const sc = scales.grace;
        const val = q === 0 ? 0 : q / sc[0] + sc[1];
        rgb = ramp((val - (-25)) / 40, graceStops);
      }
      data[p] = rgb[0]; data[p + 1] = rgb[1]; data[p + 2] = rgb[2]; data[p + 3] = 255;
    }
    octx.putImageData(img, 0, 0);
    ctx.fillStyle = "#efeae0"; ctx.fillRect(0, 0, W, H);
    const sx = (lo) => ((lo - lon_min) / (lon_max - lon_min)) * W;
    const sy = (la) => ((lat_max - la) / (lat_max - lat_min)) * H;
    ctx.save(); ctx.beginPath();
    for (const ring of SOI.outer_rings) {
      ring.forEach((pt, i) => (i === 0 ? ctx.moveTo(sx(pt[0]), sy(pt[1])) : ctx.lineTo(sx(pt[0]), sy(pt[1]))));
      ctx.closePath();
    }
    ctx.clip("evenodd");
    ctx.imageSmoothingEnabled = false;
    ctx.drawImage(off, 0, 0, W, H);
    ctx.restore();
    ctx.strokeStyle = "rgba(28,27,24,0.32)"; ctx.lineWidth = 1.0; ctx.beginPath();
    for (const st of SOI.states || []) for (const ring of st.rings || []) ring.forEach((pt, i) => (i === 0 ? ctx.moveTo(sx(pt[0]), sy(pt[1])) : ctx.lineTo(sx(pt[0]), sy(pt[1]))));
    ctx.stroke();
    ctx.strokeStyle = "rgba(28,27,24,0.85)"; ctx.lineWidth = 2.2; ctx.beginPath();
    for (const ring of SOI.outer_rings) ring.forEach((pt, i) => (i === 0 ? ctx.moveTo(sx(pt[0]), sy(pt[1])) : ctx.lineTo(sx(pt[0]), sy(pt[1]))));
    ctx.stroke();
  }

  function renderGhatsSvg(p) {
    const wg = TR.transects.find((t) => t.id === "western_ghats_catena");
    const pts = wg.points;
    const k = Math.max(2, Math.round(pts.length * (0.15 + 0.85 * Math.min(1, p * 1.4))));
    const sub = pts.slice(0, k);
    const W = 900, H = 900, pL = 70, pR = 70;
    const maxD = wg.total_km, maxE = 1600;
    const sx = (d) => pL + (d / maxD) * (W - pL - pR);
    const syE = (e) => 430 - (e / maxE) * 300;
    const syPh = (v) => 820 - ((v - 4.8) / 3.4) * 280;
    const ePath = sub.map((pt, i) => `${i === 0 ? "M" : "L"}${sx(pt.dist_km).toFixed(1)},${syE(pt.elev_m || 0).toFixed(1)}`).join(" ");
    const aPath = ePath + ` L${sx(sub[sub.length - 1].dist_km).toFixed(1)},430 L${sx(sub[0].dist_km).toFixed(1)},430 Z`;
    const phPath = sub.filter((x) => x.ph != null).map((pt, i) => `${i === 0 ? "M" : "L"}${sx(pt.dist_km).toFixed(1)},${syPh(pt.ph).toFixed(1)}`).join(" ");
    return `<svg viewBox="0 0 ${W} ${H}" width="920" height="920">
      <text x="${pL}" y="70" font-size="30" font-weight="800" fill="#1c1b18">Ratnagiri &rarr; Mahabaleshwar &rarr; Solapur</text>
      <text x="${pL}" y="110" font-size="24" fill="#5d594f">Elevation (m) over Deccan Basalt</text>
      <path d="${aPath}" fill="rgba(61,60,71,0.22)" />
      <path d="${ePath}" fill="none" stroke="#3d3c47" stroke-width="6" />
      <rect x="${pL}" y="446" width="${W - pL - pR}" height="24" rx="6" fill="#3e4251" />
      <text x="${W / 2}" y="465" text-anchor="middle" font-size="18" font-weight="700" fill="#fff">SAME BEDROCK: DECCAN BASALT</text>
      <text x="${pL}" y="535" font-size="28" font-weight="800" fill="#a83c2a">Soil pH flips from 5.8 (Laterite) &rarr; 7.4 (Black Clay)</text>
      <path d="${phPath}" fill="none" stroke="#a83c2a" stroke-width="7" />
      <line x1="${pL}" y1="${syPh(7.0)}" x2="${W - pR}" y2="${syPh(7.0)}" stroke="#999" stroke-dasharray="10 8" stroke-width="2" />
      <text x="${W - pR}" y="${syPh(7.0) - 10}" text-anchor="end" font-size="20" fill="#666">Neutral pH 7.0</text>
      <text x="${pL}" y="860" font-size="24" font-weight="700" fill="#a83c2a">Windward &gt;3,000 mm rain</text>
      <text x="${W - pR}" y="860" font-size="24" font-weight="700" text-anchor="end" fill="#3d3c47">Rain shadow &lt;800 mm</text>
    </svg>`;
  }

  function renderTwoClaysSvg(p) {
    const W = 900, H = 900, pL = 95, pB = 95, pT = 70, pR = 40;
    const rows = DISTS.districts.filter((d) => d.clay_0_5 != null && d.cec_per_clay != null);
    const sx = (c) => pL + ((c - 5) / 55) * (W - pL - pR);
    const sy = (a) => H - pB - ((a - 15) / 95) * (H - pT - pB);
    const nShow = Math.max(10, Math.round(rows.length * Math.min(1, p * 1.6)));
    const dots = rows.slice(0, nShow).map((d) => {
      const col = GRID.legends.clay_min.colors[d.clay_min_code] || "#888";
      return `<circle cx="${sx(Math.max(5, Math.min(60, d.clay_0_5))).toFixed(1)}" cy="${sy(Math.max(15, Math.min(110, d.cec_per_clay))).toFixed(1)}" r="8" fill="${col}" fill-opacity="0.82" stroke="#fff" stroke-width="1.2" />`;
    }).join("");
    return `<svg viewBox="0 0 ${W} ${H}" width="920" height="920">
      <rect x="${sx(32)}" y="${pT}" width="${W - pR - sx(32)}" height="${sy(68) - pT}" fill="rgba(58,56,66,0.09)" />
      <rect x="${sx(20)}" y="${sy(58)}" width="${sx(55) - sx(20)}" height="${H - pB - sy(58)}" fill="rgba(180,76,51,0.09)" />
      <line x1="${pL}" y1="${sy(68)}" x2="${W - pR}" y2="${sy(68)}" stroke="#999" stroke-dasharray="10 8" stroke-width="2" />
      <line x1="${sx(32)}" y1="${pT}" x2="${sx(32)}" y2="${H - pB}" stroke="#999" stroke-dasharray="10 8" stroke-width="2" />
      ${dots}
      <text x="${W - pR - 12}" y="${pT + 42}" text-anchor="end" font-size="28" font-weight="800" fill="#3a3842">2:1 Smectite (Black Cotton)</text>
      <text x="${pL + 16}" y="${H - pB - 20}" font-size="28" font-weight="800" fill="#b44c33">1:1 Kaolinite (Laterite / NE)</text>
      <text x="${(pL + W - pR) / 2}" y="${H - 28}" text-anchor="middle" font-size="26" font-weight="700" fill="#1c1b18">Topsoil Clay % (SoilGrids v2.0)</text>
      <text x="32" y="${(pT + H - pB) / 2}" text-anchor="middle" font-size="26" font-weight="700" transform="rotate(-90 32 ${(pT + H - pB) / 2})" fill="#1c1b18">SOC-Corrected CEC / Clay</text>
    </svg>`;
  }

  window.renderAt = function (t) {
    const prog = Math.max(0, Math.min(1, t / TOTAL_S));
    document.getElementById("prog").style.width = `${(prog * 100).toFixed(2)}%`;
    const mapC = document.getElementById("mapCanvas");
    const svgO = document.getElementById("svgOverlay");
    const leg = document.getElementById("legBar");

    if (t < 10) {
      document.getElementById("kicker").textContent = "MINERAL ATLAS · INDIA";
      document.getElementById("title").textContent = "Textbook maps show 4 soils.";
      document.getElementById("sub").textContent = "Bedrock × monsoon rain actually build 18 Soil–Geology Functional Units.";
      document.getElementById("chapChip").textContent = "1 / 4";
      mapC.style.display = "block"; svgO.style.display = "none"; leg.style.display = "flex";
      drawIndiaMap("sgfu");
      leg.innerHTML = `<span style="color:#a83c2a">Laterite</span><span style="color:#3d3c47">Deccan Vertisols</span><span style="color:#7a945b">CG Purana</span><span style="color:#558a6d">Brahmaputra Acid</span>`;
    } else if (t < 20) {
      document.getElementById("kicker").textContent = "WESTERN GHATS CATENA";
      document.getElementById("title").textContent = "Same basalt. Opposite soil.";
      document.getElementById("sub").textContent = "50 km across the Sahyadri crest flips acidic laterite into alkaline black clay.";
      document.getElementById("chapChip").textContent = "2 / 4";
      mapC.style.display = "none"; svgO.style.display = "flex"; leg.style.display = "none";
      svgO.innerHTML = renderGhatsSvg((t - 10) / 10);
    } else if (t < 30) {
      document.getElementById("kicker").textContent = "THE TWO CLAYS OF INDIA";
      document.getElementById("title").textContent = "40% clay means two opposites.";
      document.getElementById("sub").textContent = "SOC-corrected CEC/clay separates swelling 2:1 smectite from leaching 1:1 kaolinite.";
      document.getElementById("chapChip").textContent = "3 / 4";
      mapC.style.display = "none"; svgO.style.display = "flex"; leg.style.display = "none";
      svgO.innerHTML = renderTwoClaysSvg((t - 20) / 10);
    } else {
      document.getElementById("kicker").textContent = "GRACE-FO SATELLITE GRAVITY";
      document.getElementById("title").textContent = "Deep alluvium hides fast loss.";
      document.getElementById("sub").textContent = "20-year GRACE/GRACE-FO TWS trend pinpoints NW India groundwater depletion.";
      document.getElementById("chapChip").textContent = "4 / 4";
      mapC.style.display = "block"; svgO.style.display = "none"; leg.style.display = "flex";
      drawIndiaMap("grace");
      leg.innerHTML = `<span style="color:#9e1c20">−25 mm/yr (Depleting)</span><span>0 mm/yr</span><span style="color:#184876">+15 mm/yr (Rising)</span>`;
    }
  };

  Promise.all([
    fetch("../data/grid_8km.json").then((r) => r.json()),
    fetch("../data/india_soi_boundary.json").then((r) => r.json()),
    fetch("../data/transects_lithosoil.json").then((r) => r.json()),
    fetch("../data/districts_641.json").then((r) => r.json()),
  ]).then(([g, s, tr, d]) => {
    GRID = g; SOI = s; TR = tr; DISTS = d;
    LAYERS.valid = b64ToU8(g.layers.valid);
    LAYERS.sgfu = b64ToU8(g.layers.sgfu);
    LAYERS.grace = g.layers.grace ? b64ToU8(g.layers.grace) : new Uint8Array(g.rows * g.cols);
    window.renderAt(0);
    window.ready = true;
  }).catch((e) => {
    window.failed = String(e);
    console.error(e);
  });
})();
