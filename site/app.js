/* IndiaLithoSoil — Main Observatory Controller (Canvas Map, Crosswalks, Registry) */
(function () {
  "use strict";

  const STATE = {
    grid: null,
    soi: null,
    sgfu: null,
    basins: null,
    districts: null,
    validation: null,
    registry: null,
    transects: null,
    sentinel: null,
    layers: {},
    activeLayer: "sgfu",
    pinnedRC: null,
    highlightSgfu: 0,
    cwMode: "districts",
    regTier: "all",
  };

  const SPOTLIGHTS = {
    ghats: {
      layer: "ph",
      lat: 17.65,
      lon: 73.75,
      text: "Western Ghats Catena: Identical Deccan basalt flips from acidic Konkan laterites (pH ~5.3 under >2,500 mm rain) to alkaline swelling black clays (pH ~7.8) just 50 km east in the rain shadow.",
    },
    twoclays: {
      layer: "clay_min",
      lat: 18.80,
      lon: 76.50,
      text: "The Two Clays: Dark Deccan 2:1 smectite holds water tightly and cracks deeply when dry. Rust-red 1:1 kaolinite + Fe/Al oxide clays in the Ghats, Bastar, and Northeast drain fast and fix phosphorus despite high clay %.",
    },
    northeast: {
      layer: "sgfu",
      lat: 25.55,
      lon: 92.40,
      text: "Northeast Triple-Province: Acidic Brahmaputra foreland alluvium (young Entisols, unlike western IGP) collides with the uplifted Peninsular Meghalaya shield/karst and steep Tertiary Indo-Burman flysch hills.",
    },
    quad: {
      layer: "lith",
      lat: 20.10,
      lon: 80.10,
      text: "Vidarbha–CG–TS–AP Quadruple Junction: Deccan basalt (W. Vidarbha), NW–SE Gondwana coal-sandstone rifts, Precambrian granite-gneiss cratons (Bastar/Dharwar), and flat Purana limestone-shale basins (Chhattisgarh Rice Bowl) meet in one belt.",
    },
  };

  function b64ToU8(b64) {
    const bin = atob(b64);
    const out = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
    return out;
  }

  function hexToRgb(hex) {
    const h = hex.replace("#", "");
    return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)];
  }

  function rampColor(t, stops) {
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

  const RAMPS = {
    clay_pct: { min: 8, max: 58, unit: "%", stops: [[0, [235, 224, 195]], [0.4, [196, 146, 86]], [0.75, [132, 74, 58]], [1, [54, 48, 66]]] },
    ph: { min: 4.6, max: 8.6, unit: "pH", stops: [[0, [173, 52, 40]], [0.35, [227, 152, 86]], [0.55, [218, 214, 165]], [0.8, [88, 134, 142]], [1, [46, 77, 118]]] },
    pawc: { min: 60, max: 240, unit: "mm/m", stops: [[0, [214, 179, 133]], [0.45, [169, 191, 138]], [0.75, [76, 142, 133]], [1, [30, 82, 102]]] },
    soc: { min: 3, max: 45, unit: "g/kg", stops: [[0, [236, 227, 200]], [0.35, [178, 156, 108]], [0.65, [92, 128, 86]], [1, [31, 68, 48]]] },
    bdt_m: { min: 0, max: 120, unit: "m", stops: [[0, [219, 204, 178]], [0.35, [168, 134, 98]], [0.7, [104, 78, 66]], [1, [48, 38, 46]]] },
    grace: { min: -40, max: 20, unit: "mm/yr", stops: [[0, [148, 28, 32]], [0.45, [224, 128, 72]], [0.67, [234, 230, 216]], [0.85, [76, 148, 160]], [1, [24, 72, 118]]] },
  };

  function decodeCont(name, idx) {
    const q = STATE.layers[name][idx];
    if (q === 0) return null;
    const sc = STATE.grid.scales[name];
    return q / sc[0] + sc[1];
  }

  function renderMap() {
    const canvas = document.getElementById("indiaCanvas");
    const ctx = canvas.getContext("2d");
    const { rows, cols, lon_min, lon_max, lat_min, lat_max, legends } = STATE.grid;
    const W = canvas.width, H = canvas.height;
    const off = document.createElement("canvas");
    off.width = cols;
    off.height = rows;
    const octx = off.getContext("2d");
    const img = octx.createImageData(cols, rows);
    const data = img.data;
    const valid = STATE.layers.valid;
    const sgfuArr = STATE.layers.sgfu;
    const layer = STATE.activeLayer;
    const isCat = ["sgfu", "lith", "clay_min", "aquifer"].includes(layer);
    const pal = isCat ? {} : null;
    if (isCat) {
      for (const [k, v] of Object.entries(legends[layer].colors)) pal[+k] = hexToRgb(v);
    }

    for (let i = 0; i < rows * cols; i++) {
      const p = i * 4;
      if (!valid[i]) {
        data[p] = 239; data[p + 1] = 234; data[p + 2] = 224; data[p + 3] = 255;
        continue;
      }
      let rgb;
      if (isCat) {
        const code = STATE.layers[layer][i];
        rgb = pal[code] || [205, 198, 184];
      } else {
        const val = decodeCont(layer, i);
        const rmp = RAMPS[layer];
        if (val === null) rgb = [215, 210, 198];
        else rgb = rampColor((val - rmp.min) / (rmp.max - rmp.min), rmp.stops);
      }
      if (STATE.highlightSgfu && sgfuArr[i] !== STATE.highlightSgfu) {
        rgb = [Math.round(rgb[0] * 0.3 + 170), Math.round(rgb[1] * 0.3 + 167), Math.round(rgb[2] * 0.3 + 160)];
      }
      data[p] = rgb[0]; data[p + 1] = rgb[1]; data[p + 2] = rgb[2]; data[p + 3] = 255;
    }
    octx.putImageData(img, 0, 0);
    // Clear background then clip raster cleanly to Survey of India outer boundary
    ctx.fillStyle = "#efeae0";
    ctx.fillRect(0, 0, W, H);
    const sx = (lon) => ((lon - lon_min) / (lon_max - lon_min)) * W;
    const sy = (lat) => ((lat_max - lat) / (lat_max - lat_min)) * H;

    if (STATE.soi && STATE.soi.outer_rings) {
      ctx.save();
      ctx.beginPath();
      for (const ring of STATE.soi.outer_rings) {
        ring.forEach((pt, idx) => {
          if (idx === 0) ctx.moveTo(sx(pt[0]), sy(pt[1]));
          else ctx.lineTo(sx(pt[0]), sy(pt[1]));
        });
        ctx.closePath();
      }
      ctx.clip("evenodd");
      ctx.imageSmoothingEnabled = false;
      ctx.drawImage(off, 0, 0, W, H);
      ctx.restore();
    } else {
      ctx.imageSmoothingEnabled = false;
      ctx.drawImage(off, 0, 0, W, H);
    }

    // Draw Survey of India state & outer boundaries
    if (STATE.soi) {
      ctx.strokeStyle = "rgba(28, 27, 24, 0.28)";
      ctx.lineWidth = 0.8;
      if (STATE.soi.states) {
        ctx.beginPath();
        for (const st of STATE.soi.states) {
          const rings = st.rings || [];
          for (const ring of rings) {
            ring.forEach((pt, idx) => {
              if (idx === 0) ctx.moveTo(sx(pt[0]), sy(pt[1]));
              else ctx.lineTo(sx(pt[0]), sy(pt[1]));
            });
          }
        }
        ctx.stroke();
      }
      ctx.strokeStyle = "rgba(28, 27, 24, 0.82)";
      ctx.lineWidth = 1.6;
      if (STATE.soi.outer_rings) {
        ctx.beginPath();
        for (const ring of STATE.soi.outer_rings) {
          ring.forEach((pt, idx) => {
            if (idx === 0) ctx.moveTo(sx(pt[0]), sy(pt[1]));
            else ctx.lineTo(sx(pt[0]), sy(pt[1]));
          });
        }
        ctx.stroke();
      }
    }

    // Draw pinned marker
    if (STATE.pinnedRC) {
      const [r, c] = STATE.pinnedRC;
      const x = ((c + 0.5) / cols) * W;
      const y = ((r + 0.5) / rows) * H;
      ctx.beginPath();
      ctx.arc(x, y, 7, 0, Math.PI * 2);
      ctx.fillStyle = "rgba(255,255,255,0.9)";
      ctx.fill();
      ctx.lineWidth = 2.4;
      ctx.strokeStyle = "#a83c2a";
      ctx.stroke();
      ctx.beginPath();
      ctx.arc(x, y, 2.5, 0, Math.PI * 2);
      ctx.fillStyle = "#1c1b18";
      ctx.fill();
    }

    renderLegend();
  }

  function renderLegend() {
    const el = document.getElementById("mapLegend");
    const layer = STATE.activeLayer;
    if (["sgfu", "lith", "clay_min", "aquifer"].includes(layer)) {
      const lg = STATE.grid.legends[layer];
      const items = Object.entries(lg.names).filter(([k]) => +k > 0);
      el.innerHTML = items.map(([k, name]) =>
        `<span class="leg-item"><span class="leg-swatch" style="background:${lg.colors[k] || "#ccc"}"></span>${name}</span>`
      ).join("");
    } else {
      const rmp = RAMPS[layer];
      const stopsCss = rmp.stops.map(([t, [r, g, b]]) => `rgb(${r},${g},${b}) ${Math.round(t * 100)}%`).join(", ");
      el.innerHTML = `<span>${rmp.min} ${rmp.unit}</span><span class="grad-bar" style="background:linear-gradient(90deg, ${stopsCss})"></span><span>${rmp.max} ${rmp.unit}</span>`;
    }
  }

  function inspectCell(r, c) {
    const { rows, cols, lat_max, lon_min, step_deg, legends } = STATE.grid;
    if (r < 0 || r >= rows || c < 0 || c >= cols) return;
    const idx = r * cols + c;
    if (!STATE.layers.valid[idx]) return;
    const lat = lat_max - (r + 0.5) * step_deg;
    const lon = lon_min + (c + 0.5) * step_deg;
    const sgId = STATE.layers.sgfu[idx];
    const sgInfo = STATE.sgfu.provinces.find((p) => p.id === sgId) || {};
    const lithCode = STATE.layers.lith[idx];
    const cmCode = STATE.layers.clay_min[idx];
    const aqCode = STATE.layers.aquifer[idx];
    const clay = decodeCont("clay_pct", idx);
    const sand = decodeCont("sand_pct", idx);
    const ph = decodeCont("ph", idx);
    const soc = decodeCont("soc", idx);
    const cecC = decodeCont("cec_clay", idx);
    const pawc = decodeCont("pawc", idx);
    const rain = decodeCont("rain", idx);
    const elev = decodeCont("elev", idx);
    const bdt = STATE.layers.bdt_m ? decodeCont("bdt_m", idx) : null;
    const grace = STATE.layers.grace ? decodeCont("grace", idx) : null;

    document.getElementById("inspTitle").textContent = sgInfo.name || "Unknown Province";
    document.getElementById("inspCoords").textContent = `${lat.toFixed(2)}° N, ${lon.toFixed(2)}° E · Elev ${elev !== null ? Math.round(elev) : "—"} m`;
    document.getElementById("inspBody").innerHTML = `
      <div class="stack-row rock"><span class="stack-lbl">Bedrock (GLiM)</span><span class="stack-val">${legends.lith.names[lithCode] || "—"}</span></div>
      <div class="stack-row rain"><span class="stack-lbl">Monsoon / Annual Rain</span><span class="stack-val">${rain !== null ? Math.round(rain) + " mm/yr" : "—"}</span></div>
      <div class="stack-row soil"><span class="stack-lbl">Clay / Sand</span><span class="stack-val">${clay !== null ? clay.toFixed(1) : "—"}% / ${sand !== null ? sand.toFixed(1) : "—"}%</span></div>
      <div class="stack-row soil"><span class="stack-lbl">Clay Mineralogy Proxy</span><span class="stack-val">${(legends.clay_min.names[cmCode] || "—").split(" (")[0]}</span></div>
      <div class="stack-row soil"><span class="stack-lbl">pH · SOC · CEC/Clay</span><span class="stack-val">${ph !== null ? ph.toFixed(2) : "—"} · ${soc !== null ? soc.toFixed(1) : "—"} g/kg · ${cecC !== null ? Math.round(cecC) : "—"}</span></div>
      <div class="stack-row soil"><span class="stack-lbl">PAWC · Regolith Depth</span><span class="stack-val">${pawc !== null ? Math.round(pawc) + " mm/m" : "—"} · ${bdt !== null ? bdt.toFixed(1) + " m" : "—"}</span></div>
      <div class="stack-row rain"><span class="stack-lbl">GRACE-FO TWS (2002–21)</span><span class="stack-val">${grace !== null ? (grace > 0 ? "+" : "") + grace.toFixed(1) + " mm/yr" : "—"}</span></div>
      <div class="stack-row aq"><span class="stack-lbl">Aquifer Archetype</span><span class="stack-val">${(legends.aquifer.names[aqCode] || "—").split(" (")[0]}</span></div>
      <p class="insp-summary">${sgInfo.summary || ""}</p>
    `;
  }

  function renderSgfuList() {
    const el = document.getElementById("sgfuList");
    el.innerHTML = STATE.sgfu.provinces.map((p) =>
      `<button class="sgfu-chip" data-sgfu="${p.id}" title="${p.name}">
        <span class="dot" style="background:${p.color}"></span>
        <span>${p.short}</span>
        <span class="pct">${p.area_pct}%</span>
      </button>`
    ).join("");
    el.querySelectorAll(".sgfu-chip").forEach((btn) => {
      btn.addEventListener("click", () => {
        const id = +btn.dataset.sgfu;
        STATE.highlightSgfu = STATE.highlightSgfu === id ? 0 : id;
        STATE.activeLayer = "sgfu";
        document.querySelectorAll("#layerBar .layer-btn").forEach((b) => b.classList.toggle("active", b.dataset.layer === "sgfu"));
        renderMap();
        const info = STATE.sgfu.provinces.find((p) => p.id === id);
        if (info && info.stats) {
          document.getElementById("spotNote").classList.remove("hidden");
          document.getElementById("spotNote").innerHTML = `<strong>${info.name}</strong> (${info.area_pct}% of India, median clay ${info.stats.clay_pct}%, pH ${info.stats.ph}, rain ${Math.round(info.stats.rain_mm || 0)} mm/yr): ${info.summary}`;
        }
      });
    });
  }

  function bindAtlasEvents() {
    document.querySelectorAll("#layerBar .layer-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        STATE.activeLayer = btn.dataset.layer;
        document.querySelectorAll("#layerBar .layer-btn").forEach((b) => b.classList.toggle("active", b === btn));
        renderMap();
      });
    });

    document.querySelectorAll(".spot-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const key = btn.dataset.spot;
        const note = document.getElementById("spotNote");
        document.querySelectorAll(".spot-btn").forEach((b) => b.classList.remove("active"));
        STATE.highlightSgfu = 0;
        if (key === "reset") {
          note.classList.add("hidden");
          STATE.activeLayer = "sgfu";
          document.querySelectorAll("#layerBar .layer-btn").forEach((b) => b.classList.toggle("active", b.dataset.layer === "sgfu"));
          renderMap();
          return;
        }
        btn.classList.add("active");
        const sp = SPOTLIGHTS[key];
        STATE.activeLayer = sp.layer;
        document.querySelectorAll("#layerBar .layer-btn").forEach((b) => b.classList.toggle("active", b.dataset.layer === sp.layer));
        const r = Math.floor((STATE.grid.lat_max - sp.lat) / STATE.grid.step_deg);
        const c = Math.floor((sp.lon - STATE.grid.lon_min) / STATE.grid.step_deg);
        STATE.pinnedRC = [r, c];
        note.textContent = sp.text;
        note.classList.remove("hidden");
        renderMap();
        inspectCell(r, c);
      });
    });

    const canvas = document.getElementById("indiaCanvas");
    const rcFromEvt = (evt) => {
      const rect = canvas.getBoundingClientRect();
      const x = (evt.clientX - rect.left) / rect.width;
      const y = (evt.clientY - rect.top) / rect.height;
      return [Math.floor(y * STATE.grid.rows), Math.floor(x * STATE.grid.cols)];
    };
    canvas.addEventListener("mousemove", (evt) => {
      const [r, c] = rcFromEvt(evt);
      inspectCell(r, c);
    });
    canvas.addEventListener("click", (evt) => {
      const [r, c] = rcFromEvt(evt);
      if (r >= 0 && r < STATE.grid.rows && c >= 0 && c < STATE.grid.cols && STATE.layers.valid[r * STATE.grid.cols + c]) {
        STATE.pinnedRC = [r, c];
        renderMap();
        inspectCell(r, c);
      }
    });
  }

  /* ---- VIEW 3: VALIDATION + CROSSWALKS ---- */
  function drawMiniScatter(pairs, title, unit) {
    const W = 280, H = 200, pad = 28;
    const vals = pairs.flat();
    const mn = Math.min(...vals), mx = Math.max(...vals);
    const sx = (v) => pad + ((v - mn) / Math.max(mx - mn, 1)) * (W - pad - 12);
    const sy = (v) => H - pad - ((v - mn) / Math.max(mx - mn, 1)) * (H - pad - 22);
    const dots = pairs.map(([x, y]) => `<circle cx="${sx(x).toFixed(1)}" cy="${sy(y).toFixed(1)}" r="2.2" fill="#2f7a8b" fill-opacity="0.6" />`).join("");
    return `<svg viewBox="0 0 ${W} ${H}" aria-label="${title}">
      <line x1="${sx(mn)}" y1="${sy(mn)}" x2="${sx(mx)}" y2="${sy(mx)}" stroke="#a83c2a" stroke-dasharray="4 3" stroke-width="1.2"/>
      ${dots}
      <text x="${pad}" y="16" font-size="11" font-weight="700" fill="#1c1b18">${title}</text>
      <text x="${W / 2}" y="${H - 6}" font-size="10" text-anchor="middle" fill="#5d594f">CAMELS-IND (${unit})</text>
      <text x="10" y="${H / 2}" font-size="10" transform="rotate(-90 10 ${H / 2})" text-anchor="middle" fill="#5d594f">LithoSoil</text>
    </svg>`;
  }

  function renderValidation() {
    const v = STATE.validation;
    const clayR = v.continuous.clay_pct ? v.continuous.clay_pct.pearson_r : "—";
    document.getElementById("statCamelsR").textContent = typeof clayR === "number" ? clayR.toFixed(2) : clayR;
    document.getElementById("valBadge").textContent = `${v.n_matched} CAMELS-IND catchments`;
    const mEl = document.getElementById("valMetrics");
    const items = [
      ["Clay %", v.continuous.clay_pct, "%"],
      ["Sand %", v.continuous.sand_pct, "%"],
      ["Silt %", v.continuous.silt_pct, "%"],
      ["SOC (g/kg)", v.continuous.soc_g_kg, "g/kg"],
    ];
    mEl.innerHTML = items.map(([lbl, m]) =>
      m ? `<div class="val-box"><div class="vb-k">${lbl}</div><div class="vb-v">r = ${m.pearson_r.toFixed(3)}</div><div class="vb-s">MAE ${m.mae} &middot; bias ${m.bias > 0 ? "+" : ""}${m.bias}</div></div>` : ""
    ).join("") + `<div class="val-box"><div class="vb-k">Lithology Match</div><div class="vb-v">${v.lithology.top1_agreement_pct}%</div><div class="vb-s">Top-2: ${v.lithology.top2_agreement_pct}% (n=${v.lithology.n})</div></div>`;

    document.getElementById("valScatters").innerHTML = [
      v.scatter.clay_pct && drawMiniScatter(v.scatter.clay_pct, "Clay % (SoilGrids vs CAMELS)", "%"),
      v.scatter.sand_pct && drawMiniScatter(v.scatter.sand_pct, "Sand % (SoilGrids vs CAMELS)", "%"),
      v.scatter.soc_g_kg && drawMiniScatter(v.scatter.soc_g_kg, "SOC (g/kg)", "g/kg"),
    ].filter(Boolean).join("");
  }

  function getFilteredRows() {
    const q = (document.getElementById("cwSearch").value || "").trim().toLowerCase();
    const sg = document.getElementById("cwSgfuFilter").value;
    const cf = document.getElementById("cwConstraintFilter").value;
    const src = STATE.cwMode === "districts" ? STATE.districts.districts : STATE.basins.basins;
    return src.filter((r) => {
      if (sg && String(r.sgfu_id) !== sg) return false;
      if (STATE.cwMode === "districts" && cf && r.primary_constraint !== cf) return false;
      if (q) {
        const hay = `${r.district || r.name || ""} ${r.state || r.river || ""} ${r.macro || ""} ${r.sgfu_short || ""} ${r.lithology || ""} ${r.primary_constraint || ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }

  function renderCrosswalkTable() {
    const rows = getFilteredRows();
    document.getElementById("cwCount").textContent = `Showing ${Math.min(rows.length, 250)} of ${rows.length} matched rows.`;
    const head = document.getElementById("cwHead");
    const body = document.getElementById("cwBody");
    if (STATE.cwMode === "districts") {
      document.getElementById("cwConstraintFilter").style.display = "";
      head.innerHTML = "<tr><th>District</th><th>State</th><th>SGFU</th><th>Bedrock</th><th>Clay %</th><th>CEC/Clay</th><th>pH</th><th>PAWC</th><th>Rain</th><th>Primary Constraint</th><th>Quarries</th></tr>";
      body.innerHTML = rows.slice(0, 250).map((r) =>
        `<tr><td><b>${r.district}</b></td><td>${r.state}</td><td>${r.sgfu_short}</td><td>${(r.lithology || "").split(" (")[0]}</td><td>${r.clay_0_5 ?? "—"}</td><td>${r.cec_per_clay ?? "—"}</td><td>${r.ph_0_5 ?? "—"}</td><td>${r.pawc_mm_m ?? "—"}</td><td>${r.rain_mm ? Math.round(r.rain_mm) : "—"}</td><td>${r.primary_constraint}</td><td>${r.osm_quarries}</td></tr>`
      ).join("");
    } else {
      document.getElementById("cwConstraintFilter").style.display = "none";
      head.innerHTML = "<tr><th>ID</th><th>Basin</th><th>Macro</th><th>Area km²</th><th>SGFU</th><th>Bedrock</th><th>Clay %</th><th>pH</th><th>PAWC</th><th>HBV FC Prior</th><th>Bypass Risk</th></tr>";
      body.innerHTML = rows.slice(0, 250).map((r) =>
        `<tr><td>${r.id}</td><td><b>${r.name}</b></td><td>${r.macro}</td><td>${r.area_km2}</td><td>${r.sgfu_short}</td><td>${(r.lithology || "").split(" (")[0]}</td><td>${r.clay_0_5 ?? "—"}</td><td>${r.ph_0_5 ?? "—"}</td><td>${r.pawc_mm_m ?? "—"}</td><td>${r.hbv_fc_prior_mm} mm</td><td>${r.bypass_cracking_risk}</td></tr>`
      ).join("");
    }
  }

  function exportCsv() {
    const rows = getFilteredRows();
    if (!rows.length) return;
    const cols = Object.keys(rows[0]);
    const esc = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
    const csv = [cols.join(","), ...rows.map((r) => cols.map((c) => esc(r[c])).join(","))].join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `indialithosoil_${STATE.cwMode}.csv`;
    a.click();
    URL.revokeObjectURL(a.href);
  }

  /* ---- VIEW 4: REGISTRY ---- */
  function renderRegistry() {
    const list = STATE.registry.sources.filter((s) => STATE.regTier === "all" || s.tier === STATE.regTier);
    const tierBadge = (s) => {
      if (s.tier === "tier2_geofenced_placeholder") return `<span class="badge warn">Placeholder</span>`;
      if (s.tier === "tier1_open_extensible") return `<span class="badge warn">Extensible</span>`;
      return `<span class="badge ok">${s.tier === "tier0_local" ? "Local" : "Ingested"}</span>`;
    };
    document.getElementById("regGrid").innerHTML = list.map((s) => `
      <article class="reg-card">
        <div class="reg-top"><h3>${s.name}</h3>${tierBadge(s)}</div>
        <p><b>${s.domain}</b> &middot; ${s.provider} &middot; ${s.resolution}</p>
        <p>${s.role}</p>
        ${s.drop_in_schema ? `<div class="reg-schema">Drop-in: ${s.drop_in_schema.file} &mdash; ${s.drop_in_schema.key}</div>` : ""}
      </article>
    `).join("");

    document.getElementById("limitsList").innerHTML = STATE.registry.epistemic_limits.map((l) =>
      `<div class="limit-item"><b>${l.item}</b><span>${l.why_absent} <em>Best open proxy:</em> ${l.best_open_proxy}</span></div>`
    ).join("");
  }

  function bindTabs() {
    document.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const target = btn.dataset.tab;
        document.querySelectorAll(".tab-btn").forEach((b) => {
          b.classList.toggle("active", b === btn);
          b.setAttribute("aria-selected", b === btn ? "true" : "false");
        });
        document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${target}`));
        if (target === "tutorials" && window.LithoTutorials) window.LithoTutorials.onShow();
      });
    });
  }

  async function init() {
    bindTabs();
    const [grid, soi, sgfu, basins, districts, validation, registry, transects, sentinel] = await Promise.all([
      fetch("data/grid_8km.json").then((r) => r.json()),
      fetch("data/india_soi_boundary.json").then((r) => r.json()),
      fetch("data/sgfu_summary.json").then((r) => r.json()),
      fetch("data/basins_511.json").then((r) => r.json()),
      fetch("data/districts_641.json").then((r) => r.json()),
      fetch("data/camels_validation.json").then((r) => r.json()),
      fetch("data/source_registry.json").then((r) => r.json()),
      fetch("data/transects_lithosoil.json").then((r) => r.json()),
      fetch("data/sentinel_chips.json").then((r) => r.json()),
    ]);
    Object.assign(STATE, { grid, soi, sgfu, basins, districts, validation, registry, transects, sentinel });
    for (const [k, v] of Object.entries(grid.layers)) STATE.layers[k] = b64ToU8(v);

    // Default pin: Chandrapur quadruple junction
    const r0 = Math.floor((grid.lat_max - 19.96) / grid.step_deg);
    const c0 = Math.floor((79.30 - grid.lon_min) / grid.step_deg);
    STATE.pinnedRC = [r0, c0];
    renderMap();
    inspectCell(r0, c0);
    renderSgfuList();
    bindAtlasEvents();
    renderValidation();

    // Populate crosswalk filters
    const sgSel = document.getElementById("cwSgfuFilter");
    sgfu.provinces.forEach((p) => {
      const o = document.createElement("option");
      o.value = String(p.id); o.textContent = p.short; sgSel.appendChild(o);
    });
    const cfSel = document.getElementById("cwConstraintFilter");
    [...new Set(districts.districts.map((d) => d.primary_constraint))].sort().forEach((c) => {
      const o = document.createElement("option");
      o.value = c; o.textContent = c; cfSel.appendChild(o);
    });
    document.querySelectorAll("[data-cw]").forEach((btn) => {
      btn.addEventListener("click", () => {
        STATE.cwMode = btn.dataset.cw;
        document.querySelectorAll("[data-cw]").forEach((b) => b.classList.toggle("active", b === btn));
        renderCrosswalkTable();
      });
    });
    document.getElementById("cwSearch").addEventListener("input", renderCrosswalkTable);
    sgSel.addEventListener("change", renderCrosswalkTable);
    cfSel.addEventListener("change", renderCrosswalkTable);
    document.getElementById("cwDownload").addEventListener("click", exportCsv);
    renderCrosswalkTable();

    document.querySelectorAll("#regFilters .layer-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        STATE.regTier = btn.dataset.tier;
        document.querySelectorAll("#regFilters .layer-btn").forEach((b) => b.classList.toggle("active", b === btn));
        renderRegistry();
      });
    });
    renderRegistry();

    if (window.LithoTutorials) window.LithoTutorials.init(STATE);
  }

  init().catch((err) => {
    console.error("IndiaLithoSoil init failed:", err);
    document.getElementById("inspTitle").textContent = "Failed to load data bundle";
    document.getElementById("inspCoords").textContent = String(err);
  });
})();
