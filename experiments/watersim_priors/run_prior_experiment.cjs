#!/usr/bin/env node
/**
 * Isolated IndiaLithoSoil -> IndiaWaterSim Physics Prior Experiment (ZERO edits to IndiaWaterSim).
 *
 * Runs 3 arms across all 511 sub-basins for 2000 (warmup), 2001-2014 (cal window), 2015-2020 (held-out val):
 *   Arm A: IndiaWaterSim raw uncalibrated baseline priors (reproduces published -0.290 median val KGE anchor)
 *   Arm B: IndiaLithoSoil v0.2 physical priors (GLiM lithology + SoilGrids clay/sand + PAWC*regolith FC + smectite beta) — ZERO calibration
 *   Arm C: IndiaWaterSim existing calibration.json benchmark (reference ceiling)
 */
const fs = require("fs");
const path = require("path");

const IWS_MAIN = "IndiaWaterSim/main";
const HYDRO_WORK = "hydrodata/work";
const LS_BASINS_PATH = "IndiaLithoSoil/main/data/derived/basins_511_lithosoil.json";
const OUT_DIR = path.resolve(__dirname);

const E = require(path.join(IWS_MAIN, "src_build/core.js"));
const DAY = 86400.0;

function loadIwsData() {
  const raw = fs.readFileSync(path.join(IWS_MAIN, "india_water_data.js"), "utf8");
  return JSON.parse(raw.slice(raw.indexOf("window.IWS_DATA=") + 16).replace(/;\s*$/, ""));
}

function loadRainBin(yr) {
  const buf = fs.readFileSync(path.join(IWS_MAIN, "rain", `${yr}.bin`));
  const magic = buf.readUInt16LE(0);
  const year = buf.readUInt16LE(2);
  const days = buf.readUInt16LE(4);
  const n = buf.readUInt16LE(6);
  if (magic !== 0x4957 || year !== yr) throw new Error(`Bad rain header ${yr}`);
  const offR = 8;
  const offTx = offR + days * n * 2;
  const offTn = offTx + days * n * 2;
  const rain = new Float32Array(days * n);
  const tmax = new Float32Array(days * n);
  const tmin = new Float32Array(days * n);
  for (let i = 0; i < days * n; i++) {
    rain[i] = buf.readUInt16LE(offR + i * 2) * 0.1;
    tmax[i] = buf.readInt16LE(offTx + i * 2) * 0.1;
    tmin[i] = buf.readInt16LE(offTn + i * 2) * 0.1;
  }
  return { days, n, rain, tmax, tmin };
}

function loadObsBin(yr) {
  const buf = fs.readFileSync(path.join(IWS_MAIN, "obs", `${yr}.bin`));
  const magic = buf.readUInt16LE(0);
  const year = buf.readUInt16LE(2);
  const days = buf.readUInt16LE(4);
  const g = buf.readUInt16LE(6);
  if (magic !== 0x4f42 || year !== yr) throw new Error(`Bad obs header ${yr}`);
  const obs = new Float32Array(days * g);
  for (let i = 0; i < days * g; i++) obs[i] = buf.readFloatLE(8 + i * 4);
  return { days, g, obs };
}

function kge(sim, obs) {
  let n = 0, sx = 0, sy = 0;
  for (let i = 0; i < obs.length; i++) {
    const o = obs[i], s = sim[i];
    if (Number.isFinite(o) && o >= 0 && Number.isFinite(s)) { sx += o; sy += s; n++; }
  }
  if (n < 30) return null;
  const mx = sx / n, my = sy / n;
  if (mx <= 1e-6) return null;
  let vx = 0, vy = 0, cxy = 0;
  for (let i = 0; i < obs.length; i++) {
    const o = obs[i], s = sim[i];
    if (Number.isFinite(o) && o >= 0 && Number.isFinite(s)) {
      const dx = o - mx, dy = s - my;
      vx += dx * dx; vy += dy * dy; cxy += dx * dy;
    }
  }
  if (vx <= 1e-9 || vy <= 1e-9) return null;
  const r = cxy / Math.sqrt(vx * vy);
  const alpha = Math.sqrt(vy / n) / Math.sqrt(vx / n);
  const beta = my / mx;
  return 1 - Math.sqrt((r - 1) ** 2 + (alpha - 1) ** 2 + (beta - 1) ** 2);
}

// Map GLiM lith code (1..15) to IndiaWaterSim LITH key (1..16)
function glimToIwsLith(code) {
  const m = {
    1: 4, 2: 9, 3: 3, 4: 8, 5: 11, 6: 16, 7: 15,
    8: 4, 9: 9, 10: 10, 11: 12, 12: 9, 13: 13, 14: 6, 15: 15,
  };
  return m[code] || 15;
}

