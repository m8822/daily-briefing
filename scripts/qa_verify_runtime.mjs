#!/usr/bin/env node
/**
 * Runtime DOM QA verifier for Daily Briefing standalone HTML files and GitHub Pages homepage.
 * Executes the embedded <script> blocks in a sandboxed VM with a DOM harness, tests all 3 themes
 * (particle, perplexity, ground), and fails on ANY runtime exception, blank render, NaN%, or undefined.
 */
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";

function makeMockElement(id = "") {
  const listeners = {};
  return {
    id,
    innerHTML: "",
    textContent: "",
    value: "",
    href: "",
    download: "",
    style: {},
    classList: {
      _set: new Set(),
      add(c) { this._set.add(c); },
      remove(c) { this._set.delete(c); },
      toggle(c, f) { if (f === undefined) { this._set.has(c) ? this._set.delete(c) : this._set.add(c); } else if (f) { this._set.add(c); } else { this._set.delete(c); } },
      contains(c) { return this._set.has(c); }
    },
    _attrs: {},
    setAttribute(k, v) { this._attrs[k] = String(v); },
    getAttribute(k) { return this._attrs[k] ?? null; },
    addEventListener(ev, fn) { (listeners[ev] ||= []).push(fn); },
    dispatch(ev) { (listeners[ev] || []).forEach(fn => fn({ target: this, currentTarget: this, preventDefault() {} })); },
    appendChild() {},
    remove() {},
    click() {},
    querySelector() { return makeMockElement(); },
    querySelectorAll() { return []; },
  };
}

function runHtmlInVm(filePath) {
  const html = fs.readFileSync(filePath, "utf8");
  const scripts = [...html.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/gi)].map(m => m[1]);
  if (!scripts.length) {
    throw new Error("No <script> tags found");
  }

  const elements = new Map();
  // Pre-register every id="..." found in HTML
  for (const m of html.matchAll(/\bid="([^"]+)"/g)) {
    elements.set(m[1], makeMockElement(m[1]));
  }
  const docEl = makeMockElement("html");
  docEl.outerHTML = html;

  const themeBtns = ["particle", "perplexity", "ground"].map(t => {
    const b = makeMockElement(`btn-${t}`);
    b.setAttribute("data-set-theme", t);
    return b;
  });

  const storage = new Map();
  const document = {
    documentElement: docEl,
    body: makeMockElement("body"),
    getElementById(id) {
      if (!elements.has(id)) elements.set(id, makeMockElement(id));
      return elements.get(id);
    },
    querySelector(sel) {
      if (sel.startsWith("#")) return this.getElementById(sel.slice(1));
      return makeMockElement(sel);
    },
    querySelectorAll(sel) {
      if (sel === "[data-set-theme]") return themeBtns;
      return [];
    },
    createElement(tag) { return makeMockElement(tag); },
    addEventListener(ev, fn) { if (ev === "DOMContentLoaded") fn(); },
  };

  const sandbox = {
    document,
    window: { location: { href: "https://m8822.github.io/daily-briefing/", pathname: "/" }, addEventListener() {} },
    localStorage: {
      getItem(k) { return storage.has(k) ? storage.get(k) : null; },
      setItem(k, v) { storage.set(k, String(v)); },
    },
    URL: { createObjectURL() { return "blob:mock"; }, revokeObjectURL() {} },
    Blob: class { constructor(parts) { this.parts = parts; } },
    setTimeout,
    clearTimeout,
    console,
  };
  sandbox.window.document = document;
  sandbox.window.localStorage = sandbox.localStorage;
  sandbox.globalThis = sandbox;

  const ctx = vm.createContext(sandbox);
  for (let i = 0; i < scripts.length; i++) {
    vm.runInContext(scripts[i], ctx, { filename: `${path.basename(filePath)}#script${i}` });
  }

  // Determine whether this is a standalone edition (#appRoot) or the homepage
  const appRoot = elements.get("appRoot");
  if (appRoot) {
    // Test all 3 themes by triggering theme buttons
    const outputs = {};
    for (const btn of themeBtns) {
      const t = btn.getAttribute("data-set-theme");
      btn.dispatch("click");
      const rendered = appRoot.innerHTML || "";
      outputs[t] = rendered;
      if (html.includes('"entertainmentRadar": [') && !html.includes('"entertainmentRadar": []') && !rendered.includes("ent-card")) {
        throw new Error(`Theme '${t}' failed to render Entertainment & Gaming Radar (.ent-card)`);
      }
      if (rendered.length < 4000) {
        throw new Error(`Theme '${t}' rendered too short (${rendered.length} chars)`);
      }
      const plain = rendered.replace(/<[^>]+>/g, " ");
      if (plain.includes("NaN%")) throw new Error(`Theme '${t}' contains 'NaN%'`);
      if (/\bundefined\b/.test(plain)) throw new Error(`Theme '${t}' contains 'undefined'`);
    }
    return { kind: "edition", chars: outputs.particle.length };
  }

  // Homepage check: sum rendered innerHTML of dynamic containers
  let totalRendered = 0;
  let combinedPlain = "";
  for (const [id, el] of elements.entries()) {
    if (el.innerHTML) {
      totalRendered += el.innerHTML.length;
      combinedPlain += " " + el.innerHTML.replace(/<[^>]+>/g, " ");
    }
  }
  if (totalRendered < 4000) {
    throw new Error(`Homepage rendered containers too short (${totalRendered} chars)`);
  }
  if (/"entertainmentRadar":\s*\[\s*\{/.test(html)) {
    const entEl = elements.get("entGrid");
    if (!entEl || !entEl.innerHTML.includes("ent-card")) {
      throw new Error("Homepage failed to render Entertainment & Gaming Radar (.ent-card) despite entertainmentRadar data");
    }
  }
  if (combinedPlain.includes("NaN%")) throw new Error("Homepage contains 'NaN%'");
  if (/\bundefined\b/.test(combinedPlain)) throw new Error("Homepage contains 'undefined'");
  return { kind: "homepage", chars: totalRendered };
}

const files = process.argv.slice(2);
if (!files.length) {
  console.error("Usage: node qa_verify_runtime.mjs <file1.html> [file2.html ...]");
  process.exit(2);
}

let failures = 0;
for (const f of files) {
  try {
    const res = runHtmlInVm(f);
    console.log(`PASS [${res.kind}] ${path.basename(f)} (${res.chars} rendered HTML chars)`);
  } catch (err) {
    failures++;
    console.error(`FAIL ${path.basename(f)}: ${err.message}`);
  }
}

if (failures > 0) {
  console.error(`\nQA FAILED: ${failures}/${files.length} file(s) failed runtime rendering.`);
  process.exit(1);
}
console.log(`\nALL ${files.length} FILE(S) PASSED RUNTIME DOM QA (including Particle, Perplexity, and Ground News themes)!`);
