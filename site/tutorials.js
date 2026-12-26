/* IndiaLithoSoil — Tutorials: 5 Transects, Two-Clays Scatter, 4 Blind Spots, 12 Sentinel Chips */
(function () {
  "use strict";

  let S = null;
  let activeTransectId = "western_ghats_catena";
  let scatterColor = "clay_min";
  let satMode = "rgb";
  let initialized = false;

  function renderTransectPicker() {
    const el = document.getElementById("transectPicker");
    el.innerHTML = S.transects.transects.map((t) =>
      `<button class="layer-btn ${t.id === activeTransectId ? "active" : ""}" data-tid="${t.id}">${t.title.split(":")[0]}</button>`
    ).join("");
    el.querySelectorAll(".layer-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        activeTransectId = btn.dataset.tid;
        el.querySelectorAll(".layer-btn").forEach((b) => b.classList.toggle("active", b === btn));
        renderTransect();
      });
    });
  }

  function renderTransect() {
    const t = S.transects.transects.find((x) => x.id === activeTransectId);
    if (!t) return;
    document.getElementById("transectTitle").textContent = `${t.title} (${t.total_km} km)`;
    document.getElementById("transectSub").textContent = t.subtitle;
    const pts = t.points;
    const W = 900, pL = 52, pR = 52;
    const maxD = Math.max(t.total_km, 1);
    const sx = (d) => pL + (d / maxD) * (W - pL - pR);
    const lithColors = S.grid.legends.lith.colors;

    // 1. Elevation + Bedrock bar
    const maxE = Math.max(...pts.map((p) => p.elev_m || 0), 300) * 1.1;
    const syE = (e) => 128 - (e / maxE) * 102;
    const elevPath = pts.map((p, i) => `${i === 0 ? "M" : "L"}${sx(p.dist_km).toFixed(1)},${syE(p.elev_m || 0).toFixed(1)}`).join(" ");
    const areaPath = elevPath + ` L${sx(pts[pts.length - 1].dist_km).toFixed(1)},128 L${sx(pts[0].dist_km).toFixed(1)},128 Z`;
    const bw = (W - pL - pR) / Math.max(pts.length, 1) + 0.8;
    const rockBar = pts.map((p) => `<rect x="${sx(p.dist_km).toFixed(1)}" y="132" width="${bw.toFixed(1)}" height="14" fill="${lithColors[p.lith_code] || "#ccc"}" />`).join("");
    const wpMarks = t.waypoints.map((w) => `
      <line x1="${sx(w.dist_km).toFixed(1)}" y1="20" x2="${sx(w.dist_km).toFixed(1)}" y2="146" stroke="rgba(28,27,24,0.22)" stroke-dasharray="3 3" />
      <text x="${sx(w.dist_km).toFixed(1)}" y="14" text-anchor="middle" font-size="10.5" font-weight="700" fill="#1c1b18">${w.label}</text>
    `).join("");

    // 2. Rain vs pH
    const maxR = Math.max(...pts.map((p) => p.rain_mm || 0), 1000) * 1.1;
    const syR = (r) => 120 - (r / maxR) * 96;
    const syPh = (v) => 120 - ((v - 4.4) / 4.4) * 96;
    const rainPath = pts.map((p, i) => `${i === 0 ? "M" : "L"}${sx(p.dist_km).toFixed(1)},${syR(p.rain_mm || 0).toFixed(1)}`).join(" ");
    const phPath = pts.filter((p) => p.ph != null).map((p, i) => `${i === 0 ? "M" : "L"}${sx(p.dist_km).toFixed(1)},${syPh(p.ph).toFixed(1)}`).join(" ");

    // 3. Clay % vs CEC/Clay
    const syC = (v) => 120 - ((v - 5) / 60) * 96;
    const syA = (v) => 120 - ((v - 10) / 100) * 96;
    const clayPath = pts.filter((p) => p.clay_pct != null).map((p, i) => `${i === 0 ? "M" : "L"}${sx(p.dist_km).toFixed(1)},${syC(p.clay_pct).toFixed(1)}`).join(" ");
    const cecPath = pts.filter((p) => p.cec_per_clay != null).map((p, i) => `${i === 0 ? "M" : "L"}${sx(p.dist_km).toFixed(1)},${syA(p.cec_per_clay).toFixed(1)}`).join(" ");

    const uniqLith = t.unique_lith_codes.map((c) =>
      `<span class="leg-item"><span class="leg-swatch" style="background:${lithColors[c] || "#ccc"}"></span>${(S.grid.legends.lith.names[c] || "").split(" (")[0]}</span>`
    ).join("");

    document.getElementById("transectCharts").innerHTML = `
      <svg viewBox="0 0 ${W} 160">
        ${wpMarks}
        <path d="${areaPath}" fill="rgba(140, 120, 96, 0.25)" />
        <path d="${elevPath}" fill="none" stroke="#3d3c47" stroke-width="2" />
        ${rockBar}
        <text x="6" y="34" font-size="10" fill="#5d594f">${Math.round(maxE)}m</text>
        <text x="6" y="128" font-size="10" fill="#5d594f">0m</text>
        <text x="6" y="143" font-size="9.5" font-weight="700" fill="#5d594f">ROCK</text>
      </svg>
      <div class="legend compact">${uniqLith}</div>
      <svg viewBox="0 0 ${W} 138">
        <path d="${rainPath}" fill="none" stroke="#2f7a8b" stroke-width="2" />
        <path d="${phPath}" fill="none" stroke="#a83c2a" stroke-width="2.2" />
        <text x="${pL}" y="14" font-size="10.5" font-weight="700" fill="#2f7a8b">Annual Rain (mm, left)</text>
        <text x="${W - pR}" y="14" font-size="10.5" font-weight="700" text-anchor="end" fill="#a83c2a">Soil pH (right: 4.4–8.8)</text>
        <text x="6" y="32" font-size="10" fill="#2f7a8b">${Math.round(maxR)}</text>
        <text x="6" y="120" font-size="10" fill="#2f7a8b">0</text>
        <text x="${W - 44}" y="32" font-size="10" fill="#a83c2a">pH 8.8</text>
        <text x="${W - 44}" y="120" font-size="10" fill="#a83c2a">pH 4.4</text>
        <line x1="${pL}" y1="120" x2="${W - pR}" y2="120" stroke="#d9d3c7" />
      </svg>
      <svg viewBox="0 0 ${W} 138">
        <path d="${clayPath}" fill="none" stroke="#5d5866" stroke-width="2" />
        <path d="${cecPath}" fill="none" stroke="#c0802e" stroke-width="2.2" stroke-dasharray="5 3" />
        <text x="${pL}" y="14" font-size="10.5" font-weight="700" fill="#5d5866">Clay % (left: 5–65%)</text>
        <text x="${W - pR}" y="14" font-size="10.5" font-weight="700" text-anchor="end" fill="#c0802e">CEC/Clay Activity (right, dashed)</text>
        <text x="6" y="32" font-size="10" fill="#5d5866">65%</text>
        <text x="6" y="120" font-size="10" fill="#5d5866">5%</text>
        <text x="${W - 44}" y="32" font-size="10" fill="#c0802e">110</text>
        <text x="${W - 44}" y="120" font-size="10" fill="#c0802e">10</text>
        <line x1="${pL}" y1="120" x2="${W - pR}" y2="120" stroke="#d9d3c7" />
      </svg>
    `;
  }

  function phColor(ph) {
    if (ph < 5.6) return "#ad3428";
    if (ph < 6.4) return "#d98245";
    if (ph < 7.3) return "#b5b06b";
    if (ph < 8.0) return "#4f868f";
    return "#2e4d76";
  }

  function renderTwoClays() {
    const W = 860, H = 370, pL = 54, pB = 42, pT = 22, pR = 24;
    const rows = S.districts.districts.filter((d) => d.clay_0_5 != null && d.cec_per_clay != null);
    const sx = (c) => pL + ((c - 5) / 55) * (W - pL - pR);
    const sy = (a) => H - pB - ((a - 15) / 95) * (H - pT - pB);

    const colOf = (d) => {
      if (scatterColor === "clay_min") return S.grid.legends.clay_min.colors[d.clay_min_code] || "#888";
      if (scatterColor === "lith") return S.grid.legends.lith.colors[d.lith_code] || "#888";
      return phColor(d.ph_0_5 || 7.0);
    };

    const dots = rows.map((d, i) => {
      const cx = sx(Math.max(5, Math.min(60, d.clay_0_5)));
      const cy = sy(Math.max(15, Math.min(110, d.cec_per_clay)));
      return `<circle class="d-dot" data-i="${i}" cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="4.2" fill="${colOf(d)}" fill-opacity="0.78" stroke="#fff" stroke-width="0.6" />`;
    }).join("");

    document.getElementById("twoClaysScatter").innerHTML = `
      <svg viewBox="0 0 ${W} ${H}">
        <rect x="${sx(32)}" y="${pT}" width="${W - pR - sx(32)}" height="${sy(68) - pT}" fill="rgba(58,56,66,0.06)" />
        <rect x="${sx(20)}" y="${sy(58)}" width="${sx(55) - sx(20)}" height="${H - pB - sy(58)}" fill="rgba(180,76,51,0.06)" />
        <line x1="${pL}" y1="${sy(68)}" x2="${W - pR}" y2="${sy(68)}" stroke="#bbb" stroke-dasharray="4 3" />
        <line x1="${sx(32)}" y1="${pT}" x2="${sx(32)}" y2="${H - pB}" stroke="#bbb" stroke-dasharray="4 3" />
        <text x="${W - pR - 6}" y="${pT + 16}" text-anchor="end" font-size="11" font-weight="700" fill="#3a3842">2:1 Smectite / High-Activity Clays</text>
        <text x="${sx(38)}" y="${H - pB - 8}" text-anchor="middle" font-size="11" font-weight="700" fill="#b44c33">1:1 Kaolinite / Weathered Clays</text>
        ${dots}
        <line x1="${pL}" y1="${H - pB}" x2="${W - pR}" y2="${H - pB}" stroke="#1c1b18" />
        <line x1="${pL}" y1="${pT}" x2="${pL}" y2="${H - pB}" stroke="#1c1b18" />
        <text x="${(pL + W - pR) / 2}" y="${H - 10}" text-anchor="middle" font-size="11.5" font-weight="700" fill="#1c1b18">Topsoil Clay % (SoilGrids v2.0)</text>
        <text x="16" y="${(pT + H - pB) / 2}" text-anchor="middle" font-size="11.5" font-weight="700" transform="rotate(-90 16 ${(pT + H - pB) / 2})" fill="#1c1b18">SOC-Corrected CEC / Clay Activity</text>
      </svg>
    `;
    document.getElementById("twoClaysScatter").querySelectorAll(".d-dot").forEach((el) => {
      el.addEventListener("mouseenter", () => {
        const d = rows[+el.dataset.i];
        document.getElementById("twoClaysDetail").textContent = `${d.district}, ${d.state} · Clay ${d.clay_0_5}% · CEC/Clay ${d.cec_per_clay} · pH ${d.ph_0_5} · ${(d.lithology || "").split(" (")[0]} · Constraint: ${d.primary_constraint}`;
      });
    });

    const legEl = document.getElementById("twoClaysLegend");
    if (scatterColor === "ph") {
      legEl.innerHTML = [["<5.6 Acidic", "#ad3428"], ["5.6–6.4", "#d98245"], ["6.4–7.3 Neutral", "#b5b06b"], ["7.3–8.0", "#4f868f"], [">8.0 Alkaline", "#2e4d76"]]
        .map(([l, c]) => `<span class="leg-item"><span class="leg-swatch" style="background:${c}"></span>${l}</span>`).join("");
    } else {
      const lg = S.grid.legends[scatterColor];
      legEl.innerHTML = Object.entries(lg.names).filter(([k]) => +k > 0).map(([k, n]) =>
        `<span class="leg-item"><span class="leg-swatch" style="background:${lg.colors[k] || "#ccc"}"></span>${n.split(" (")[0]}</span>`
      ).join("");
    }
  }

  function renderBlindSpots() {
    const groups = [
      { title: "Western Ghats: Laterite vs. Rain-Shadow Basalt", ids: [1, 2, 3], why: "Identical basalt and charnockite bedrock splits violently across the crest: >2,500 mm rain creates acidic ferricrete laterite on the west; 50 km east it builds alkaline swelling black cotton soil." },
      { title: "Northeast Triple-Province", ids: [13, 14, 15], why: "Three separate geologic histories compressed together: young acidic Brahmaputra alluvium, an uplifted Peninsular shield/karst block (Meghalaya), and crumpled Tertiary Indo-Burman flysch." },
      { title: "Vidarbha–Chhattisgarh–Telangana–Andhra Junction", ids: [4, 5, 6, 7], why: "Four bedrock families meet in one forested belt: Deccan basalt, NW–SE Gondwana coal-sandstone rifts, Bastar/Dharwar Precambrian cratons, and flat Purana limestone-shale Rice Bowl basins." },
      { title: "Great Plains vs. Thar & Rann Evaporites", ids: [11, 12, 16, 17], why: "Western IGP is thick calcareous neutral-alkaline alluvium, trending finer and moister into Gangetic tal backswamps; west of the Aravallis it flips to hyper-permeable quartz sand and salt-crusted evaporites." },
    ];
    document.getElementById("blindSpotCards").innerHTML = groups.map((g) => {
      const ps = g.ids.map((id) => S.sgfu.provinces.find((p) => p.id === id)).filter(Boolean);
      const rows = ps.map((p) => `
        <div style="margin-top:8px;padding-top:8px;border-top:1px solid var(--line)">
          <div style="display:flex;align-items:center;gap:6px"><span class="leg-swatch" style="background:${p.color}"></span><b>${p.name}</b><span class="muted small" style="margin-left:auto">${p.area_pct}% India</span></div>
          <div class="bs-stats">
            <div class="bs-pill"><b>${p.stats.clay_pct ?? "—"}%</b><span>Clay</span></div>
            <div class="bs-pill"><b>${p.stats.ph ?? "—"}</b><span>pH</span></div>
            <div class="bs-pill"><b>${p.stats.rain_mm ? Math.round(p.stats.rain_mm) : "—"}</b><span>Rain mm</span></div>
            <div class="bs-pill"><b>${p.stats.pawc_mm_m ?? "—"}</b><span>PAWC</span></div>
          </div>
        </div>
      `).join("");
      return `<article class="card"><span class="kicker">REGIONAL MOSAIC</span><h3>${g.title}</h3><p class="muted small">${g.why}</p>${rows}</article>`;
    }).join("");
  }

  function renderSentinel() {
    document.getElementById("satCaption").textContent = satMode === "rgb" ? S.sentinel.composite_rgb : S.sentinel.composite_geol;
    document.getElementById("sentinelGallery").innerHTML = S.sentinel.chips.map((c) => {
      const src = satMode === "rgb" ? c.rgb_file : c.geol_file;
      const m = c.metrics || {};
      const badge = c.status === "live"
        ? `<span class="badge ok">${c.acquisition_date} &middot; ${c.cloud_cover_pct}% cloud</span>`
        : `<span class="badge warn">Placeholder</span>`;
      return `<article class="sat-card">
        <img src="${src}" alt="${c.title} ${satMode}" loading="lazy" />
        <div class="sat-meta">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:4px">
            <span class="kicker">${c.region}</span>${badge}
          </div>
          <h4>${c.title}</h4>
          <p>${c.caption}</p>
          ${c.status === "live" ? `<div class="sat-indices">
            <span class="sat-tag">SWIR Clay ${m.clay_mineral_ratio_swir}</span>
            <span class="sat-tag">Fe Ox ${m.iron_oxide_ratio_red_blue}</span>
            <span class="sat-tag">Bare ${m.bare_soil_pct}%</span>
            <span class="sat-tag">NDVI ${m.mean_ndvi}</span>
          </div>` : ""}
        </div>
      </article>`;
    }).join("");
  }

  window.LithoTutorials = {
    init(state) {
      S = state;
      if (initialized) return;
      initialized = true;
      document.querySelectorAll(".lesson-pill").forEach((pill) => {
        pill.addEventListener("click", () => {
          const id = pill.dataset.lesson;
          document.querySelectorAll(".lesson-pill").forEach((p) => p.classList.toggle("active", p === pill));
          document.querySelectorAll(".lesson-panel").forEach((panel) => panel.classList.toggle("active", panel.id === `lesson-${id}`));
        });
      });
      document.querySelectorAll("[data-scat-color]").forEach((btn) => {
        btn.addEventListener("click", () => {
          scatterColor = btn.dataset.scatColor;
          document.querySelectorAll("[data-scat-color]").forEach((b) => b.classList.toggle("active", b === btn));
          renderTwoClays();
        });
      });
      document.querySelectorAll("[data-sat-mode]").forEach((btn) => {
        btn.addEventListener("click", () => {
          satMode = btn.dataset.satMode;
          document.querySelectorAll("[data-sat-mode]").forEach((b) => b.classList.toggle("active", b === btn));
          renderSentinel();
        });
      });
      renderTransectPicker();
      renderTransect();
      renderTwoClays();
      renderBlindSpots();
      renderSentinel();
    },
    onShow() {
      if (S) renderTransect();
    },
  };
})();