function buildNetwork(iws, geoBasins, arm, lsById, calById) {
  const n = iws.net.n;
  const attrs = [];
  for (let i = 0; i < n; i++) {
    const b = iws.basins[i];
    const g = geoBasins[i] || {};
    const base = Object.assign({}, g.attrs || {
      lith: g.lith ?? b.lith ?? 15, clay: g.clay ?? b.clay ?? 25, sand: g.sand ?? b.sand ?? 40,
      forest: g.forest ?? b.forest ?? 0.15, slope: g.slope ?? b.slope ?? 2.0, urban: g.urban ?? b.urban ?? 0.02, karst: g.karst ?? b.karst ?? 0,
    });
    if (arm === "A_raw") {
      delete base.cal;
    } else if (arm === "B_lithosoil") {
      delete base.cal;
      const ls = lsById[String(b.id)];
      if (ls) {
        const iwsLith = glimToIwsLith(ls.lith_code);
        const clay = ls.clay_0_5 ?? base.clay;
        const sand = ls.sand_0_5 ?? base.sand;
        const slope = ls.slope_deg ?? base.slope;
        // Compute FC multiplier relative to core.js default: 120 + 220*clay + 80*forest - 120*urban
        const defaultFc = Math.max(60, Math.min(400, 120 + 220 * (clay / 100) + 80 * (base.forest || 0) - 120 * (base.urban || 0)));
        const rootM = Math.min(1.8, Math.max(0.5, (ls.bdt_m ? Math.min(1.8, 0.6 + 0.04 * ls.bdt_m) : 1.1)));
        const physFc = Math.max(60, Math.min(480, (ls.pawc_mm_m || 150) * rootM * 1.15));
        const fcM = Math.max(0.5, Math.min(2.2, physFc / defaultFc));
        const betaM = ls.clay_min_code === 1 ? 0.85 : 1.0;
        base.lith = iwsLith;
        base.clay = clay;
        base.sand = sand;
        base.slope = slope;
        base.cal = [fcM, betaM, 1.0, 1.0, 1.0, 1.0, 1.0];
      }
    } else if (arm === "C_calibrated") {
      const c = calById[String(i)];
      if (c && Array.isArray(c.mult)) base.cal = c.mult;
    }
    attrs.push(base);
  }
  return {
    n,
    down: Int32Array.from(iws.net.down),
    order: Int32Array.from(iws.net.order),
    area: Float32Array.from(iws.net.area),
    lat: Float32Array.from(iws.net.lat),
    reachK: Float32Array.from(iws.net.reachK),
    resCap: Float32Array.from(iws.net.resCap),
    attrs,
  };
}

function runArm(iws, geoBasins, arm, lsById, calById, rainYears, obsYears) {
  const N = buildNetwork(iws, geoBasins, arm, lsById, calById);
  const m = E.createModel(N, {});
  // Warmup 2000
  E.runYear(m, rainYears[2000], 1);

  const gaugedIdx = [];
  for (let i = 0; i < N.n; i++) {
    const oi = iws.net.obsIdx[i];
    if (oi >= 0) gaugedIdx.push({ i, oi, id: String(iws.basins[i].id) });
  }

  const simVal = {}; const obsVal = {};
  const simCal = {}; const obsCal = {};
  for (const g of gaugedIdx) {
    simVal[g.id] = []; obsVal[g.id] = [];
    simCal[g.id] = []; obsCal[g.id] = [];
  }

  for (let yr = 2001; yr <= 2020; yr++) {
    const f = rainYears[yr];
    const ob = obsYears[yr];
    const res = E.runYear(m, f, 1);
    const isVal = yr >= 2015;
    for (let d = 0; d < f.days; d++) {
      for (const g of gaugedIdx) {
        const q = res.q[d * N.n + g.i];
        const o = ob.obs[d * ob.g + g.oi];
        if (isVal) { simVal[g.id].push(q); obsVal[g.id].push(o); }
        else { simCal[g.id].push(q); obsCal[g.id].push(o); }
      }
    }
  }

  const scores = {};
  for (const g of gaugedIdx) {
    scores[g.id] = {
      cal_kge: kge(simCal[g.id], obsCal[g.id]),
      val_kge: kge(simVal[g.id], obsVal[g.id]),
    };
  }
  return scores;
}

function median(arr) {
  const s = arr.filter((x) => x != null && Number.isFinite(x)).sort((a, b) => a - b);
  if (!s.length) return null;
  const mid = Math.floor(s.length / 2);
  return s.length % 2 ? s[mid] : 0.5 * (s[mid - 1] + s[mid]);
}

function main() {
  console.log("Loading IndiaWaterSim & IndiaLithoSoil read-only data...");
  const iws = loadIwsData();
  const lsRaw = JSON.parse(fs.readFileSync(LS_BASINS_PATH, "utf8"));
  const lsById = {};
  for (const b of lsRaw.basins) lsById[String(b.id)] = b;
  const calJson = JSON.parse(fs.readFileSync(path.join(HYDRO_WORK, "calibration.json"), "utf8"));
  const calById = calJson.basins || calJson;
  const geoBasins = JSON.parse(fs.readFileSync(path.join(HYDRO_WORK, "basins_geo.json"), "utf8")).basins;

  const rainYears = {}, obsYears = {};
  for (let yr = 2000; yr <= 2020; yr++) {
    rainYears[yr] = loadRainBin(yr);
    if (yr >= 2001) obsYears[yr] = loadObsBin(yr);
  }

  const results = { generated_utc: new Date().toISOString(), arms: {}, per_basin: {} };
  for (const arm of ["A_raw", "B_lithosoil", "C_calibrated"]) {
    console.log(`Running arm ${arm}...`);
    const sc = runArm(iws, geoBasins, arm, lsById, calById, rainYears, obsYears);
    const valList = Object.values(sc).map((x) => x.val_kge).filter((x) => x != null);
    const calList = Object.values(sc).map((x) => x.cal_kge).filter((x) => x != null);
    results.arms[arm] = {
      n_val: valList.length,
      median_cal_kge: Math.round(median(calList) * 1000) / 1000,
      median_val_kge: Math.round(median(valList) * 1000) / 1000,
      pct_val_gt_0: Math.round((valList.filter((x) => x > 0).length / valList.length) * 1000) / 10,
    };
    console.log(`  -> ${arm}:`, results.arms[arm]);
    for (const [id, v] of Object.entries(sc)) {
      if (!results.per_basin[id]) results.per_basin[id] = {};
      results.per_basin[id][arm] = v;
    }
  }

  fs.writeFileSync(path.join(OUT_DIR, "raw_results.json"), JSON.stringify(results, null, 2));
  console.log("Wrote raw_results.json");
}

main();
