"""台股觀察室 R1.1 的頁面骨架、樣式與前端腳本。

版面沿用 AntiGravity V2 的操作方式：左側控制中心、上方快速檢視、五個分頁
（市場體制／產業觀察／雙層選股／個股深度透視／歷史印證）。所有數字只讀取
observatory.json 的既有快照與序列；瀏覽器的自選股編輯只存在 localStorage。
"""

HTML_HEAD = """<!doctype html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light">
<title>台股觀察室｜五個分頁的唯讀研究介面</title>
<style>
:root {
  --bg: #f2efe7;
  --panel: #fffdf8;
  --panel-2: #f8f4ea;
  --ink: #1f2a30;
  --muted: #5e6a70;
  --line: #ddd5c6;
  --teal: #0f5c5c;
  --teal-dark: #0a4242;
  --gold: #d7a64b;
  --danger: #a32119;
  --danger-bg: #fbe7e3;
  --warn: #8a5106;
  --warn-bg: #fdf0d8;
  --recovery: #1c5d86;
  --recovery-bg: #e5f0f7;
  --normal: #24633c;
  --normal-bg: #e3f1e7;
  --unknown: #5d666d;
  --unknown-bg: #eceff1;
  --shadow: 0 10px 28px rgba(31, 42, 48, 0.08);
  --radius: 16px;
}
* { box-sizing: border-box; }
[hidden] { display: none !important; }
html { scroll-behavior: smooth; }
body {
  margin: 0;
  background: var(--bg);
  color: var(--ink);
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans TC",
    "PingFang TC", "Microsoft JhengHei", sans-serif;
  line-height: 1.65;
  font-size: 15px;
}
body.modal-open { overflow: hidden; }
a { color: var(--teal); text-underline-offset: 3px; }
a:hover { color: var(--teal-dark); }
button, input, select { font: inherit; }
button { color: inherit; }
code {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 0.9em;
  background: rgba(15, 92, 92, 0.08);
  padding: 0.1em 0.36em;
  border-radius: 5px;
  overflow-wrap: anywhere;
}
.sr-only {
  position: absolute !important;
  width: 1px; height: 1px;
  padding: 0; margin: -1px;
  overflow: hidden; clip: rect(0, 0, 0, 0);
  white-space: nowrap; border: 0;
}
.skip-link {
  position: absolute; left: 12px; top: -60px; z-index: 200;
  background: #fff; color: var(--teal-dark); padding: 8px 12px;
  border-radius: 8px; border: 2px solid var(--teal);
}
.skip-link:focus { top: 10px; }
:focus-visible { outline: 3px solid rgba(215, 166, 75, 0.78); outline-offset: 2px; }
.topbar {
  background:
    radial-gradient(circle at 88% 8%, rgba(255, 255, 255, 0.16), transparent 30%),
    linear-gradient(135deg, #0a4242 0%, #0f5c5c 58%, #1b6f65 100%);
  color: #f7fbf8;
  padding: 24px 0 18px;
  border-bottom: 4px solid var(--gold);
}
.topbar-inner {
  max-width: 1400px; margin: 0 auto; padding: 0 24px;
  display: flex; justify-content: space-between; gap: 18px;
  align-items: flex-start; flex-wrap: wrap;
}
.brand { flex: 1 1 520px; min-width: 0; }
.topbar .eyebrow { color: #bfe3d8; }
.topbar h1 { margin: 2px 0 6px; font-size: clamp(1.45rem, 2.6vw, 2.05rem); letter-spacing: 0.02em; }
.topbar .lede { max-width: 780px; margin: 0 0 10px; color: #e2f1ec; font-size: 0.95rem; }
.eyebrow, .section-kicker {
  margin: 0; font-size: 0.75rem; font-weight: 750;
  letter-spacing: 0.13em; text-transform: uppercase; color: var(--teal);
}
.quick-search { flex: 0 1 340px; min-width: 240px; max-width: 100%; }
.quick-label { display: block; font-size: 0.78rem; color: #bfe3d8; margin-bottom: 4px; font-weight: 700; }
.quick-row { display: flex; gap: 6px; }
.quick-row select {
  flex: 1 1 auto; min-width: 0; border: 1px solid rgba(255, 255, 255, 0.4);
  background: #fff; color: var(--ink); border-radius: 10px; padding: 8px 10px;
}
.quick-row .primary-button { background: #fff; color: var(--teal-dark); border-color: #fff; white-space: nowrap; }
.quick-row .primary-button:hover { background: #eef7f4; color: var(--teal-dark); }
.meta-chips { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }
.chip {
  display: inline-flex; align-items: center; gap: 5px;
  padding: 4px 10px; border: 1px solid rgba(255, 255, 255, 0.28);
  border-radius: 999px; background: rgba(0, 0, 0, 0.15);
  color: #f2fbf8; font-size: 0.8rem;
}
.chip code { background: rgba(255, 255, 255, 0.14); color: #f2fbf8; }
.app-shell {
  max-width: 1400px; margin: 0 auto; padding: 18px 24px 0;
  display: grid; grid-template-columns: 286px minmax(0, 1fr); gap: 18px;
  align-items: start;
}
.content { min-width: 0; }
.sidebar {
  position: sticky; top: 14px; max-height: calc(100vh - 28px); overflow-y: auto;
  background: var(--panel); border: 1px solid var(--line); border-radius: var(--radius);
  box-shadow: var(--shadow); padding: 16px 16px 18px;
}
.side-block { padding: 0 0 13px; margin: 0 0 13px; border-bottom: 1px dashed var(--line); }
.side-block:last-child { border-bottom: 0; margin-bottom: 0; padding-bottom: 0; }
.side-title { margin: 0 0 4px; font-size: 1.08rem; }
.side-block h3 { margin: 0 0 6px; font-size: 0.88rem; color: var(--teal-dark); letter-spacing: 0.02em; }
.side-badge {
  display: inline-block; margin: 0 0 6px; padding: 2px 9px; border-radius: 999px;
  background: #e7f3ef; color: var(--teal-dark); font-size: 0.76rem; font-weight: 750;
}
.side-note { margin: 6px 0 0; color: var(--muted); font-size: 0.78rem; line-height: 1.55; }
.side-label { display: block; font-size: 0.78rem; color: var(--muted); margin-bottom: 3px; }
.sidebar input[type="number"] {
  width: 100%; border: 1px solid var(--line); border-radius: 10px;
  padding: 7px 10px; background: #fff; color: var(--ink);
}
.side-actions { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }
.date-tabs { display: flex; flex-direction: column; gap: 6px; }
.date-tabs .tab-button { text-align: left; border-radius: 10px; padding: 7px 11px; }
.lab-lines { margin-top: 8px; display: grid; gap: 3px; }
.lab-row { display: flex; justify-content: space-between; gap: 8px; font-size: 0.82rem; }
.lab-row span { color: var(--muted); }
.lab-row strong { font-variant-numeric: tabular-nums; white-space: nowrap; }
.side-stat { font-size: 0.86rem; }
.rule-list { margin: 0; padding-left: 18px; font-size: 0.82rem; color: var(--muted); }
.rule-list strong { color: var(--ink); }
.link-button { text-decoration: none; display: inline-flex; align-items: center; }
.tab-button, .ghost-button, .primary-button, .range-button, .scope-button {
  appearance: none; border: 1px solid var(--line); background: var(--panel);
  border-radius: 999px; padding: 7px 13px; font-weight: 650; cursor: pointer;
  transition: background 0.15s, border-color 0.15s, color 0.15s;
}
.ghost-button.small { padding: 5px 10px; font-size: 0.8rem; }
.tab-button:hover, .ghost-button:hover, .primary-button:hover, .range-button:hover, .scope-button:hover {
  border-color: var(--teal); color: var(--teal-dark);
}
.tab-button[aria-pressed="true"], .range-button[aria-pressed="true"], .scope-button[aria-pressed="true"] {
  background: var(--teal); border-color: var(--teal); color: #fff;
}
.primary-button { background: var(--teal); border-color: var(--teal); color: #fff; }
.primary-button:hover { background: var(--teal-dark); color: #fff; }
.tabs {
  position: sticky; top: 0; z-index: 25;
  display: flex; gap: 6px; flex-wrap: nowrap; overflow-x: auto;
  padding: 9px 2px; margin-bottom: 4px;
  background: rgba(242, 239, 231, 0.97);
  border-bottom: 1px solid var(--line);
  backdrop-filter: blur(8px);
  scrollbar-width: thin;
}
.tab {
  appearance: none; border: 1px solid var(--line); background: var(--panel);
  border-radius: 999px; padding: 7px 13px; font-weight: 700; cursor: pointer;
  white-space: nowrap; flex: 0 0 auto; font-size: 0.86rem;
}
.tab:hover { border-color: var(--teal); color: var(--teal-dark); }
.tab[aria-selected="true"] { background: var(--teal); border-color: var(--teal); color: #fff; }
main { padding: 8px 0 30px; }
.panel {
  background: var(--panel); border: 1px solid var(--line);
  border-radius: var(--radius); padding: 20px 22px; margin-bottom: 16px;
  box-shadow: var(--shadow);
}
.section-head {
  display: flex; justify-content: space-between; align-items: flex-start;
  gap: 14px; flex-wrap: wrap; margin-bottom: 12px;
}
.section-head h2, .section-head h3 { margin: 2px 0 0; }
.section-head h2 { font-size: 1.3rem; }
.section-head h3 { font-size: 1.05rem; }
.section-note { max-width: 680px; color: var(--muted); font-size: 0.86rem; margin: 0; }
.muted { color: var(--muted); }
.fineprint { color: var(--muted); font-size: 0.84rem; margin: 12px 0 0; }
.market-head { display: flex; justify-content: space-between; gap: 20px; align-items: flex-start; margin-bottom: 16px; flex-wrap: wrap; }
.market-head h2 { margin: 2px 0 4px; font-size: clamp(1.3rem, 2.2vw, 1.7rem); }
.target-card {
  min-width: 240px; max-width: 330px; padding: 14px 17px;
  border-radius: 14px; border: 1px solid var(--line); background: var(--panel-2);
  display: flex; flex-direction: column; gap: 2px;
}
.target-card.tone-danger { background: var(--danger-bg); border-color: #efb7ae; }
.target-card.tone-warn { background: var(--warn-bg); border-color: #e8ca90; }
.target-card.tone-normal { background: var(--normal-bg); border-color: #b9d9c2; }
.target-card.tone-unknown { background: var(--unknown-bg); border-color: #cdd4d8; }
.target-label { font-size: 0.8rem; font-weight: 700; color: var(--muted); }
.target-value { font-size: 2.35rem; line-height: 1.1; letter-spacing: -0.02em; }
.target-note { font-size: 0.84rem; color: var(--muted); }
.badge {
  display: inline-flex; align-items: center; border-radius: 999px;
  padding: 2px 9px; font-size: 0.78rem; font-weight: 750;
  white-space: nowrap; border: 1px solid transparent; vertical-align: middle;
}
.badge-danger { background: var(--danger-bg); color: var(--danger); border-color: #e8ada3; }
.badge-warn { background: var(--warn-bg); color: var(--warn); border-color: #e5c78f; }
.badge-recovery { background: var(--recovery-bg); color: var(--recovery); border-color: #a9cbe0; }
.badge-normal { background: var(--normal-bg); color: var(--normal); border-color: #acd3b9; }
.badge-high { background: var(--danger-bg); color: var(--danger); border-color: #e8ada3; }
.badge-medium { background: var(--warn-bg); color: var(--warn); border-color: #e5c78f; }
.badge-low { background: var(--normal-bg); color: var(--normal); border-color: #acd3b9; }
.badge-unknown { background: var(--unknown-bg); color: var(--unknown); border-color: #cdd4d8; }
.metric-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; margin: 14px 0; }
.metric-grid.three { grid-template-columns: repeat(3, minmax(0, 1fr)); }
.metric {
  background: var(--panel-2); border: 1px solid #e7e0d3; border-radius: 11px;
  padding: 11px 12px; min-width: 0;
}
.metric.pending { border-style: dashed; background: #fbf9f4; }
.metric-label { display: block; color: var(--muted); font-size: 0.78rem; }
.metric strong { display: block; font-size: 1.2rem; line-height: 1.3; margin: 2px 0; overflow-wrap: anywhere; }
.metric strong.metric-text { font-size: 0.95rem; }
.metric.pending strong { color: var(--muted); font-size: 0.95rem; }
.metric small { display: block; color: var(--muted); font-size: 0.78rem; line-height: 1.45; }
.cutoff-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; margin: 12px 0; }
.cutoff { border-left: 3px solid var(--gold); padding: 2px 0 2px 11px; }
.cutoff span { display: block; color: var(--muted); font-size: 0.76rem; }
.cutoff strong { display: block; font-size: 0.95rem; overflow-wrap: anywhere; }
.cutoff small { display: block; color: var(--muted); font-size: 0.78rem; line-height: 1.45; }
.reason-box {
  background: #f5f9fc; border: 1px solid #b9d3e3; border-radius: 12px;
  padding: 12px 14px; margin: 12px 0; font-size: 0.92rem;
}
.reason-box p { margin: 4px 0; }
.info-strip {
  background: #fff8e8; border: 1px solid #e8d09c; border-radius: 12px;
  padding: 10px 13px; margin: 10px 0 14px; font-size: 0.86rem; color: #5d4412;
}
.info-strip p { margin: 0; }
.table-wrap { overflow-x: auto; margin: 12px 0 4px; border: 1px solid var(--line); border-radius: 11px; }
table { border-collapse: collapse; width: 100%; font-size: 0.88rem; background: #fff; }
th, td { padding: 9px 11px; text-align: left; border-bottom: 1px solid #ece6da; vertical-align: top; }
th { background: var(--panel-2); color: var(--muted); font-size: 0.78rem; letter-spacing: 0.03em; white-space: nowrap; }
tr:last-child td { border-bottom: 0; }
td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
.stock-table tbody tr:hover { background: #f6faf8; }
.stock-table tbody tr.is-active { background: #f0f8f5; }
.stock-open {
  appearance: none; border: 0; background: transparent; padding: 2px 4px;
  color: var(--teal-dark); font-weight: 800; cursor: pointer; text-align: left;
  text-decoration: underline; text-underline-offset: 3px;
}
.stock-open .stock-name { display: block; color: var(--muted); font-weight: 600; font-size: 0.8rem; text-decoration: none; }
.star-button {
  appearance: none; border: 1px solid var(--line); background: #fff;
  border-radius: 999px; width: 30px; height: 30px; cursor: pointer;
  font-size: 1rem; line-height: 1; color: #9a8f7a; padding: 0;
}
.star-button:hover { border-color: var(--gold); color: #b8861f; }
.star-button[aria-pressed="true"] { background: #fff4d8; border-color: var(--gold); color: #a16d00; }
.detail-link {
  appearance: none; border: 1px solid var(--line); background: var(--panel);
  border-radius: 999px; padding: 5px 11px; font-weight: 700; color: var(--teal-dark); cursor: pointer;
  white-space: nowrap;
}
.detail-link:hover { border-color: var(--teal); background: var(--panel-2); }
.empty-note { color: var(--muted); padding: 12px 0; }
.term-link {
  appearance: none; border: 0; background: transparent; padding: 0 1px;
  color: var(--teal-dark); font-weight: 700; cursor: pointer;
  text-decoration: underline; text-decoration-style: dotted; text-underline-offset: 3px;
}
.term-link:hover { text-decoration-style: solid; }
.term-help {
  display: inline-flex; align-items: center; justify-content: center;
  width: 1.25em; height: 1.25em; border-radius: 50%; border: 1px solid #9bb9b3;
  background: #f2faf7; color: var(--teal-dark); font-size: 0.78em; font-weight: 800;
  cursor: pointer; vertical-align: middle; padding: 0;
}
.chart-controls { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; margin: 8px 0; }
.range-button { padding: 5px 11px; font-size: 0.84rem; }
.check-label { display: inline-flex; align-items: center; gap: 5px; font-size: 0.84rem; color: var(--muted); margin-left: 4px; }
.chart-stage {
  position: relative; border: 1px solid var(--line); border-radius: 12px;
  background: #fff; padding: 8px 8px 4px; overflow: hidden;
}
.chart-stage svg { display: block; width: 100%; height: auto; }
.chart-tooltip {
  position: absolute; z-index: 3; pointer-events: none;
  background: rgba(20, 32, 36, 0.94); color: #f7fbf8; border-radius: 9px;
  padding: 8px 10px; font-size: 0.78rem; line-height: 1.5; min-width: 168px;
  box-shadow: 0 8px 20px rgba(0, 0, 0, 0.2);
}
.chart-legend { display: flex; gap: 12px; flex-wrap: wrap; font-size: 0.8rem; color: var(--muted); margin: 6px 2px 0; }
.legend-item { display: inline-flex; align-items: center; gap: 5px; }
.legend-swatch { width: 18px; height: 3px; border-radius: 2px; display: inline-block; }
.chart-summary { font-size: 0.86rem; color: var(--muted); margin: 8px 0 0; }
.axis-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; margin-top: 12px; }
.axis-block { background: var(--panel-2); border: 1px solid #e7e0d3; border-radius: 12px; padding: 13px 14px; }
.evidence-item { background: #fff; border: 1px solid #ece6da; border-radius: 10px; padding: 10px 11px; margin-top: 8px; }
.evidence-head { display: flex; justify-content: space-between; gap: 8px; align-items: flex-start; flex-wrap: wrap; }
.evidence-head strong { font-size: 0.9rem; }
.evidence-item p { margin: 6px 0; font-size: 0.86rem; }
.evidence-meta { color: var(--muted); font-size: 0.78rem; line-height: 1.55; }
.why-bars { margin: 10px 0; display: grid; gap: 8px; }
.why-row { display: grid; grid-template-columns: 124px minmax(0, 1fr) 86px; gap: 9px; align-items: center; font-size: 0.86rem; }
.why-track { background: #f1ede4; border-radius: 6px; height: 18px; overflow: hidden; }
.why-fill { height: 100%; border-radius: 6px; background: #c98d7f; }
.why-fill.market { background: #6d9fbf; }
.why-fill.sox { background: #d7a64b; }
.why-row .num { text-align: right; font-variant-numeric: tabular-nums; font-weight: 700; }
.formula-box { background: var(--panel-2); border: 1px solid #e7e0d3; border-radius: 11px; padding: 10px 12px; font-size: 0.86rem; margin: 8px 0; }
.detail-top { display: flex; justify-content: space-between; gap: 14px; flex-wrap: wrap; align-items: flex-start; }
.detail-identity { display: flex; align-items: center; gap: 9px; flex-wrap: wrap; }
.detail-identity h3 { margin: 0; font-size: 1.3rem; }
.detail-identity .company-name { font-size: 1.05rem; font-weight: 650; color: var(--muted); }
.detail-toolbar { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; margin: 8px 0 12px; }
.detail-toolbar select {
  border: 1px solid var(--line); border-radius: 10px; padding: 7px 10px; background: #fff;
  color: var(--ink); max-width: 100%; min-width: 0; flex: 1 1 220px;
}
.icon-button {
  appearance: none; border: 1px solid var(--line); background: #fff;
  border-radius: 999px; padding: 6px 11px; font-weight: 700; cursor: pointer;
}
.icon-button:hover:not(:disabled) { border-color: var(--teal); color: var(--teal-dark); }
.icon-button:disabled { opacity: 0.45; cursor: not-allowed; }
.industry-bars { display: grid; gap: 6px; margin: 12px 0; }
.ind-row {
  appearance: none; border: 1px solid transparent; background: transparent;
  display: grid; grid-template-columns: 112px minmax(0, 1fr) 84px 56px; gap: 8px;
  align-items: center; width: 100%; text-align: left; padding: 5px 7px;
  border-radius: 9px; cursor: pointer; font-size: 0.86rem;
}
.ind-row:hover { background: var(--panel-2); border-color: var(--line); }
.ind-row[aria-pressed="true"] { background: #eef7f4; border-color: #b9d3c3; }
.ind-name { font-weight: 700; overflow-wrap: anywhere; }
.ind-track { background: #f1ede4; border-radius: 6px; height: 18px; overflow: hidden; }
.ind-fill { height: 100%; border-radius: 6px; background: #2f7f78; }
.ind-fill.neg { background: #c98d7f; }
.ind-value { text-align: right; font-variant-numeric: tabular-nums; font-weight: 700; white-space: nowrap; }
.ind-count { text-align: right; color: var(--muted); font-size: 0.78rem; white-space: nowrap; }
.selection-controls { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin: 10px 0 4px; }
.selection-controls select {
  border: 1px solid var(--line); border-radius: 999px; padding: 7px 11px; background: #fff; color: var(--ink);
}
.search-box { display: flex; align-items: center; gap: 4px; flex: 1 1 220px; min-width: 180px; max-width: 360px; }
.search-box input {
  width: 100%; border: 1px solid var(--line); background: #fff;
  border-radius: 999px; padding: 7px 12px; color: var(--ink);
}
.search-clear {
  appearance: none; border: 0; background: transparent; color: var(--muted);
  cursor: pointer; padding: 5px 8px; border-radius: 999px; font-weight: 700;
}
.search-clear:hover { background: var(--panel-2); color: var(--teal-dark); }
.overlay {
  position: fixed; inset: 0; z-index: 60;
  background: rgba(16, 28, 31, 0.55);
  display: flex; align-items: flex-start; justify-content: center;
  padding: 28px 16px; overflow-y: auto;
}
.overlay-top { z-index: 90; }
.modal {
  background: var(--panel); border-radius: 18px; border: 1px solid var(--line);
  box-shadow: 0 24px 60px rgba(0, 0, 0, 0.24);
  width: min(980px, 100%); max-height: calc(100vh - 56px);
  display: flex; flex-direction: column; overflow: hidden;
}
.modal-sm { width: min(680px, 100%); }
.modal-bar {
  display: flex; align-items: center; gap: 8px; flex-wrap: wrap;
  padding: 12px 16px; border-bottom: 1px solid var(--line); background: var(--panel-2);
}
.modal-bar .spacer { flex: 1; }
.modal-body { padding: 18px 20px 24px; overflow-y: auto; }
.modal-body h2 { margin: 0 0 4px; font-size: 1.3rem; }
.modal-close {
  appearance: none; border: 1px solid var(--line); background: #fff;
  border-radius: 999px; padding: 6px 12px; font-weight: 750; cursor: pointer;
}
.modal-close:hover { border-color: var(--teal); color: var(--teal-dark); }
.help-drawer {
  position: fixed; z-index: 110; top: 0; right: 0; bottom: 0;
  width: min(430px, 100vw); background: var(--panel);
  border-left: 1px solid var(--line); box-shadow: -18px 0 50px rgba(0, 0, 0, 0.22);
  display: flex; flex-direction: column;
}
.help-drawer-head {
  display: flex; align-items: center; justify-content: space-between; gap: 10px;
  padding: 14px 16px; border-bottom: 1px solid var(--line); background: var(--panel-2);
}
.help-drawer-head strong { font-size: 0.95rem; }
.help-drawer-body { padding: 16px 18px 26px; overflow-y: auto; }
.help-card-title { margin: 4px 0 2px; font-size: 1.25rem; }
.help-card-cat { display: inline-block; font-size: 0.75rem; font-weight: 750; color: var(--teal-dark); background: #e7f3ef; border-radius: 999px; padding: 2px 9px; margin-bottom: 8px; }
.help-block { margin: 12px 0; }
.help-block h4 { margin: 0 0 3px; font-size: 0.82rem; color: var(--muted); letter-spacing: 0.04em; }
.help-block p { margin: 0; }
.help-block.lead p { font-size: 1.02rem; font-weight: 600; }
.help-block.warn { background: #fff6e6; border: 1px solid #ecd29f; border-radius: 10px; padding: 10px 12px; }
.help-block.warn h4 { color: var(--warn); }
.help-details { margin-top: 12px; }
.help-details summary { cursor: pointer; font-weight: 700; color: var(--teal-dark); padding: 4px 0; }
.help-details p { margin: 6px 0; font-size: 0.9rem; }
.help-sources { margin: 8px 0 0; padding-left: 18px; font-size: 0.86rem; }
.help-sources li { margin: 5px 0; }
.help-footer { margin-top: 18px; padding-top: 12px; border-top: 1px dashed var(--line); font-size: 0.82rem; color: var(--muted); }
.hc-layout { display: grid; grid-template-columns: 290px minmax(0, 1fr); gap: 16px; margin-top: 12px; }
.hc-side { min-width: 0; }
.hc-side input[type="search"] {
  width: 100%; border: 1px solid var(--line); border-radius: 10px; padding: 8px 11px; background: #fff;
}
.hc-categories { display: flex; flex-wrap: wrap; gap: 5px; margin: 8px 0; }
.hc-cat { appearance: none; border: 1px solid var(--line); background: #fff; border-radius: 999px; padding: 4px 9px; font-size: 0.78rem; cursor: pointer; }
.hc-cat[aria-pressed="true"] { background: var(--teal); border-color: var(--teal); color: #fff; }
.hc-list { display: grid; gap: 5px; max-height: 360px; overflow-y: auto; padding-right: 2px; }
.hc-term {
  appearance: none; text-align: left; border: 1px solid var(--line); background: #fff;
  border-radius: 9px; padding: 7px 10px; cursor: pointer;
}
.hc-term:hover, .hc-term[aria-pressed="true"] { border-color: var(--teal); background: #f3faf7; }
.hc-term strong { display: block; font-size: 0.9rem; }
.hc-term small { color: var(--muted); font-size: 0.75rem; }
.hc-detail { background: var(--panel-2); border: 1px solid #e7e0d3; border-radius: 12px; padding: 14px 16px; min-height: 220px; }
.guide-card { background: var(--panel-2); border: 1px solid #e7e0d3; border-radius: 12px; padding: 16px; margin: 12px 0; }
.guide-card p { margin: 0; }
.guide-progress { font-size: 0.8rem; color: var(--muted); font-weight: 700; }
.guide-actions { display: flex; justify-content: space-between; gap: 8px; margin-top: 12px; }
.provenance-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; margin: 12px 0 16px; }
.provenance-grid > div { background: var(--panel-2); border: 1px solid #e7e0d3; border-radius: 11px; padding: 11px 12px; min-width: 0; }
.provenance-grid span { display: block; color: var(--muted); font-size: 0.76rem; }
.provenance-grid strong, .provenance-grid code { display: block; margin: 2px 0; overflow-wrap: anywhere; }
.provenance-grid small { display: block; color: var(--muted); font-size: 0.78rem; }
details { border: 1px solid var(--line); border-radius: 11px; padding: 9px 12px; margin: 8px 0; background: #fff; }
summary { cursor: pointer; font-weight: 700; color: var(--teal-dark); }
.source-table { margin-top: 8px; font-size: 0.8rem; }
.source-table td, .source-table th { padding: 7px 8px; }
.source-table .url { max-width: 430px; overflow-wrap: anywhere; }
.limitations-list { margin: 8px 0 0; padding-left: 20px; color: var(--muted); font-size: 0.88rem; }
.limitations-list li { margin: 4px 0; }
footer { color: var(--muted); font-size: 0.8rem; padding: 0 0 28px; text-align: center; }
@media (max-width: 980px) {
  .app-shell { grid-template-columns: 1fr; padding: 14px 16px 0; }
  .sidebar { position: static; max-height: none; overflow: visible; }
  .tabs { position: static; }
  .topbar-inner { padding: 0 16px; }
  .metric-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .metric-grid.three { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .cutoff-grid, .provenance-grid { grid-template-columns: 1fr; }
  .axis-grid { grid-template-columns: 1fr; }
  .hc-layout { grid-template-columns: 1fr; }
  .hc-list { max-height: 220px; }
}
@media (max-width: 600px) {
  .app-shell { padding: 12px 12px 0; }
  .panel { padding: 15px; }
  .metric-grid, .metric-grid.three { grid-template-columns: 1fr; }
  .overlay { padding: 0; }
  .modal { max-height: 100vh; min-height: 100vh; border-radius: 0; width: 100%; }
  .modal-body { padding: 14px 15px 24px; }
  .why-row { grid-template-columns: 100px minmax(0, 1fr) 76px; font-size: 0.8rem; }
  .ind-row { grid-template-columns: 86px minmax(0, 1fr) 72px; }
  .ind-count { display: none; }
  .target-card { max-width: none; width: 100%; }
}
@media print {
  body { background: #fff; }
  .topbar { background: #fff; color: #000; border-bottom: 1px solid #000; }
  .topbar .eyebrow, .lede, .chip { color: #333; }
  .tabs, .sidebar, .overlay, .help-drawer, .detail-link, .star-button { display: none !important; }
  .app-shell { display: block; }
  .panel { box-shadow: none; break-inside: avoid; }
}
</style>
</head>
<body>
<a class="skip-link" href="#main-content">跳到主要內容</a>
"""

HTML_BODY = """<header class="topbar">
  <div class="topbar-inner">
    <div class="brand">
      <p class="eyebrow">台股觀察室・R1.1 唯讀互動版</p>
      <h1>台股趨勢預判與選股研究觀察室</h1>
      <p class="lede">左側控制中心選決策日、實驗資金與自選股；右側五個分頁依序看市場體制、產業觀察、雙層選股、個股深度透視與歷史印證。所有名詞都能點開白話說明。</p>
    </div>
    <div class="quick-search">
      <label class="quick-label" for="quick-search-select">快速檢視個股</label>
      <div class="quick-row">
        <select id="quick-search-select" aria-label="快速檢視個股"></select>
        <button type="button" class="primary-button" id="quick-detail-btn">看詳情</button>
      </div>
    </div>
  </div>
  <div class="topbar-inner">
    <div class="meta-chips" id="top-meta" aria-label="目前模式與資料版本"></div>
  </div>
</header>
<div class="app-shell">
  <aside class="sidebar" id="sidebar" aria-label="控制中心">
    <section class="side-block">
      <h2 class="side-title">控制中心</h2>
      <p class="side-badge">唯讀・歷史重播・不寫入帳本</p>
      <p class="side-note">這裡只讀取既有快照；切換日期、分頁或名詞都不會更新資料或寫入帳本。</p>
    </section>
    <section class="side-block">
      <h3>決策日期</h3>
      <div class="date-tabs" id="date-tabs" role="group" aria-label="切換決策日期"></div>
      <p class="side-note" id="date-detail"></p>
    </section>
    <section class="side-block">
      <h3>我的實驗室（金額試算）</h3>
      <label class="side-label" for="capital-input">實驗資金（新台幣）</label>
      <input id="capital-input" type="number" min="0" step="1000" value="100000" inputmode="numeric">
      <div class="lab-lines" id="lab-summary"></div>
      <p class="side-note">只把市場股票部位上限乘上實驗資金；個股配置與張數尚未放行，不是下單建議。</p>
    </section>
    <section class="side-block">
      <h3>觀察名單設定</h3>
      <div class="side-stat" id="watchlist-stat"></div>
      <p class="side-note">按表格裡的 ☆ 只存在這台電腦的瀏覽器。永久修改請編輯 <code>config/watchlist.csv</code> 的 <code>my_watchlist</code> 欄位（1＝自選、0＝只放觀察池），再重跑 <code>observe --watchlist config/watchlist.csv</code>。</p>
      <div class="side-actions">
        <button type="button" class="ghost-button small" id="export-watchlist">匯出 watchlist.csv</button>
        <button type="button" class="ghost-button small" id="reset-watchlist">恢復預設自選</button>
      </div>
    </section>
    <section class="side-block">
      <h3>情境與規則（固定）</h3>
      <ul class="rule-list">
        <li>台股情境 <strong>−3%</strong></li>
        <li>費半情境 <strong>−5%</strong></li>
        <li>市場上限規則 <strong>market-risk-v1</strong></li>
      </ul>
      <p class="side-note">本版沿用快照固定情境，不即時重算；互動情境模擬待後續階段接入。</p>
    </section>
    <section class="side-block">
      <h3>說明與資料</h3>
      <div class="side-actions">
        <button type="button" class="ghost-button small" id="page-help-btn">？本頁說明</button>
        <button type="button" class="ghost-button small" id="help-center-btn">說明中心</button>
        <button type="button" class="ghost-button small" id="guide-open-btn">新手導覽</button>
        <a class="ghost-button small link-button" href="#data-status" id="data-status-link" data-goto-tab="verification">資料狀態</a>
      </div>
    </section>
  </aside>
  <div class="content">
    <div class="tabs" role="tablist" aria-label="五個分頁">
      <button type="button" class="tab" role="tab" id="tab-btn-market" data-tab="market" aria-controls="panel-market" aria-selected="true">市場體制與總經脈動</button>
      <button type="button" class="tab" role="tab" id="tab-btn-industry" data-tab="industry" aria-controls="panel-industry" aria-selected="false" tabindex="-1">產業動能移轉場</button>
      <button type="button" class="tab" role="tab" id="tab-btn-selection" data-tab="selection" aria-controls="panel-selection" aria-selected="false" tabindex="-1">雙層選股與建議配置</button>
      <button type="button" class="tab" role="tab" id="tab-btn-xray" data-tab="xray" aria-controls="panel-xray" aria-selected="false" tabindex="-1">個股深度透視 (X-Ray)</button>
      <button type="button" class="tab" role="tab" id="tab-btn-verification" data-tab="verification" aria-controls="panel-verification" aria-selected="false" tabindex="-1">歷史推估與即時印證中心</button>
    </div>
    <div id="page-status" class="sr-only" role="status" aria-live="polite"></div>
    <main id="main-content" tabindex="-1">
      <section class="tab-panel" id="panel-market" role="tabpanel" aria-labelledby="tab-btn-market" data-panel="market"><div id="market-panel"></div></section>
      <section class="tab-panel" id="panel-industry" role="tabpanel" aria-labelledby="tab-btn-industry" data-panel="industry" hidden><div id="industry-panel"></div></section>
      <section class="tab-panel" id="panel-selection" role="tabpanel" aria-labelledby="tab-btn-selection" data-panel="selection" hidden><div id="selection-panel"></div></section>
      <section class="tab-panel" id="panel-xray" role="tabpanel" aria-labelledby="tab-btn-xray" data-panel="xray" hidden><div id="xray-panel"></div></section>
      <section class="tab-panel" id="panel-verification" role="tabpanel" aria-labelledby="tab-btn-verification" data-panel="verification" hidden><div id="verification-panel"></div></section>
    </main>
    <footer>台股觀察室 R1.1・唯讀歷史重播／快照展示・非投資建議・2024–2025 保留期未開啟</footer>
  </div>
</div>

<aside class="help-drawer" id="help-drawer" role="dialog" aria-labelledby="help-drawer-title" hidden>
  <div class="help-drawer-head">
    <strong id="help-drawer-title">名詞白話說明</strong>
    <button type="button" class="modal-close" id="help-drawer-close">關閉（Esc）</button>
  </div>
  <div class="help-drawer-body" id="help-drawer-body"></div>
</aside>

<div class="overlay overlay-top" id="help-center-modal" hidden>
  <div class="modal" role="dialog" aria-modal="true" aria-labelledby="hc-title" tabindex="-1">
    <div class="modal-bar">
      <strong id="hc-title">說明中心</strong>
      <span class="spacer"></span>
      <button type="button" class="ghost-button" id="guide-start">▶ 新手導覽</button>
      <button type="button" class="modal-close" id="help-center-close">關閉（Esc）</button>
    </div>
    <div class="modal-body">
      <p class="muted" style="margin-top:0">用白話查名詞、頁面操作與第一次使用。可搜尋中文、英文縮寫或別稱，例如「月線」「MDD」「自選」。每頁左側的「？本頁說明」會對應目前分頁。</p>
      <div class="hc-layout">
        <div class="hc-side">
          <label class="sr-only" for="hc-search">搜尋名詞</label>
          <input id="hc-search" type="search" placeholder="搜尋名詞、別稱或英文縮寫" autocomplete="off">
          <div class="hc-categories" id="hc-categories" role="group" aria-label="依分類篩選"></div>
          <div class="hc-list" id="hc-list"></div>
        </div>
        <div class="hc-detail" id="hc-detail" aria-live="polite"></div>
      </div>
    </div>
  </div>
</div>

<div class="overlay overlay-top" id="guide-modal" hidden>
  <div class="modal modal-sm" role="dialog" aria-modal="true" aria-labelledby="guide-title" tabindex="-1">
    <div class="modal-bar">
      <strong>新手導覽</strong>
      <span class="spacer"></span>
      <button type="button" class="modal-close" id="guide-close">結束導覽（Esc）</button>
    </div>
    <div class="modal-body">
      <p class="guide-progress" id="guide-progress"></p>
      <div class="guide-card">
        <h2 id="guide-title" style="font-size:1.12rem"></h2>
        <p id="guide-body" style="margin-top:8px"></p>
      </div>
      <p class="fineprint">導覽只使用這份展示資料，不會登入、同步或寫入任何帳戶。</p>
      <div class="guide-actions">
        <button type="button" class="ghost-button" id="guide-prev">← 上一步</button>
        <button type="button" class="primary-button" id="guide-next">下一步 →</button>
      </div>
    </div>
  </div>
</div>

<noscript>
  <div class="app-shell" style="display:block"><div class="panel"><h2>需要啟用 JavaScript</h2><p>本頁是離線互動頁，需以瀏覽器啟用 JavaScript 才能切換日期、分頁、自選股與名詞說明。資料仍完整保存在同目錄的 observatory.json。</p></div></div>
</noscript>
<script type="application/json" id="observatory-data">__OBSERVATORY_DATA__</script>
"""

SCRIPT = r"""
(function () {
  "use strict";
  var DATA = JSON.parse(document.getElementById("observatory-data").textContent);
  var TABS = ["market", "industry", "selection", "xray", "verification"];
  var TAB_LABELS = {
    market: "市場體制與總經脈動",
    industry: "產業動能移轉場",
    selection: "雙層選股與建議配置",
    xray: "個股深度透視 (X-Ray)",
    verification: "歷史推估與即時印證中心"
  };
  var PAGE_BY_TAB = {
    market: "market", industry: "industry", selection: "selection",
    xray: "xray", verification: "verification"
  };
  var RANGES = { "1M": 22, "3M": 66, "6M": 132, "1Y": 252, "ALL": null };
  var CHART = { W: 760, H: 362, PL: 58, PR: 18, PT: 16, PB: 222, VT: 268, VB: 342 };
  var MARKET_CHART = { W: 860, H: 320, PL: 62, PR: 18, PT: 18, PB: 42 };
  var WATCHLIST_KEY = "stock-research-watchlist-observatory-r1.1";
  var UNIVERSE_BY_CODE = {};
  (DATA.universe || []).forEach(function (row) { UNIVERSE_BY_CODE[row.code] = row; });

  function loadWatchlist() {
    var defaults = ((DATA.watchlist && DATA.watchlist.default) || []).slice();
    try {
      var raw = window.localStorage.getItem(WATCHLIST_KEY);
      if (!raw) return defaults;
      var parsed = JSON.parse(raw);
      if (!Array.isArray(parsed)) return defaults;
      return parsed.filter(function (code) { return !!UNIVERSE_BY_CODE[code]; });
    } catch (err) {
      return defaults;
    }
  }
  function saveWatchlist() {
    try { window.localStorage.setItem(WATCHLIST_KEY, JSON.stringify(state.myWatchlist)); } catch (err) { /* 忽略瀏覽器封鎖儲存 */ }
  }

  var state = {
    activeTab: "market",
    activeDate: DATA.display.dates[0].date,
    search: "",
    scope: "mine",
    groupFilter: "全部",
    activeStock: ((DATA.watchlist && DATA.watchlist.default) || [])[0] ||
      ((DATA.universe || [])[0] || {}).code || null,
    chartRange: "6M",
    showMA5: false,
    marketRange: "1Y",
    industryHorizon: "r20",
    industryGroup: null,
    capital: 100000,
    myWatchlist: loadWatchlist(),
    hcQuery: "",
    hcCategory: "全部",
    hcSelected: null,
    guideStep: 0,
    helpReturnFocus: null,
    lastStockFocus: null
  };

  function $(id) { return document.getElementById(id); }
  function esc(value) {
    return String(value === null || value === undefined ? "" : value)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }
  function isNum(v) { return typeof v === "number" && isFinite(v); }
  function fmtPct(v) {
    if (!isNum(v)) return "資料不足";
    var n = v * 100;
    return (n > 0 ? "+" : "") + n.toFixed(2) + "%";
  }
  function fmtPrice(v) { return isNum(v) ? v.toFixed(2) : "資料不足"; }
  function fmtMoney(v) {
    if (!isNum(v)) return "資料不足";
    return "NT$" + Math.round(v).toLocaleString("en-US");
  }
  function fmtRatio(v) { return isNum(v) ? v.toFixed(2) + " 倍" : "資料不足"; }
  function tone(text) {
    if (text === null || text === undefined) return "unknown";
    var s = String(text);
    if (s.indexOf("最高風險") === 0) return "danger";
    if (s.indexOf("升溫") === 0) return "warn";
    if (s.indexOf("修復") === 0) return "recovery";
    if (s.indexOf("常態") === 0) return "normal";
    if (s.indexOf("高") >= 0) return "high";
    if (s.indexOf("中") >= 0) return "medium";
    if (s.indexOf("低") >= 0) return "low";
    return "unknown";
  }
  function badge(text, forcedTone) {
    return '<span class="badge badge-' + esc(forcedTone || tone(text)) + '">' + esc(text) + "</span>";
  }
  function term(termId, label) {
    return '<button type="button" class="term-link" data-term="' + esc(termId) +
      '" aria-label="查看名詞說明：' + esc(label) + '">' + esc(label) + "</button>";
  }
  function info(termId, label) {
    return '<button type="button" class="term-help" data-term="' + esc(termId) +
      '" aria-label="查看名詞說明：' + esc(label || termId) + '" title="' + esc(label || termId) + '">i</button>';
  }
  function currentDay() {
    var found = null;
    DATA.display.dates.forEach(function (day) { if (day.date === state.activeDate) found = day; });
    return found || DATA.display.dates[0];
  }
  function dayStocks(day) { return day.stocks || []; }
  function stockInfo(code) { return UNIVERSE_BY_CODE[code] || null; }
  function stockName(code) { return DATA.names[code] || ((stockInfo(code) || {}).name) || ("代號 " + code); }
  function currentStock() {
    var day = currentDay();
    var found = null;
    dayStocks(day).forEach(function (stock) { if (stock.code === state.activeStock) found = stock; });
    return found;
  }
  function ensureActiveStock(day) {
    var codes = dayStocks(day).map(function (stock) { return stock.code; });
    if (!codes.length) { state.activeStock = null; return; }
    if (!state.activeStock || codes.indexOf(state.activeStock) < 0) state.activeStock = codes[0];
  }
  function inWatchlist(code) { return state.myWatchlist.indexOf(code) >= 0; }
  function targetPct(day) {
    var m = /^(\d+(?:\.\d+)?)%$/.exec((day.market && day.market.target_label) || "");
    return m ? Number(m[1]) : null;
  }
  function evidenceSummary(stock) {
    var total = 0, stale = 0;
    ((stock.evidence && stock.evidence.axes) || []).forEach(function (axis) {
      (axis.items || []).forEach(function (item) { total += 1; if (item.stale) stale += 1; });
    });
    if (!total) return { text: "無覆核紀錄", tone: "unknown", total: 0, stale: 0 };
    if (stale) return { text: total + " 項・" + stale + " 逾期", tone: "unknown", total: total, stale: stale };
    return { text: total + " 項在期限內", tone: "normal", total: total, stale: 0 };
  }
  function filteredStocks(day) {
    var q = state.search.trim().toLowerCase();
    return dayStocks(day).filter(function (stock) {
      if (state.scope === "mine" && !inWatchlist(stock.code)) return false;
      var row = stockInfo(stock.code);
      if (state.groupFilter && state.groupFilter !== "全部") {
        if (!row || row.group !== state.groupFilter) return false;
      }
      if (!q) return true;
      var hay = (stock.code + " " + stockName(stock.code) + " " +
        ((row && row.group) || "") + " " + ((row && row.segment) || "")).toLowerCase();
      return hay.indexOf(q) >= 0;
    });
  }
  function announce(text) {
    var node = $("page-status");
    if (!node) return;
    node.textContent = "";
    window.setTimeout(function () { node.textContent = text; }, 20);
  }
  function anyOverlayOpen() {
    return !$("help-center-modal").hidden || !$("guide-modal").hidden || !$("help-drawer").hidden;
  }
  function syncBodyLock() { document.body.classList.toggle("modal-open", anyOverlayOpen()); }
  function focusable(container) {
    return Array.prototype.slice.call(container.querySelectorAll(
      'button:not([disabled]), a[href], input:not([disabled]), select, textarea, summary, [tabindex]:not([tabindex="-1"])'
    )).filter(function (el) { return !el.hidden && el.offsetParent !== null; });
  }
  function trapFocus(container, event) {
    if (event.key !== "Tab") return;
    var nodes = focusable(container);
    if (!nodes.length) { event.preventDefault(); container.focus(); return; }
    var first = nodes[0], last = nodes[nodes.length - 1];
    if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
    else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
  }
  function nextCondition(stateName) {
    if (stateName === "最高風險") return "原始壓力需連續 3 個交易日回到常態（0）才進修復；之後再連續 3 個交易日才回常態。期間若再遇最高風險，天數重新計算。";
    if (stateName === "修復") return "再連續 3 個交易日原始壓力為常態（0）才回常態；期間壓力再升高會重新計算。";
    if (stateName === "升溫") return "原始壓力回到常態（0）才解除升溫。";
    if (stateName === "常態") return "原始壓力維持常態（0）；若升到 1 或 2，市場狀態會跟著改變。";
    return "等待資料補齊並通過檢查後，才重新計算狀態。";
  }

  function labHtml(day) {
    var pct = targetPct(day);
    var capital = isNum(state.capital) && state.capital >= 0 ? state.capital : 0;
    var budget = pct === null ? null : capital * pct / 100;
    return '<div class="lab-row"><span>實驗資金</span><strong>' + fmtMoney(capital) + "</strong></div>" +
      '<div class="lab-row"><span>市場股票部位上限</span><strong>' + esc(day.market.target_label) + "</strong></div>" +
      '<div class="lab-row"><span>可投入股票上限</span><strong>' + (budget === null ? "資料不足" : fmtMoney(budget)) + "</strong></div>" +
      '<div class="lab-row"><span>保留現金</span><strong>' + (budget === null ? "資料不足" : fmtMoney(capital - budget)) + "</strong></div>";
  }
  function renderLab(day) {
    var side = $("lab-summary");
    if (side) side.innerHTML = labHtml(day);
    var sel = $("selection-lab");
    if (sel) sel.innerHTML = labHtml(day);
  }
  function renderTopMeta() {
    var day = currentDay();
    var m = day.market;
    var total = (DATA.universe || []).length;
    $("top-meta").innerHTML =
      '<span class="chip">唯讀・歷史重播</span>' +
      '<span class="chip">決策時點 ' + esc(m.decision_at_label) + "</span>" +
      '<span class="chip">資料截止 ' + esc(m.taiex.cutoff_label) + "</span>" +
      '<span class="chip">快照 <code>' + esc(m.snapshot_short) + "…</code></span>" +
      '<span class="chip">我的自選 ' + state.myWatchlist.length + " / 觀察池 " + total + " 檔</span>" +
      '<span class="chip">不寫入帳本</span>' +
      '<span class="chip">說明詞條 ' + Object.keys(DATA.help.terms).length + " 則</span>";
  }
  function renderQuickSearch() {
    var sel = $("quick-search-select");
    if (!sel) return;
    var rows = (DATA.universe || []).slice().sort(function (a, b) {
      return a.code < b.code ? -1 : (a.code > b.code ? 1 : 0);
    });
    if (!rows.length) {
      rows = dayStocks(currentDay()).map(function (stock) {
        return { code: stock.code, name: stockName(stock.code), group: "" };
      });
    }
    sel.innerHTML = rows.map(function (row) {
      return '<option value="' + esc(row.code) + '">' + esc(row.code + " " + (row.name || stockName(row.code)) +
        (row.group ? "（" + row.group + "）" : "")) + "</option>";
    }).join("");
    if (state.activeStock) sel.value = state.activeStock;
  }
  function renderSidebar(day) {
    var html = "";
    DATA.display.dates.forEach(function (item) {
      var active = item.date === state.activeDate;
      html += '<button type="button" class="tab-button" data-date="' + esc(item.date) +
        '" aria-pressed="' + (active ? "true" : "false") + '">' + esc(item.date) + "・" +
        esc(item.market.state) + "（上限 " + esc(item.market.target_label) + "）</button>";
    });
    $("date-tabs").innerHTML = html;
    $("date-detail").textContent = "決策時點：" + day.market.decision_at_label + "・下次覆核：" + day.market.next_review;
    renderLab(day);
    var source = (DATA.watchlist && DATA.watchlist.source) || "內建預設";
    $("watchlist-stat").innerHTML = "<strong>我的自選 " + state.myWatchlist.length + " 檔</strong>／觀察池 " +
      (DATA.universe || []).length + ' 檔<br><span class="muted">預設來源：' + esc(source) + "</span>";
  }
  function renderTabs() {
    TABS.forEach(function (tab) {
      var btn = $("tab-btn-" + tab);
      var panel = $("panel-" + tab);
      var active = tab === state.activeTab;
      if (btn) {
        btn.setAttribute("aria-selected", active ? "true" : "false");
        btn.setAttribute("tabindex", active ? "0" : "-1");
      }
      if (panel) panel.hidden = !active;
    });
  }
  function switchTab(tab, opts) {
    if (TABS.indexOf(tab) < 0) return;
    var changed = state.activeTab !== tab;
    state.activeTab = tab;
    renderTabs();
    if (changed && !(opts && opts.silent)) announce("已切換至分頁：" + TAB_LABELS[tab]);
  }
// __SCRIPT_CHUNK_1_END__
"""

SCRIPT += r"""
  function renderMarket(day) {
    var m = day.market, taiex = m.taiex, sox = m.sox;
    var soxAvail = sox.fresh
      ? "收盤 " + esc(sox.close_day) + "；可用時點：台北 " + esc(sox.available_at_label_taipei) +
        "（來源時區 " + esc(sox.available_at_label_source) + "）"
      : "無近期可用的費半收盤資料（不沿用舊值）";
    var rangeButtons = ["1M", "3M", "6M", "1Y", "ALL"].map(function (key) {
      var label = { "1M": "1 個月", "3M": "3 個月", "6M": "6 個月", "1Y": "1 年", "ALL": "全部" }[key];
      return '<button type="button" class="range-button" data-market-range="' + key + '" aria-pressed="' +
        (state.marketRange === key ? "true" : "false") + '">' + label + "</button>";
    }).join("");
    var pending = [
      ["台幣匯率（USD/TWD）", "熱錢流向與出口業匯損"],
      ["美國 10 年期公債殖利率", "折現率與成長股評價"],
      ["台積電 ADR 溢價", "台美科技股隔夜連動"],
      ["景氣對策信號", "總體景氣分數與燈號"],
      ["M1B−M2 資金動能", "市場資金鬆緊"],
      ["國家隊護盤強度", "急跌時的公股承接"]
    ].map(function (item) {
      return '<div class="metric pending"><span class="metric-label">' + esc(item[0]) + "</span>" +
        "<strong>尚未接入</strong><small>" + esc(item[1]) + "；R5 資料驗收後才顯示</small></div>";
    }).join("");
    var html =
      '<section class="panel market-card" aria-label="市場風險卡">' +
        '<div class="market-head">' +
          "<div>" +
            '<p class="section-kicker">第 1 分頁・市場體制與總經脈動</p>' +
            "<h2>" + esc(day.date) + " " + badge(m.state) + "</h2>" +
            '<p class="muted">決策時點：' + esc(m.decision_at_label) + "・下次覆核：" + esc(m.next_review) + "</p>" +
          "</div>" +
          '<div class="target-card tone-' + esc(m.target_tone) + '">' +
            '<span class="target-label">' + term("exposure", "股票目標部位上限") + "</span>" +
            '<strong class="target-value">' + esc(m.target_label) + "</strong>" +
            '<span class="target-note">' + esc(m.target_note) + "</span>" +
          "</div>" +
        "</div>" +
        '<div class="metric-grid">' +
          '<div class="metric"><span class="metric-label">台股前收距近 60 日高點 ' + info("drawdown", "距近 60 日高點跌幅") + "</span>" +
            "<strong>" + esc(fmtPct(taiex.drawdown_60d)) + "</strong>" +
            "<small>前收 " + esc(fmtPrice(taiex.previous_close)) + "・在 " + term("ma60", "60 日均線") +
            "下：" + (taiex.below_ma60 === null ? "資料不足" : (taiex.below_ma60 ? "是" : "否")) + "</small></div>" +
          '<div class="metric"><span class="metric-label">' + term("sox", "費半最近可用收盤") + " " + info("sox", "費半") + "</span>" +
            "<strong>" + esc(sox.close_day || "無近期資料") + "</strong>" +
            "<small>近五日 " + esc(fmtPct(sox.five_day_return)) + " " + info("sox_five", "費半近五日") + "</small></div>" +
          '<div class="metric"><span class="metric-label">' + term("sox_new", "較前一台股決策新增的美股報酬") + "</span>" +
            "<strong>" + esc(sox.new_return === null ? "無新觀察或資料不足" : fmtPct(sox.new_return)) + "</strong>" +
            "<small>費半對原始訊號：" + esc(m.sox_contribution) + "</small></div>" +
          '<div class="metric"><span class="metric-label">對照規則</span>' +
            '<strong class="metric-text">只看台股：' + esc(m.local_state) + "</strong>" +
            "<small>費半深跌規則：" + esc(m.google_state) + "</small></div>" +
        "</div>" +
        '<div class="cutoff-grid">' +
          '<div class="cutoff"><span>台股資料截止</span><strong>' + esc(taiex.cutoff_label) + "</strong><small>決策使用決策日前最後一個台股收盤</small></div>" +
          '<div class="cutoff"><span>費半資料截止</span><strong>' + esc(sox.cutoff_label) + "</strong><small>" + soxAvail + "</small></div>" +
          '<div class="cutoff"><span>市場快照</span><strong><code>' + esc(m.snapshot_short) + "…</code></strong><small>" + esc(m.snapshot_coverage) + "</small></div>" +
        "</div>" +
        '<div class="reason-box">' +
          "<p><strong>今天的研究規則結論：</strong>" + esc(m.decision_summary) + "。這是規則輸出，不是個人化投資建議，也不代表已成交。</p>" +
          "<p><strong>規則上的下一個觀察條件：</strong>" + esc(nextCondition(m.state)) + "</p>" +
          "<p><strong>即使上限為 0%：</strong>仍保留觀察清單與個股風險，不會把觀察名單清空。</p>" +
        "</div>" +
        '<p class="fineprint">' + esc(m.model_note) + " 市場狀態由固定規則重播；法人與信用因子尚未納入市場模型。</p>" +
      "</section>" +
      '<section class="panel" aria-label="台股大盤走勢">' +
        '<div class="section-head"><div><p class="section-kicker">大盤走勢</p><h3>台股加權指數收盤與月線、季線</h3></div>' +
          '<p class="section-note">以已驗證快照的台股收盤計算；只畫到資料截止日，不預測未來。</p></div>' +
        '<div class="chart-controls" role="group" aria-label="大盤圖表期間">' + rangeButtons + info("chart", "互動走勢圖") + "</div>" +
        '<div class="chart-legend">' +
          '<span class="legend-item"><span class="legend-swatch" style="background:#1f2a30"></span>加權指數收盤</span>' +
          '<span class="legend-item"><span class="legend-swatch" style="background:#c07a1a"></span>MA20 月線</span>' +
          '<span class="legend-item"><span class="legend-swatch" style="background:#1c5d86"></span>MA60 季線</span>' +
        "</div>" +
        '<div id="market-chart-wrap"></div>' +
        '<p class="chart-summary" id="market-chart-summary"></p>' +
        '<p class="fineprint">本圖是收盤折線圖，不是 K 線圖；切換期間只改變顯示範圍，不會改變任何規則或數字。</p>' +
      "</section>" +
      '<section class="panel" aria-label="總經與跨市場">' +
        '<div class="section-head"><div><p class="section-kicker">總經與跨市場</p><h3>AntiGravity 總經欄位對照</h3></div>' +
          '<p class="section-note">本版只接入已驗證的費半；其餘欄位尚未接入，不顯示估計值或佔位數字。</p></div>' +
        '<div class="metric-grid">' +
          '<div class="metric"><span class="metric-label">' + term("sox", "費半（SOX）") + "</span>" +
            "<strong>" + esc(sox.close_day || "無近期資料") + "</strong>" +
            "<small>近五日 " + esc(fmtPct(sox.five_day_return)) + "・截止 " + esc(sox.cutoff_label) + "</small></div>" +
          pending +
        "</div>" +
      "</section>";
    $("market-panel").innerHTML = html;
    try { renderMarketChart(day); } catch (err) {
      var wrap = $("market-chart-wrap");
      if (wrap) wrap.innerHTML = '<p class="empty-note">大盤圖表暫時無法顯示，上方文字卡仍可使用。</p>';
    }
  }

  function linePath(values, start, end, xOf, yOf) {
    var d = "", pen = false;
    for (var i = start; i < end; i++) {
      var v = values[i];
      if (!isNum(v)) { pen = false; continue; }
      d += (pen ? "L" : "M") + xOf(i).toFixed(1) + " " + yOf(v).toFixed(1) + " ";
      pen = true;
    }
    return d.trim();
  }

  function renderMarketChart(day) {
    var wrap = $("market-chart-wrap");
    if (!wrap) return;
    var ms = (DATA.market_series || {})[state.activeDate];
    var summaryEl = $("market-chart-summary");
    if (!ms || !ms.days || ms.days.length < 2) {
      wrap.innerHTML = '<p class="empty-note">此快照沒有足夠的大盤收盤序列。</p>';
      if (summaryEl) summaryEl.textContent = "";
      return;
    }
    var n = RANGES[state.marketRange];
    var len = ms.days.length;
    var start = n === null ? 0 : Math.max(0, len - n);
    var end = len, count = end - start;
    if (count < 2) {
      wrap.innerHTML = '<p class="empty-note">此區間少於 2 個交易日，請改選較長期間。</p>';
      if (summaryEl) summaryEl.textContent = "";
      return;
    }
    var values = [];
    for (var i = start; i < end; i++) {
      if (isNum(ms.close[i])) values.push(ms.close[i]);
      if (isNum(ms.ma20[i])) values.push(ms.ma20[i]);
      if (isNum(ms.ma60[i])) values.push(ms.ma60[i]);
    }
    if (!values.length) {
      wrap.innerHTML = '<p class="empty-note">此區間沒有有效收盤。</p>';
      return;
    }
    var minV = Math.min.apply(null, values), maxV = Math.max.apply(null, values);
    if (minV === maxV) { minV -= 1; maxV += 1; }
    var pad = (maxV - minV) * 0.06; minV -= pad; maxV += pad;
    var C = MARKET_CHART;
    var PW = C.W - C.PL - C.PR;
    var xOf = function (idx) { return count === 1 ? C.PL + PW / 2 : C.PL + (idx - start) / (count - 1) * PW; };
    var yOf = function (v) { return C.PT + (maxV - v) / (maxV - minV) * (C.H - C.PB - C.PT); };
    var svg = "";
    for (var g = 0; g < 4; g++) {
      var gv = maxV - g * (maxV - minV) / 3;
      var gy = yOf(gv);
      svg += '<line x1="' + C.PL + '" y1="' + gy.toFixed(1) + '" x2="' + (C.W - C.PR) + '" y2="' + gy.toFixed(1) + '" stroke="#e8e1d4" stroke-width="1"/>';
      svg += '<text x="' + (C.PL - 7) + '" y="' + (gy + 4).toFixed(1) + '" text-anchor="end" font-size="11" fill="#5e6a70">' +
        (gv >= 1000 ? Math.round(gv).toLocaleString("en-US") : gv.toFixed(1)) + "</text>";
    }
    var ticks = [];
    [0, 0.25, 0.5, 0.75, 1].forEach(function (f) {
      var idx = start + Math.round(f * (count - 1));
      if (ticks.indexOf(idx) < 0) ticks.push(idx);
    });
    ticks.forEach(function (idx) {
      svg += '<text x="' + xOf(idx).toFixed(1) + '" y="' + (C.H - C.PB + 20) + '" text-anchor="middle" font-size="11" fill="#5e6a70">' +
        esc(ms.days[idx].slice(5)) + "</text>";
    });
    var ma60Path = linePath(ms.ma60, start, end, xOf, yOf);
    var ma20Path = linePath(ms.ma20, start, end, xOf, yOf);
    var closePath = linePath(ms.close, start, end, xOf, yOf);
    if (ma60Path) svg += '<path d="' + ma60Path + '" fill="none" stroke="#1c5d86" stroke-width="1.7"/>';
    if (ma20Path) svg += '<path d="' + ma20Path + '" fill="none" stroke="#c07a1a" stroke-width="1.7"/>';
    svg += '<path d="' + closePath + '" fill="none" stroke="#1f2a30" stroke-width="2.1"/>';
    svg += '<line id="market-crosshair" x1="0" y1="' + C.PT + '" x2="0" y2="' + (C.H - C.PB) + '" stroke="#1f2a30" stroke-width="1" stroke-dasharray="3 3" hidden/>';
    svg += '<rect class="market-overlay" x="' + C.PL + '" y="' + C.PT + '" width="' + PW + '" height="' + (C.H - C.PB - C.PT) + '" fill="transparent" style="cursor:crosshair"/>';
    var svgHtml = '<svg viewBox="0 0 ' + C.W + " " + C.H + '" role="img" aria-label="台股加權指數收盤與月線、季線走勢圖">' + svg + "</svg>";
    var firstClose = ms.close[start], lastClose = ms.close[end - 1];
    var change = firstClose > 0 ? lastClose / firstClose - 1 : null;
    function lastNum(arr) {
      for (var z = end - 1; z >= 0; z--) if (isNum(arr[z])) return arr[z];
      return null;
    }
    var summary = "顯示 " + ms.days[start] + " 至 " + ms.days[end - 1] + "，共 " + count +
      " 個交易日；加權指數由 " + fmtPrice(firstClose) + " 到 " + fmtPrice(lastClose) +
      "（" + fmtPct(change) + "）。最新 MA20 " + fmtPrice(lastNum(ms.ma20)) +
      "、MA60 " + fmtPrice(lastNum(ms.ma60)) + "。";
    var tableRows = "";
    var tableStart = Math.max(start, end - 260);
    for (var r = tableStart; r < end; r++) {
      tableRows += "<tr><td>" + esc(ms.days[r]) + '</td><td class="num">' + esc(fmtPrice(ms.close[r])) +
        '</td><td class="num">' + (isNum(ms.ma20[r]) ? esc(fmtPrice(ms.ma20[r])) : "—") +
        '</td><td class="num">' + (isNum(ms.ma60[r]) ? esc(fmtPrice(ms.ma60[r])) : "—") + "</td></tr>";
    }
    var tableNote = tableStart > start ? "（數據表僅列最近 260 個交易日）" : "";
    wrap.innerHTML =
      '<div class="chart-stage" id="market-chart-stage">' + svgHtml +
        '<div class="chart-tooltip" id="market-chart-tooltip" hidden></div></div>' +
      '<details class="chart-data"><summary>查看大盤數據表' + tableNote + "</summary>" +
        '<div class="table-wrap" style="max-height:300px;overflow:auto"><table><thead><tr><th>日期</th>' +
        '<th class="num">加權指數</th><th class="num">MA20</th><th class="num">MA60</th></tr></thead><tbody>' +
        tableRows + "</tbody></table></div></details>";
    if (summaryEl) summaryEl.textContent = summary;
    var stage = $("market-chart-stage");
    if (!stage) return;
    var svgEl = stage.querySelector("svg");
    var overlay = stage.querySelector(".market-overlay");
    var cross = stage.querySelector("#market-crosshair");
    var tip = $("market-chart-tooltip");
    if (!svgEl || !overlay || !cross || !tip) return;
    function hideTip() { tip.hidden = true; cross.setAttribute("hidden", ""); }
    overlay.addEventListener("pointermove", function (event) {
      var rect = svgEl.getBoundingClientRect();
      var px = (event.clientX - rect.left) / rect.width * C.W;
      var ratio = (px - C.PL) / PW;
      var idx = start + Math.round(Math.max(0, Math.min(1, ratio)) * (count - 1));
      var cx = xOf(idx);
      cross.setAttribute("x1", cx.toFixed(1));
      cross.setAttribute("x2", cx.toFixed(1));
      cross.removeAttribute("hidden");
      tip.innerHTML = "<strong>" + esc(ms.days[idx]) + "</strong><br>加權指數 " + esc(fmtPrice(ms.close[idx])) +
        "<br>MA20 " + esc(isNum(ms.ma20[idx]) ? fmtPrice(ms.ma20[idx]) : "—") +
        "<br>MA60 " + esc(isNum(ms.ma60[idx]) ? fmtPrice(ms.ma60[idx]) : "—");
      tip.hidden = false;
      var stageRect = stage.getBoundingClientRect();
      var left = (cx / C.W) * rect.width + 12;
      if (left + 190 > stageRect.width) left = (cx / C.W) * rect.width - 196;
      tip.style.left = Math.max(6, left) + "px";
      tip.style.top = "14px";
    });
    overlay.addEventListener("pointerleave", hideTip);
  }

  function renderIndustry(day) {
    var stats = ((DATA.industry || {})[state.activeDate] || []).slice();
    var metrics = (DATA.metrics || {})[state.activeDate] || {};
    var horizon = state.industryHorizon;
    stats.sort(function (a, b) {
      var av = a[horizon], bv = b[horizon];
      if (av === null || av === undefined) return 1;
      if (bv === null || bv === undefined) return -1;
      return bv - av;
    });
    var maxAbs = 0.0001;
    stats.forEach(function (s) { if (isNum(s[horizon])) maxAbs = Math.max(maxAbs, Math.abs(s[horizon])); });
    var bars = stats.map(function (s) {
      var v = s[horizon];
      var width = isNum(v) ? Math.min(100, Math.abs(v) / maxAbs * 100) : 0;
      return '<button type="button" class="ind-row" data-industry-group="' + esc(s.group) + '" aria-pressed="' +
        (state.industryGroup === s.group ? "true" : "false") + '">' +
        '<span class="ind-name">' + esc(s.group) + "</span>" +
        '<span class="ind-track"><span class="ind-fill' + (isNum(v) && v < 0 ? " neg" : "") +
          '" style="display:block;width:' + width.toFixed(1) + '%"></span></span>' +
        '<span class="ind-value">' + esc(fmtPct(v)) + "</span>" +
        '<span class="ind-count">' + esc(s.count) + " 檔</span></button>";
    }).join("");
    var tableRows = stats.map(function (s) {
      return "<tr><td>" + term("industry", s.group) + "</td>" +
        '<td class="num">' + esc(s.count) + "</td>" +
        '<td class="num">' + esc(fmtPct(s.r20)) + "</td>" +
        '<td class="num">' + esc(fmtPct(s.r60)) + "</td>" +
        '<td class="num">' + (isNum(s.above_ma20_pct) ? (s.above_ma20_pct * 100).toFixed(0) + "%" : "資料不足") + "</td>" +
        '<td><button type="button" class="detail-link" data-industry-group="' + esc(s.group) + '">看組內個股</button></td></tr>';
    }).join("");
    var groupDetail = "";
    if (state.industryGroup) {
      var members = (DATA.universe || []).filter(function (row) { return row.group === state.industryGroup; });
      var dayByCode = {};
      dayStocks(day).forEach(function (s) { dayByCode[s.code] = s; });
      var memberRows = members.map(function (row) {
        var m = metrics[row.code] || {};
        var stock = dayByCode[row.code];
        return '<tr><td><button type="button" class="stock-open" data-open-stock="' + esc(row.code) + '">' +
          esc(row.code) + '<span class="stock-name">' + esc(row.name || stockName(row.code)) + "</span></button></td>" +
          '<td class="num">' + esc(fmtPct(m.r20)) + '</td><td class="num">' + esc(fmtPct(m.r60)) + "</td>" +
          "<td>" + (m.above_ma20 === null || m.above_ma20 === undefined ? "資料不足" : (m.above_ma20 ? "是" : "否")) + "</td>" +
          "<td>" + (stock ? badge(stock.price.rating) : "—") + "</td>" +
          '<td><button type="button" class="detail-link" data-open-stock="' + esc(row.code) + '">查看詳情 ›</button></td></tr>';
      }).join("");
      groupDetail = '<h3 style="margin-top:18px">' + esc(state.industryGroup) + " 組內個股（" + members.length + " 檔）</h3>" +
        '<div class="table-wrap"><table class="stock-table"><thead><tr><th>代號／公司</th><th class="num">20 日報酬</th>' +
        '<th class="num">60 日報酬</th><th>站上 MA20</th><th>股價壓力</th><th>詳情</th></tr></thead><tbody>' +
        (memberRows || '<tr><td colspan="6" class="empty-note">此產業沒有可列出的個股。</td></tr>') + "</tbody></table></div>";
    } else {
      groupDetail = '<p class="empty-note">點上方產業列或表格的「看組內個股」，可展開該產業的個股報酬與壓力。</p>';
    }
    var html =
      '<section class="panel" aria-label="產業觀察">' +
        '<div class="section-head"><div><p class="section-kicker">第 2 分頁・產業觀察</p>' +
          "<h2>產業動能移轉場（收盤觀察）</h2></div>" +
          '<p class="section-note">依觀察池的產業分類，比較 20／60 日報酬中位數與站上 MA20 比例。這不是 AntiGravity 的動能模型。</p></div>' +
        '<div class="info-strip"><p>本版只使用已驗證的收盤與成交金額；法人籌碼、估值與資金流向尚未接入，因此不計算產業「動能分數」或建議配置。</p></div>' +
        '<div class="chart-controls" role="group" aria-label="產業報酬期間">' +
          '<button type="button" class="range-button" data-industry-horizon="r20" aria-pressed="' + (horizon === "r20" ? "true" : "false") + '">20 日報酬</button>' +
          '<button type="button" class="range-button" data-industry-horizon="r60" aria-pressed="' + (horizon === "r60" ? "true" : "false") + '">60 日報酬</button>' +
          info("industry", "產業觀察") + "</div>" +
        '<div class="industry-bars" role="group" aria-label="產業中位數報酬排序">' +
          (bars || '<p class="empty-note">此快照沒有產業資料。</p>') + "</div>" +
        '<p class="fineprint">長條為各產業股票報酬的中位數，正值向右、負值向左；排序依目前選定的期間。' +
          term("r20", "20 日報酬") + term("r60", "60 日報酬") + term("breadth", "站上均線比例") + "</p>" +
        '<div class="table-wrap"><table class="stock-table"><thead><tr><th>產業</th><th class="num">檔數</th>' +
          '<th class="num">20 日中位數</th><th class="num">60 日中位數</th><th class="num">站上 MA20 比例</th><th>組內個股</th></tr></thead><tbody>' +
          (tableRows || '<tr><td colspan="6" class="empty-note">此快照沒有產業資料。</td></tr>') + "</tbody></table></div>" +
        groupDetail +
        '<p class="fineprint">產業別取自 <code>config/watchlist.csv</code> 的 group 欄位；中位數可避免單一權值股扭曲整組表現，資料不足時留「資料不足」。</p>' +
      "</section>";
    $("industry-panel").innerHTML = html;
  }

  function renderSelection(day) {
    var groups = ["全部"];
    (DATA.universe || []).forEach(function (row) {
      if (row.group && groups.indexOf(row.group) < 0) groups.push(row.group);
    });
    var groupOptions = groups.map(function (g) {
      return '<option value="' + esc(g) + '">' + esc(g === "全部" ? "全部產業" : g) + "</option>";
    }).join("");
    var total = (DATA.universe || []).length;
    var html =
      '<section class="panel" aria-label="實驗室配置試算">' +
        '<div class="section-head"><div><p class="section-kicker">第 3 分頁・雙層選股與建議配置</p>' +
          "<h2>我的實驗室與觀察清單</h2></div>" +
          '<p class="section-note">先用左側實驗資金看市場上限對應多少金額，再用 ☆ 維護自選股。個股配置與零股張數尚未放行。</p></div>' +
        '<h3 style="margin:0 0 4px;font-size:1rem">我的實驗室配置試算（' + esc(day.date) + "）</h3>" +
        '<div class="lab-lines" id="selection-lab">' + labHtml(day) + "</div>" +
        '<p class="fineprint">市場股票部位上限 ' + esc(day.market.target_label) +
          "；金額僅為算術結果，不是下單建議。可在左側「我的實驗室」改實驗資金。</p>" +
      "</section>" +
      '<section class="panel" aria-label="觀察清單">' +
        '<div class="section-head"><div><p class="section-kicker">觀察清單</p><h2>我追蹤的公司</h2></div>' +
          '<p class="section-note">按 ☆ 加入或移出「我的自選」；點代號或「查看詳情」會切到第 4 分頁。清單依代號排序，不是預期報酬排名。</p></div>' +
        '<div class="selection-controls" role="group" aria-label="清單篩選">' +
          '<button type="button" class="scope-button" data-scope="mine" aria-pressed="' + (state.scope === "mine" ? "true" : "false") + '">我的自選（' + state.myWatchlist.length + "）</button>" +
          '<button type="button" class="scope-button" data-scope="all" aria-pressed="' + (state.scope === "all" ? "true" : "false") + '">全部觀察池（' + total + "）</button>" +
          '<label class="sr-only" for="group-filter">產業篩選</label>' +
          '<select id="group-filter">' + groupOptions + "</select>" +
          '<div class="search-box"><label class="sr-only" for="search-input">搜尋股票代號或公司名稱</label>' +
          '<input id="search-input" type="search" placeholder="搜尋代號或公司，例如 2330" autocomplete="off">' +
          '<button type="button" class="search-clear" id="search-clear" aria-label="清除搜尋" hidden>✕</button></div>' +
        "</div>" +
        '<p class="fineprint">預設自選來源：<code>' + esc((DATA.watchlist && DATA.watchlist.source) || "內建預設") +
          "</code>。在瀏覽器改 ☆ 後可按左側「匯出 watchlist.csv」下載，取代 <code>config/watchlist.csv</code> 再重跑 <code>observe --watchlist config/watchlist.csv</code> 即成為新的預設。</p>" +
        '<div class="table-wrap" id="selection-table-wrap"></div>' +
        '<p class="fineprint" id="search-count"></p>' +
        '<p class="fineprint">股價情境：台股 −3%、費半 −5%，用盤前已知的近 60 個台股交易日估計兩項敏感度。' +
          term("pressure", "股價／流動性壓力") + "分項是控制另一指數後的歷史關聯；" +
          term("evidence", "人工覆核證據") + "逾期時列未知。" + term("watchlist", "自選股清單") +
          "只是你關心的名單，不會改變市場上限。</p>" +
      "</section>";
    $("selection-panel").innerHTML = html;
    var gf = $("group-filter"); if (gf) gf.value = state.groupFilter;
    var si = $("search-input"); if (si) si.value = state.search;
    renderSelectionTable(day);
  }

  function syncSelectionControls() {
    var day = currentDay();
    var mineInDay = dayStocks(day).filter(function (s) { return inWatchlist(s.code); }).length;
    Array.prototype.forEach.call(document.querySelectorAll("[data-scope]"), function (btn) {
      var scope = btn.getAttribute("data-scope");
      btn.setAttribute("aria-pressed", scope === state.scope ? "true" : "false");
      if (scope === "mine") btn.textContent = "我的自選（" + mineInDay + "）";
    });
    var gf = $("group-filter"); if (gf && gf.value !== state.groupFilter) gf.value = state.groupFilter;
    var clear = $("search-clear"); if (clear) clear.hidden = !state.search;
  }

  function renderSelectionTable(day) {
    var wrap = $("selection-table-wrap");
    if (!wrap) return;
    var stocks = filteredStocks(day);
    var metrics = (DATA.metrics || {})[state.activeDate] || {};
    var rows = stocks.map(function (stock) {
      var code = stock.code, row = stockInfo(code), m = metrics[code] || {};
      var watched = inWatchlist(code);
      var ev = evidenceSummary(stock);
      return '<tr data-row-code="' + esc(code) + '"' + (code === state.activeStock ? ' class="is-active"' : "") + ">" +
        '<td><button type="button" class="star-button" data-toggle-watch="' + esc(code) + '" aria-pressed="' +
          (watched ? "true" : "false") + '" aria-label="' + esc((watched ? "移出" : "加入") + "我的自選：" + code + " " + stockName(code)) +
          '" title="' + esc(watched ? "移出我的自選" : "加入我的自選") + '">' + (watched ? "★" : "☆") + "</button></td>" +
        '<td><button type="button" class="stock-open" data-open-stock="' + esc(code) + '">' + esc(code) +
          '<span class="stock-name">' + esc(stockName(code)) + "</span></button></td>" +
        "<td>" + esc((row && row.group) || "未分類") + "</td>" +
        "<td>" + badge(stock.price.rating) + "</td>" +
        '<td class="num">' + esc(fmtPct(m.r20)) + "</td>" +
        '<td class="num">' + esc(fmtPct(m.r60)) + "</td>" +
        '<td class="num">' + esc(fmtRatio(stock.price.liquidity_ratio)) + "</td>" +
        "<td>" + badge(ev.text, ev.tone) + "</td>" +
        '<td><button type="button" class="detail-link" data-open-stock="' + esc(code) + '">查看詳情 ›</button></td></tr>';
    }).join("");
    var dayAll = dayStocks(day);
    var totalStocks = dayAll.length;
    var mineInDay = dayAll.filter(function (s) { return inWatchlist(s.code); }).length;
    var emptyText = totalStocks
      ? (state.scope === "mine" && !state.search && state.groupFilter === "全部" && !mineInDay
          ? "我的自選目前是 0 檔。切到「全部觀察池」按 ☆ 加入，或按左側「恢復預設自選」。"
          : "找不到符合條件的股票。可清除搜尋、改選產業或切到「全部觀察池」。")
      : "此快照沒有個股觀察資料";
    wrap.innerHTML = '<table class="stock-table"><thead><tr><th>自選</th><th>代號／公司</th><th>產業</th>' +
      '<th>股價／流動性壓力 ' + info("pressure", "股價／流動性壓力") + "</th>" +
      '<th class="num">20 日報酬 ' + info("r20", "20 日報酬") + "</th>" +
      '<th class="num">60 日報酬 ' + info("r60", "60 日報酬") + "</th>" +
      '<th class="num">成交金額比 ' + info("liquidity", "成交金額比") + "</th>" +
      "<th>證據 " + info("evidence", "人工覆核證據") + "</th><th>詳情</th></tr></thead><tbody>" +
      (rows || '<tr><td colspan="9" class="empty-note">' + esc(emptyText) + "</td></tr>") + "</tbody></table>";
    var count = $("search-count");
    if (count) {
      var denominator = state.scope === "mine" ? mineInDay : totalStocks;
      count.textContent = "顯示 " + stocks.length + " / " + denominator + " 檔（" +
        (state.scope === "mine" ? "我的自選" : "全部觀察池") + "；我的自選共 " + state.myWatchlist.length + " 檔）";
    }
    syncSelectionControls();
  }

  function csvCell(value) {
    var s = String(value === null || value === undefined ? "" : value);
    if (/[",\n]/.test(s)) return '"' + s.replace(/"/g, '""') + '"';
    return s;
  }
  function buildWatchlistCsv() {
    var lines = ["code,name,group,segment,my_watchlist"];
    (DATA.universe || []).forEach(function (row) {
      lines.push([row.code, row.name || "", row.group || "", row.segment || "", inWatchlist(row.code) ? "1" : "0"].map(csvCell).join(","));
    });
    return lines.join("\n") + "\n";
  }
  function exportWatchlist() {
    var csv = buildWatchlistCsv();
    try {
      var blob = new Blob([csv], { type: "text/csv;charset=utf-8" });
      var url = URL.createObjectURL(blob);
      var a = document.createElement("a");
      a.href = url;
      a.download = "watchlist.csv";
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      window.setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
      announce("已匯出 watchlist.csv（我的自選 " + state.myWatchlist.length + " 檔）");
    } catch (err) {
      announce("此瀏覽器不允許下載檔案，請改用文字編輯器修改 config/watchlist.csv");
    }
  }
  function resetWatchlist() {
    state.myWatchlist = (((DATA.watchlist && DATA.watchlist.default) || []).slice()).sort();
    saveWatchlist();
    var day = currentDay();
    renderTopMeta();
    renderSidebar(day);
    renderSelectionTable(day);
    announce("已恢復預設自選 " + state.myWatchlist.length + " 檔");
  }
  function toggleWatch(code) {
    var idx = state.myWatchlist.indexOf(code);
    var added = idx < 0;
    if (added) state.myWatchlist.push(code); else state.myWatchlist.splice(idx, 1);
    state.myWatchlist.sort();
    saveWatchlist();
    var day = currentDay();
    renderTopMeta();
    renderSidebar(day);
    renderSelectionTable(day);
    var star = document.querySelector('[data-toggle-watch="' + code + '"]');
    if (star) star.focus();
    announce((added ? "已加入" : "已移出") + "我的自選：" + code + " " + stockName(code) + "，目前 " + state.myWatchlist.length + " 檔");
  }
// __SCRIPT_CHUNK_2_END__
"""

SCRIPT += r"""
  function renderXray(day) {
    var panel = $("xray-panel");
    if (!panel) return;
    var stocks = dayStocks(day);
    if (!stocks.length) {
      panel.innerHTML = '<section class="panel"><p class="empty-note">此快照沒有個股觀察資料。</p></section>';
      return;
    }
    ensureActiveStock(day);
    var options = stocks.map(function (s) {
      return '<option value="' + esc(s.code) + '">' + esc(s.code + " " + stockName(s.code)) + "</option>";
    }).join("");
    var index = stocks.findIndex(function (item) { return item.code === state.activeStock; });
    if (index < 0) index = 0;
    var stock = stocks[index];
    state.activeStock = stock.code;
    var html =
      '<section class="panel" aria-label="個股深度透視">' +
        '<div class="section-head"><div><p class="section-kicker">第 4 分頁・個股深度透視 (X-Ray)</p>' +
          "<h2>個股深度透視</h2></div>" +
          '<p class="section-note">挑一檔公司，看收盤走勢、壓力來源、人工證據與價格修復。K 線、公允價值帶與營收年增率尚未接入，卡片會如實標示。</p></div>' +
        '<div class="detail-toolbar">' +
          '<label class="sr-only" for="xray-stock-select">選擇個股</label>' +
          '<select id="xray-stock-select">' + options + "</select>" +
          '<button type="button" class="icon-button" id="xray-prev"' + (index <= 0 ? " disabled" : "") + ">← 上一檔</button>" +
          '<button type="button" class="icon-button" id="xray-next"' + (index >= stocks.length - 1 ? " disabled" : "") + ">下一檔 →</button>" +
          '<span class="muted" style="font-size:.82rem">第 ' + (index + 1) + " / " + stocks.length + " 檔</span>" +
        "</div>" +
        '<div id="xray-detail"></div>' +
      "</section>";
    panel.innerHTML = html;
    var sel = $("xray-stock-select");
    if (sel) sel.value = state.activeStock;
    renderStockDetail(stock, day, index, stocks.length);
  }

  function renderStockDetail(stock, day, index, total) {
    var holder = $("xray-detail");
    if (!holder || !stock) return;
    var code = stock.code;
    var price = stock.price;
    var axes = stock.evidence.axes || [];
    var staleCount = 0, itemCount = 0;
    axes.forEach(function (axis) {
      (axis.items || []).forEach(function (item) { itemCount += 1; if (item.stale) staleCount += 1; });
    });
    var evidenceStatus = itemCount === 0 ? "無覆核紀錄" : (staleCount > 0 ? staleCount + " 項逾期" : "全部在期限內");
    var evidenceTone = itemCount === 0 || staleCount > 0 ? "unknown" : "normal";

    var html = '<div class="detail-top"><div>' +
      '<div class="detail-identity"><h3 id="stock-detail-title">' + esc(code) + " " + esc(stockName(code)) + "</h3>" +
        badge("股價／流動性壓力：" + price.rating) + "</div>" +
      '<p class="muted" style="margin:4px 0">行情截止：' + esc(price.cutoff_label) +
        "・決策日 " + esc(day.date) + "・市場股票部位上限 " + esc(day.market.target_label) +
        "・第 " + (index + 1) + " / " + total + " 檔</p>" +
      "</div></div>" +
      '<div class="info-strip"><p><strong>本版圖表與卡片界線：</strong>收盤折線、均線、成交金額、壓力拆解與人工證據已接入；' +
        "K 線（無開高低）、布林通道、公允價值帶、月營收年增率、RSI／MACD 尚未接入，不畫示意圖也不填入估計值。</p></div>" +
      '<div class="reason-box"><p><strong>先看結論：</strong>' + esc(day.market.decision_summary) +
        "。本檔壓力等級為「" + esc(price.rating) + "」，這是固定情境的敏感度試算，不是明天跌幅預測，也不是買賣建議。</p></div>" +
      '<div class="metric-grid">' +
        '<div class="metric"><span class="metric-label">' + term("pressure", "固定情境變動") + "</span>" +
          "<strong>" + esc(fmtPct(price.shock_return)) + "</strong><small>台股 " + esc(fmtPct(price.market_impact)) +
          "・費半 " + esc(fmtPct(price.sox_impact)) + "</small></div>" +
        '<div class="metric"><span class="metric-label">' + term("relative", "近 20 日相對台股表現") + "</span>" +
          "<strong>" + esc(fmtPct(price.relative_return_20d)) + "</strong><small>盤前已知的最近 20 個台股交易日</small></div>" +
        '<div class="metric"><span class="metric-label">' + term("liquidity", "成交金額比") + "</span>" +
          "<strong>" + esc(fmtRatio(price.liquidity_ratio)) + "</strong><small>近 5 日成交額中位數 " + esc(fmtMoney(price.turnover_5d)) + "</small></div>" +
        '<div class="metric"><span class="metric-label">' + term("stale", "證據時效") + "</span>" +
          "<strong>" + badge(evidenceStatus, evidenceTone) + "</strong><small>逾期項目會退出目前判斷，原評等仍保留在下方</small></div>" +
      "</div>" +
      "<h3>C・收盤走勢與均線</h3>" +
      '<div class="chart-controls" role="group" aria-label="圖表期間">' +
        ["1M", "3M", "6M", "1Y", "ALL"].map(function (key) {
          var label = { "1M": "1 個月", "3M": "3 個月", "6M": "6 個月", "1Y": "1 年", "ALL": "全部" }[key];
          return '<button type="button" class="range-button" data-range="' + key + '" aria-pressed="' +
            (state.chartRange === key ? "true" : "false") + '">' + label + "</button>";
        }).join("") +
        '<label class="check-label"><input type="checkbox" id="toggle-ma5"' + (state.showMA5 ? " checked" : "") + "> 顯示 MA5</label>" +
        info("chart", "互動走勢圖") +
      "</div>" +
      '<div id="chart-wrap"></div>' +
      "<h3>D・為什麼是這個壓力等級</h3>" +
      '<p class="fineprint">' + esc(price.method_note) + "</p>";

    if (!isNum(price.shock_return) || !isNum(price.market_impact) || !isNum(price.sox_impact)) {
      html += '<p class="empty-note">有效配對不足或估計不穩定，無法拆解壓力；不把缺少的分項當成 0。</p>';
    } else {
      var maxAbs = Math.max(Math.abs(price.shock_return), Math.abs(price.market_impact), Math.abs(price.sox_impact), 0.0001);
      function bar(label, value, cls) {
        var width = Math.min(100, Math.abs(value) / maxAbs * 100);
        return '<div class="why-row"><span>' + esc(label) + '</span><div class="why-track"><div class="why-fill ' + cls +
          '" style="width:' + width.toFixed(1) + '%"></div></div><span class="num">' + esc(fmtPct(value)) + "</span></div>";
      }
      html += '<div class="why-bars" role="img" aria-label="壓力來源拆解：總情境變動 ' + esc(fmtPct(price.shock_return)) +
        "，台股情境影響 " + esc(fmtPct(price.market_impact)) + "，費半情境影響 " + esc(fmtPct(price.sox_impact)) + '">' +
        bar("總情境變動", price.shock_return, "") +
        bar("台股情境影響", price.market_impact, "market") +
        bar("費半情境影響", price.sox_impact, "sox") + "</div>" +
        '<div class="formula-box"><strong>公式：</strong>情境變動 = 台股情境影響 + 費半情境影響 = ' +
          esc(fmtPct(price.market_impact)) + " + " + esc(fmtPct(price.sox_impact)) + " = <strong>" +
          esc(fmtPct(price.shock_return)) + "</strong>。<br>" +
          "台股情境假設 −3%、費半情境假設 −5%；有效配對 " + esc(price.pairs) + " 筆（少於 40 筆不估計）。<br>" +
          "等級規則：總變動 ≤ −5% 為高、≤ −2% 為中、其餘為低；若成交金額比 &lt; 0.60，等級再升一級。<br>" +
          "本檔成交金額比 " + esc(fmtRatio(price.liquidity_ratio)) +
          (isNum(price.liquidity_ratio) && price.liquidity_ratio < 0.60
            ? "，<strong>低於 0.60，已觸發流動性升級</strong>。" : "，未觸發流動性升級。") +
        "</div>";
    }

    html += "<h3>E・公司證據（人工覆核）</h3>" +
      '<p class="fineprint">' + term("evidence", "人工覆核證據") + "只採用決策日前已公告的項目；" +
      term("stale", "證據逾期") + "時退出目前判斷，原評等仍顯示在卡片中。</p>" +
      '<div class="axis-grid">';
    if (!axes.length) {
      html += '<p class="empty-note">沒有提供公司證據。</p>';
    }
    axes.forEach(function (axis) {
      html += '<div class="axis-block"><h4>' + esc(axis.axis) + "</h4>";
      if (axis.missing || !(axis.items || []).length) {
        html += '<p class="muted">沒有在決策前可用的覆核紀錄。</p>';
      } else {
        axis.items.forEach(function (item) {
          var meta = "公告 " + esc(item.published_on) + "・距決策 " + esc(item.age_days) + " 天（期限 " +
            esc(item.expires_after_days) + " 天）" + (item.stale ? "・原評等：" + esc(item.reviewed_rating) : "");
          html += '<article class="evidence-item"><div class="evidence-head"><strong>' + esc(item.factor) + "</strong>" +
            badge(item.rating, item.stale ? "unknown" : undefined) + "</div><p>" + esc(item.note) + "</p>" +
            '<div class="evidence-meta">' + meta + '・<a href="' + esc(item.source) +
            '" target="_blank" rel="noopener noreferrer">查看來源文件</a></div></article>';
        });
      }
      html += "</div>";
    });
    html += "</div>";

    if (stock.recovery) {
      var r = stock.recovery;
      html += '<h3>F・價格修復觀察</h3><div class="metric-grid">' +
        '<div class="metric"><span class="metric-label">至前收累計</span><strong>' + esc(fmtPct(r.stress_return)) + "</strong></div>" +
        '<div class="metric"><span class="metric-label">最低點相對起點</span><strong>' + esc(fmtPct(r.worst_from_start)) + "</strong></div>" +
        '<div class="metric"><span class="metric-label">從低點反彈</span><strong>' + esc(fmtPct(r.rebound)) + "</strong></div>" +
        '<div class="metric"><span class="metric-label">同期相對台股</span><strong>' + esc(fmtPct(r.relative_return)) + "</strong></div>" +
        '</div><p class="fineprint">' + term("recovery", "價格修復觀察") +
        "：價格反彈只代表價格修復，不是復倉訊號；跌後買價與復倉排序仍須另行重估。</p>";
    }

    html += "<h3>G・資料截止與限制</h3>" +
      '<p class="fineprint">個股行情截止：' + esc(price.cutoff_label) + "；決策日 " + esc(day.date) +
      "。本頁只重播既有快照，不自動更新、不寫入前瞻帳本或個人帳戶。所有數字與卡片沿用展示包；走勢圖僅使用截止日（含）以前的收盤與成交金額。</p>";
    holder.innerHTML = html;
    try { renderChart(code); } catch (err) {
      var chartWrap = $("chart-wrap");
      if (chartWrap) chartWrap.innerHTML = '<p class="empty-note">圖表暫時無法顯示，上方文字卡仍可使用。</p>';
    }
  }

  function chartRangeData(series, rangeKey) {
    var n = RANGES[rangeKey];
    var len = series.days.length;
    var start = n === null ? 0 : Math.max(0, len - n);
    return { start: start, end: len, count: len - start };
  }

  function renderChart(code) {
    var wrap = $("chart-wrap");
    if (!wrap) return;
    var day = currentDay();
    var stock = currentStock();
    var dateSeries = DATA.series[state.activeDate] || {};
    var series = (dateSeries.stocks || {})[code];
    if (!series || !series.days || series.days.length < 2) {
      wrap.innerHTML = '<p class="empty-note">此快照在此日期前沒有足夠的收盤序列，暫無法畫圖；上方文字卡仍可使用。</p>';
      return;
    }
    var range = chartRangeData(series, state.chartRange);
    var start = range.start, end = range.end, count = range.count;
    if (count < 2) {
      wrap.innerHTML = '<p class="empty-note">此區間少於 2 個交易日，請改選較長期間。</p>';
      return;
    }
    var values = [];
    for (var i = start; i < end; i++) values.push(series.close[i]);
    [series.ma20, series.ma60].forEach(function (arr) {
      for (var j = start; j < end; j++) if (isNum(arr[j])) values.push(arr[j]);
    });
    if (state.showMA5) {
      for (var k = start; k < end; k++) if (isNum(series.ma5[k])) values.push(series.ma5[k]);
    }
    var minV = Math.min.apply(null, values), maxV = Math.max.apply(null, values);
    if (minV === maxV) { minV -= 1; maxV += 1; }
    var pad = (maxV - minV) * 0.06;
    minV -= pad; maxV += pad;
    var C = CHART;
    var PW = C.W - C.PL - C.PR;
    var xOf = function (idx) {
      return count === 1 ? C.PL + PW / 2 : C.PL + (idx - start) / (count - 1) * PW;
    };
    var yOf = function (v) {
      return C.PT + (maxV - v) / (maxV - minV) * (C.PB - C.PT);
    };
    var svg = "";
    for (var g = 0; g < 4; g++) {
      var gv = maxV - g * (maxV - minV) / 3;
      var gy = yOf(gv);
      svg += '<line x1="' + C.PL + '" y1="' + gy.toFixed(1) + '" x2="' + (C.W - C.PR) + '" y2="' + gy.toFixed(1) + '" stroke="#e8e1d4" stroke-width="1"/>';
      svg += '<text x="' + (C.PL - 7) + '" y="' + (gy + 4).toFixed(1) + '" text-anchor="end" font-size="11" fill="#5e6a70">' + gv.toFixed(1) + "</text>";
    }
    var ticks = [];
    [0, 0.25, 0.5, 0.75, 1].forEach(function (f) {
      var idx = start + Math.round(f * (count - 1));
      if (ticks.indexOf(idx) < 0) ticks.push(idx);
    });
    ticks.forEach(function (idx) {
      svg += '<text x="' + xOf(idx).toFixed(1) + '" y="' + (C.PB + 17) + '" text-anchor="middle" font-size="11" fill="#5e6a70">' + esc(series.days[idx].slice(5)) + "</text>";
    });
    var stressEntry = day.recovery && day.recovery.active ? day.recovery.stress_entry : null;
    if (stressEntry) {
      var sIdx = series.days.indexOf(stressEntry);
      if (sIdx >= start && sIdx < end) {
        var sx = xOf(sIdx);
        svg += '<line x1="' + sx.toFixed(1) + '" y1="' + C.PT + '" x2="' + sx.toFixed(1) + '" y2="' + C.VB + '" stroke="#1c5d86" stroke-width="1.4" stroke-dasharray="4 4"/>';
        svg += '<text x="' + (sx + 4).toFixed(1) + '" y="' + (C.PT + 10) + '" font-size="10.5" fill="#1c5d86">風險事件起日</text>';
      }
    }
    var ma60Path = linePath(series.ma60, start, end, xOf, yOf);
    var ma20Path = linePath(series.ma20, start, end, xOf, yOf);
    var ma5Path = linePath(series.ma5, start, end, xOf, yOf);
    var closePath = linePath(series.close, start, end, xOf, yOf);
    if (state.showMA5 && ma5Path) svg += '<path d="' + ma5Path + '" fill="none" stroke="#2f7f78" stroke-width="1.4" stroke-dasharray="4 3"/>';
    if (ma60Path) svg += '<path d="' + ma60Path + '" fill="none" stroke="#1c5d86" stroke-width="1.7"/>';
    if (ma20Path) svg += '<path d="' + ma20Path + '" fill="none" stroke="#c07a1a" stroke-width="1.7"/>';
    svg += '<path d="' + closePath + '" fill="none" stroke="#1f2a30" stroke-width="2.1"/>';
    svg += '<text x="' + C.PL + '" y="' + (C.VT - 8) + '" font-size="11" fill="#5e6a70">成交金額（新台幣）</text>';
    var maxTurn = 0;
    for (var t = start; t < end; t++) if (isNum(series.turnover[t]) && series.turnover[t] > maxTurn) maxTurn = series.turnover[t];
    if (maxTurn <= 0) maxTurn = 1;
    var barW = Math.max(1.4, Math.min(9, PW / Math.max(count, 1) * 0.72));
    for (var b = start; b < end; b++) {
      var tv = series.turnover[b];
      if (!isNum(tv)) continue;
      var bh = tv / maxTurn * (C.VB - C.VT);
      svg += '<rect x="' + (xOf(b) - barW / 2).toFixed(1) + '" y="' + (C.VB - bh).toFixed(1) + '" width="' + barW.toFixed(1) +
        '" height="' + Math.max(0, bh).toFixed(1) + '" fill="#2f7f78" opacity="0.5"/>';
    }
    svg += '<line x1="' + C.PL + '" y1="' + C.VB + '" x2="' + (C.W - C.PR) + '" y2="' + C.VB + '" stroke="#cfc6b4" stroke-width="1"/>';
    svg += '<line id="chart-crosshair" x1="0" y1="' + C.PT + '" x2="0" y2="' + C.VB + '" stroke="#1f2a30" stroke-width="1" stroke-dasharray="3 3" hidden/>';
    svg += '<rect class="chart-overlay" x="' + C.PL + '" y="' + C.PT + '" width="' + PW + '" height="' + (C.VB - C.PT) + '" fill="transparent" style="cursor:crosshair"/>';
    var svgHtml = '<svg viewBox="0 0 ' + C.W + " " + C.H + '" role="img" aria-label="' +
      esc(code + " " + stockName(code) + " 收盤價與均線、成交金額走勢圖") + '">' + svg + "</svg>";
    var firstClose = series.close[start], lastClose = series.close[end - 1];
    var change = firstClose > 0 ? lastClose / firstClose - 1 : null;
    function lastNum(arr) {
      for (var z = end - 1; z >= 0; z--) if (isNum(arr[z])) return arr[z];
      return null;
    }
    var summary = "顯示 " + series.days[start] + " 至 " + series.days[end - 1] + "，共 " + count +
      " 個交易日；收盤由 " + fmtPrice(firstClose) + " 到 " + fmtPrice(lastClose) +
      "（" + fmtPct(change) + "）。最新 MA20 " + fmtPrice(lastNum(series.ma20)) +
      "、MA60 " + fmtPrice(lastNum(series.ma60)) + "。";
    var tableRows = "";
    for (var r = start; r < end; r++) {
      tableRows += "<tr><td>" + esc(series.days[r]) + '</td><td class="num">' + esc(fmtPrice(series.close[r])) +
        '</td><td class="num">' + (isNum(series.ma5[r]) ? esc(fmtPrice(series.ma5[r])) : "—") +
        '</td><td class="num">' + (isNum(series.ma20[r]) ? esc(fmtPrice(series.ma20[r])) : "—") +
        '</td><td class="num">' + (isNum(series.ma60[r]) ? esc(fmtPrice(series.ma60[r])) : "—") +
        '</td><td class="num">' + (isNum(series.turnover[r]) ? esc(fmtMoney(series.turnover[r])) : "—") + "</td></tr>";
    }
    wrap.innerHTML =
      '<div class="chart-stage" id="chart-stage">' + svgHtml + '<div class="chart-tooltip" id="chart-tooltip" hidden></div></div>' +
      '<div class="chart-legend">' +
        '<span class="legend-item"><span class="legend-swatch" style="background:#1f2a30"></span>收盤價</span>' +
        '<span class="legend-item"><span class="legend-swatch" style="background:#c07a1a"></span>MA20 月線</span>' +
        '<span class="legend-item"><span class="legend-swatch" style="background:#1c5d86"></span>MA60 季線</span>' +
        (state.showMA5 ? '<span class="legend-item"><span class="legend-swatch" style="background:#2f7f78"></span>MA5 週線</span>' : "") +
        '<span class="legend-item">下方柱狀為成交金額</span>' +
      "</div>" +
      '<p class="chart-summary" id="chart-summary">' + esc(summary) + "</p>" +
      '<p class="fineprint">圖表只畫到 ' + esc(dateSeries.cutoff || stock.price.cutoff_label) +
        "；本快照只有收盤與成交金額，沒有完整開高低與成交股數，因此是收盤折線圖，不是 K 線圖。" +
        " 指標先在完整可用序列計算，再裁切顯示區間；切換期間不會改變任何規則或數字。</p>" +
      '<details class="chart-data"><summary>查看圖表數據表（' + count + " 個交易日）</summary>" +
        '<div class="table-wrap" style="max-height:300px;overflow:auto"><table><thead><tr><th>日期</th><th class="num">收盤</th>' +
        '<th class="num">MA5</th><th class="num">MA20</th><th class="num">MA60</th><th class="num">成交金額</th></tr></thead><tbody>' +
        tableRows + "</tbody></table></div></details>";

    var stage = $("chart-stage");
    if (!stage) return;
    var svgEl = stage.querySelector("svg");
    var overlay = stage.querySelector(".chart-overlay");
    var cross = stage.querySelector("#chart-crosshair");
    var tip = $("chart-tooltip");
    if (!svgEl || !overlay || !cross || !tip) return;
    function hideTip() { tip.hidden = true; cross.setAttribute("hidden", ""); }
    overlay.addEventListener("pointermove", function (event) {
      var rect = svgEl.getBoundingClientRect();
      var px = (event.clientX - rect.left) / rect.width * C.W;
      var ratio = (px - C.PL) / PW;
      var idx = start + Math.round(Math.max(0, Math.min(1, ratio)) * (count - 1));
      var cx = xOf(idx);
      cross.setAttribute("x1", cx.toFixed(1));
      cross.setAttribute("x2", cx.toFixed(1));
      cross.removeAttribute("hidden");
      tip.innerHTML =
        "<strong>" + esc(series.days[idx]) + "</strong><br>收盤 " + esc(fmtPrice(series.close[idx])) +
        "<br>MA5 " + esc(isNum(series.ma5[idx]) ? fmtPrice(series.ma5[idx]) : "—") +
        "・MA20 " + esc(isNum(series.ma20[idx]) ? fmtPrice(series.ma20[idx]) : "—") +
        "<br>MA60 " + esc(isNum(series.ma60[idx]) ? fmtPrice(series.ma60[idx]) : "—") +
        "<br>成交金額 " + esc(isNum(series.turnover[idx]) ? fmtMoney(series.turnover[idx]) : "—");
      tip.hidden = false;
      var stageRect = stage.getBoundingClientRect();
      var left = (cx / C.W) * rect.width + 12;
      if (left + 190 > stageRect.width) left = (cx / C.W) * rect.width - 196;
      tip.style.left = Math.max(6, left) + "px";
      tip.style.top = "14px";
    });
    overlay.addEventListener("pointerleave", hideTip);
  }
// __SCRIPT_CHUNK_3_END__
"""

SCRIPT += r"""
  function renderVerification(day) {
    var dates = DATA.display.dates;
    var summaryRows = dates.map(function (item) {
      var counts = { "高": 0, "中": 0, "低": 0, "未知": 0 };
      (item.stocks || []).forEach(function (s) {
        var r = s.price && s.price.rating;
        if (counts[r] === undefined) counts["未知"] += 1; else counts[r] += 1;
      });
      return "<tr><td><strong>" + esc(item.date) + "</strong>" +
        (item.date === state.activeDate ? ' <span class="badge badge-normal">目前檢視</span>' : "") + "</td>" +
        "<td>" + badge(item.market.state) + "</td>" +
        '<td class="num">' + esc(item.market.target_label) + "</td>" +
        '<td class="num">' + esc(fmtPct(item.market.taiex.drawdown_60d)) + "</td>" +
        '<td class="num">' + esc(item.market.sox.fresh ? fmtPct(item.market.sox.five_day_return) : "資料不足") + "</td>" +
        "<td>" + esc(item.market.taiex.cutoff_label) + "</td>" +
        "<td>" + counts["高"] + " / " + counts["中"] + " / " + counts["低"] + " / " + counts["未知"] + "</td>" +
        '<td><button type="button" class="detail-link" data-date="' + esc(item.date) + '">切到這天</button></td></tr>';
    }).join("");
    var codes = Object.keys(DATA.names || {}).sort();
    var stockRows = codes.map(function (code) {
      var cells = dates.map(function (item) {
        var found = null;
        (item.stocks || []).forEach(function (s) { if (s.code === code) found = s; });
        return "<td>" + (found ? badge(found.price.rating) : "—") + "</td>";
      }).join("");
      return '<tr><td><strong>' + esc(code) + "</strong> " + esc(stockName(code)) + "</td>" + cells + "</tr>";
    }).join("");
    var dateHeads = dates.map(function (item) { return '<th class="num">' + esc(item.date) + "</th>"; }).join("");
    var html =
      '<section class="panel" aria-label="歷史決策案例">' +
        '<div class="section-head"><div><p class="section-kicker">第 5 分頁・歷史與印證</p>' +
          "<h2>歷史推估與即時印證中心</h2></div>" +
          '<p class="section-note">比較不同決策日的市場狀態與個股壓力，並查看資料來源、快照雜湊與本頁界線。</p></div>' +
        '<div class="info-strip"><p><strong>本版是歷史快照重播，不是回測績效。</strong>下方只整理已保存快照的規則輸出；報酬、勝率與策略比較需等回測假設更新並放行後才提供。</p></div>' +
        '<h3>歷史決策案例對照</h3>' +
        '<div class="table-wrap"><table><thead><tr><th>決策日</th><th>市場狀態</th><th class="num">股票上限</th>' +
          '<th class="num">台股距 60 日高點</th><th class="num">費半近 5 日</th><th>台股資料截止</th>' +
          '<th>個股壓力 高／中／低／未知</th><th>切換</th></tr></thead><tbody>' +
          (summaryRows || '<tr><td colspan="8" class="empty-note">沒有決策案例。</td></tr>') + "</tbody></table></div>" +
        '<details><summary>各決策日個股壓力等級（' + codes.length + " 檔）</summary>" +
          '<div class="table-wrap" style="max-height:320px;overflow:auto"><table class="source-table"><thead><tr><th>代號／公司</th>' +
          dateHeads + "</tr></thead><tbody>" + (stockRows || '<tr><td colspan="3" class="empty-note">沒有個股資料。</td></tr>') +
          "</tbody></table></div></details>" +
      "</section>" +
      '<section class="panel" aria-label="前瞻印證帳本">' +
        '<div class="section-head"><div><p class="section-kicker">前瞻印證</p><h3>前瞻帳本（本頁不讀取也不寫入）</h3></div>' +
          '<span class="badge badge-unknown">尚未接入本頁</span></div>' +
        '<p class="muted" style="margin-top:0">' + term("ledger", "前瞻帳本") +
          "由 D1 每日盤前運行在台北時間 08:30–09:00 寫入（固定規則、不覆寫），之後以 5／20／60 個交易日結算；" +
          "本頁是唯讀快照重播，不會新增、修改或假造任何帳本紀錄。</p>" +
        '<div class="formula-box">目前狀態：<strong>未讀取帳本</strong>。結算與追蹤頁面、失敗通知與排程會在後續階段接入；' +
          "既有 D1 寫入路徑為 <code>data/forward-ledger/</code>，可用 <code>stock-research daily</code> 在合法盤前時窗運行。</div>" +
        '<p class="fineprint">' + term("historical", "歷史快照重播") +
          "：這裡顯示的是過去決策當下可得的資料，不會用今天的最新資料回填。</p>" +
      "</section>" +
      '<section class="panel" id="data-status" aria-label="資料與版本">' +
        '<div class="section-head"><div><p class="section-kicker">資料與版本</p>' +
          "<h2>來源、快照與資料截止</h2></div>" +
          '<p class="section-note">本頁只讀取既有快照；開啟、切換日期、分頁或點名詞都不會同步資料或寫入帳本。</p></div>' +
        '<div id="provenance-body"></div>' +
      "</section>";
    $("verification-panel").innerHTML = html;
    renderProvenance();
  }

  function sourceTable(sources) {
    if (!sources || !sources.length) return '<p class="muted">無來源紀錄。</p>';
    var rows = "";
    sources.forEach(function (source) {
      var link = source.url
        ? '<a href="' + esc(source.url) + '" target="_blank" rel="noopener noreferrer">' + esc(source.url) + "</a>"
        : "—";
      rows += "<tr><td><code>" + esc(source.name) + '</code></td><td class="url">' + link + "</td><td>" +
        esc(source.fetched_at || "—") + '</td><td><code title="' + esc(source.sha256) + '">' +
        esc(source.sha256 ? source.sha256.slice(0, 16) + "…" : "—") + "</code></td></tr>";
    });
    return '<div class="table-wrap"><table class="source-table"><thead><tr><th>來源</th><th>網址</th><th>擷取時間</th><th>SHA-256</th></tr></thead><tbody>' +
      rows + "</tbody></table></div>";
  }

  function renderProvenance() {
    var body = $("provenance-body");
    if (!body) return;
    var p = DATA.provenance;
    var coverage = p.company_coverage || {};
    var codes = coverage.codes || {};
    var evidence = p.evidence;
    var evidenceText = evidence
      ? esc(evidence.path || "—") + "（" + evidence.records + " 筆，SHA-256 <code>" + esc(evidence.sha256) + "</code>）"
      : "未提供覆核證據檔";
    var audit = p.twse_audit || [];
    var auditMonths = [];
    audit.forEach(function (item) { if (item.month && auditMonths.indexOf(item.month) < 0) auditMonths.push(item.month); });
    auditMonths.sort();
    var auditText = auditMonths.length
      ? "證交所抽樣核對月份：" + auditMonths.join("、") + "（共 " + audit.length + " 個表×月核對）"
      : "無證交所抽樣核對紀錄";
    var coverageRows = "";
    Object.keys(codes).sort().forEach(function (code) {
      var c = codes[code];
      coverageRows += "<tr><td><strong>" + esc(code) + "</strong> " + esc(stockName(code)) + "</td><td>" + esc(c.first) +
        "</td><td>" + esc(c.last) + '</td><td class="num">' + esc(c.trades) + '</td><td class="num">' + esc(c.returns) + "</td></tr>";
    });
    var coverageTable = coverageRows
      ? '<details><summary>個股快照覆蓋（' + Object.keys(codes).length + " 檔）</summary>" +
        '<div class="table-wrap"><table class="source-table"><thead><tr><th>代號</th><th>首日</th><th>末日</th>' +
        '<th class="num">成交日</th><th class="num">可估報酬日</th></tr></thead><tbody>' + coverageRows + "</tbody></table></div></details>"
      : "";
    var limitations = (p.limitations || []).map(function (item) { return "<li>" + esc(item) + "</li>"; }).join("");
    var displayBundle = p.display_bundle_sha256
      ? "<small>來源展示包 manifest：<code>" + esc(p.display_bundle_sha256.slice(0, 16)) + "…</code></small>" : "";
    var watchSource = p.watchlist_source || (DATA.watchlist && DATA.watchlist.source) || "內建預設";
    var watchSha = p.watchlist_sha256
      ? "<small>觀察清單 SHA-256：<code>" + esc(p.watchlist_sha256.slice(0, 16)) + "…</code></small>" : "";
    var watchCounts = (DATA.watchlist && DATA.watchlist.universe_count !== undefined)
      ? "觀察池 " + DATA.watchlist.universe_count + " 檔；預設自選 " + DATA.watchlist.default_count + " 檔"
      : "";
    body.innerHTML =
      '<div class="provenance-grid">' +
        '<div><span>市場快照</span><code title="' + esc(p.market_snapshot_sha256) + '">' + esc(p.market_snapshot_sha256.slice(0, 16)) + "…</code>" +
          "<small>覆蓋 " + esc(p.market_coverage.start) + " 至 " + esc(p.market_coverage.end) + "；" + esc(auditText) + "</small></div>" +
        '<div><span>個股快照</span><code title="' + esc(p.company_snapshot_sha256 || "") + '">' +
          esc((p.company_snapshot_sha256 || "未提供").slice(0, 16)) + ((p.company_snapshot_sha256 || "").length > 16 ? "…" : "") + "</code>" +
          "<small>覆蓋 " + esc(coverage.start || "—") + " 至 " + esc(coverage.end || "—") + "</small></div>" +
        '<div><span>觀察清單</span><code>' + esc(watchSource) + "</code>" + watchSha +
          "<small>" + esc(watchCounts) + "</small></div>" +
        '<div><span>覆核證據</span><small>' + evidenceText + "</small></div>" +
        '<div><span>互動頁程式雜湊</span><code title="' + esc(p.observatory_code_sha256) + '">' + esc(p.observatory_code_sha256.slice(0, 16)) + "…</code>" +
          "<small>展示核心程式：<code>" + esc(p.code_sha256.slice(0, 16)) + "…</code></small>" + displayBundle + "</div>" +
        '<div><span>本頁性質</span><strong>唯讀互動展示</strong><small>不連網、不更新資料、不寫入前瞻帳本或帳戶。</small></div>' +
        '<div><span>圖表資料口徑</span><strong>收盤價與成交金額</strong><small>快照沒有完整開高低與成交股數，因此是個股與大盤收盤折線圖，不是 K 線圖。</small></div>' +
        '<div><span>產業與報酬計算</span><strong>截止日前收盤</strong><small>20／60 日報酬以截止日前最後收盤對往前第 20／60 個交易日計算；產業取中位數。</small></div>' +
      "</div>" + coverageTable +
      "<details><summary>市場快照來源（" + (p.market_sources || []).length + " 筆）</summary>" + sourceTable(p.market_sources) + "</details>" +
      "<details><summary>個股快照來源（" + (p.company_sources || []).length + " 筆）</summary>" + sourceTable(p.company_sources) + "</details>" +
      '<details><summary>本頁界線與已知限制</summary><ul class="limitations-list">' + limitations + "</ul></details>" +
      '<p class="fineprint">同目錄另存 observatory.json（完整頁面資料）與 manifest.json（檔案雜湊）。</p>';
  }

  function helpCardHtml(termId, options) {
    var termData = DATA.help.terms[termId];
    if (!termData) return '<p class="empty-note">找不到這個名詞說明，請回報或改查說明中心。</p>';
    var sources = (termData.sources || []).map(function (id) {
      var source = DATA.help.sources[id];
      if (!source) return "";
      return '<li><a href="' + esc(source.url) + '" target="_blank" rel="noopener noreferrer">' +
        esc(source.label) + "</a> — " + esc(source.note) + "</li>";
    }).join("");
    var sourceBlock = sources
      ? "<h4>官方或外部參考</h4><ul class=\"help-sources\">" + sources + "</ul>"
      : '<p class="muted">本詞條是系統自訂規則，沒有外部官方頁面；公式與限制以本頁說明為準。</p>';
    var opts = options || {};
    return '<span class="help-card-cat">' + esc(termData.category) + "</span>" +
      '<h3 class="help-card-title">' + esc(termData.title) + "</h3>" +
      '<div class="help-block lead"><h4>一句話白話</h4><p>' + esc(termData.short) + "</p></div>" +
      '<div class="help-block"><h4>跟這個畫面的關係（例子）</h4><p>' + esc(termData.example) + "</p></div>" +
      '<div class="help-block warn"><h4>最容易誤解的地方</h4><p>' + esc(termData.misconception) + "</p></div>" +
      '<details class="help-details"><summary>看算法、限制與官方說明</summary>' +
        "<p>" + esc(termData.detail) + "</p>" + sourceBlock + "</details>" +
      (opts.drawer ? '<div class="help-footer">這裡只說明名詞，不會改變任何數字或規則。需要其他詞條可開「說明中心」。</div>' : "");
  }

  function pageHelpHtml(pageId) {
    var pages = DATA.help.pages || {};
    var page = pages[pageId] || pages.market || pages[Object.keys(pages)[0]];
    if (!page) return '<p class="empty-note">找不到這頁的說明。</p>';
    return '<span class="help-card-cat">頁面說明</span>' +
      '<h3 class="help-card-title">' + esc(page.title) + "</h3>" +
      '<div class="help-block lead"><h4>這頁可以做什麼</h4><p>' + esc(page.purpose) + "</p></div>" +
      '<div class="help-block"><h4>第一步按哪裡</h4><p>' + esc(page.first_step) + "</p></div>" +
      '<div class="help-block"><h4>結果怎麼看</h4><p>' + esc(page.how_to_read) + "</p></div>" +
      '<div class="help-block warn"><h4>資料為什麼空白</h4><p>' + esc(page.empty) + "</p></div>" +
      '<div class="help-footer">想看名詞解釋？關閉這張卡後點畫面有底線的詞，或開「說明中心」。</div>';
  }

  function openHelpDrawer(title, html, trigger) {
    state.helpReturnFocus = trigger || document.activeElement;
    $("help-drawer-title").textContent = title;
    $("help-drawer-body").innerHTML = html;
    $("help-drawer").hidden = false;
    syncBodyLock();
    $("help-drawer-close").focus();
  }
  function closeHelpDrawer() {
    if ($("help-drawer").hidden) return;
    $("help-drawer").hidden = true;
    syncBodyLock();
    var target = state.helpReturnFocus;
    state.helpReturnFocus = null;
    if (target && document.contains(target)) target.focus();
  }
  function openTerm(termId, trigger) {
    var termData = DATA.help.terms[termId];
    openHelpDrawer(termData ? termData.title : "名詞說明", helpCardHtml(termId, { drawer: true }), trigger);
  }

  function helpCategories() {
    var cats = ["全部"];
    Object.keys(DATA.help.terms).forEach(function (id) {
      var cat = DATA.help.terms[id].category;
      if (cats.indexOf(cat) < 0) cats.push(cat);
    });
    return cats;
  }
  function matchesHelp(termId) {
    var t = DATA.help.terms[termId];
    if (state.hcCategory !== "全部" && t.category !== state.hcCategory) return false;
    var q = state.hcQuery.trim().toLowerCase();
    if (!q) return true;
    var hay = [t.title, t.category, t.short, t.detail, t.example, t.misconception]
      .concat(t.aliases || []).join(" ").toLowerCase();
    return hay.indexOf(q) >= 0;
  }
  function renderHelpCenterList() {
    var ids = Object.keys(DATA.help.terms).filter(matchesHelp);
    var html = "";
    ids.forEach(function (id) {
      var t = DATA.help.terms[id];
      html += '<button type="button" class="hc-term" data-hc-term="' + esc(id) + '" aria-pressed="' +
        (state.hcSelected === id ? "true" : "false") + '"><strong>' + esc(t.title) + "</strong><small>" +
        esc(t.category) + (t.aliases && t.aliases.length ? "・" + esc(t.aliases.slice(0, 2).join("、")) : "") + "</small></button>";
    });
    $("hc-list").innerHTML = html || '<p class="empty-note">找不到符合的名詞。可改搜尋英文縮寫、別稱，或選「全部」分類。</p>';
  }
  function renderHelpCenterDetail() {
    if (state.hcSelected && DATA.help.terms[state.hcSelected]) {
      $("hc-detail").innerHTML = helpCardHtml(state.hcSelected, { drawer: false });
    } else {
      $("hc-detail").innerHTML = '<p class="muted" style="margin-top:0">從左邊選一個名詞，這裡會顯示白話解釋、同頁例子、常見誤解與算法。</p>' +
        '<p class="fineprint">也可以直接關閉說明中心，點畫面上任何有底線的名詞或 i 圖示。</p>';
    }
  }
  function renderHelpCenter() {
    var cats = helpCategories();
    $("hc-categories").innerHTML = cats.map(function (cat) {
      return '<button type="button" class="hc-cat" data-hc-cat="' + esc(cat) + '" aria-pressed="' +
        (state.hcCategory === cat ? "true" : "false") + '">' + esc(cat) + "</button>";
    }).join("");
    renderHelpCenterList();
    renderHelpCenterDetail();
    $("hc-search").value = state.hcQuery;
  }
  function openHelpCenter(trigger) {
    state.helpReturnFocus = trigger || document.activeElement;
    state.hcQuery = "";
    state.hcCategory = "全部";
    state.hcSelected = null;
    renderHelpCenter();
    $("help-center-modal").hidden = false;
    syncBodyLock();
    $("hc-search").focus();
  }
  function closeHelpCenter() {
    if ($("help-center-modal").hidden) return;
    $("help-center-modal").hidden = true;
    syncBodyLock();
    var target = state.helpReturnFocus;
    state.helpReturnFocus = null;
    if (target && document.contains(target)) target.focus();
  }

  function renderGuide() {
    var steps = DATA.help.guide || [];
    if (!steps.length) return;
    var step = Math.max(0, Math.min(state.guideStep, steps.length - 1));
    $("guide-progress").textContent = "第 " + (step + 1) + " / " + steps.length + " 步";
    $("guide-title").textContent = steps[step].title;
    $("guide-body").textContent = steps[step].body;
    $("guide-prev").disabled = step === 0;
    $("guide-next").textContent = step === steps.length - 1 ? "完成導覽" : "下一步 →";
  }
  function openGuide(trigger) {
    state.guideReturnFocus = trigger || document.activeElement;
    state.guideStep = 0;
    renderGuide();
    $("guide-modal").hidden = false;
    syncBodyLock();
    $("guide-next").focus();
  }
  function closeGuide() {
    if ($("guide-modal").hidden) return;
    $("guide-modal").hidden = true;
    syncBodyLock();
    var target = state.guideReturnFocus;
    state.guideReturnFocus = null;
    if (target && document.contains(target)) target.focus();
  }
// __SCRIPT_CHUNK_4_END__
"""

SCRIPT += r"""
  function openStock(code, trigger) {
    if (!code) return;
    state.activeStock = code;
    state.lastStockFocus = trigger || document.activeElement;
    state.chartRange = "6M";
    state.showMA5 = false;
    switchTab("xray", { silent: true });
    renderQuickSearch();
    renderXray(currentDay());
    var tabBtn = $("tab-btn-xray");
    if (tabBtn) tabBtn.focus();
    var panel = $("panel-xray");
    if (panel && panel.scrollIntoView) panel.scrollIntoView({ block: "start" });
    announce("已開啟 " + code + " " + stockName(code) + " 個股深度透視");
  }
  function moveStock(delta) {
    var stocks = dayStocks(currentDay());
    var index = stocks.findIndex(function (item) { return item.code === state.activeStock; });
    var next = index + delta;
    if (index < 0 || next < 0 || next >= stocks.length) return;
    state.activeStock = stocks[next].code;
    state.chartRange = "6M";
    state.showMA5 = false;
    renderQuickSearch();
    renderXray(currentDay());
    var sel = $("xray-stock-select");
    if (sel) sel.value = state.activeStock;
    announce("已切換至 " + state.activeStock + " " + stockName(state.activeStock));
  }
  function selectDate(nextDate) {
    if (nextDate === state.activeDate) return;
    state.activeDate = nextDate;
    ensureActiveStock(currentDay());
    renderAll();
    announce("已切換決策日 " + nextDate + "，" + currentDay().market.state + "，股票部位上限 " + currentDay().market.target_label);
  }
  function renderAll() {
    var day = currentDay();
    ensureActiveStock(day);
    renderTopMeta();
    renderQuickSearch();
    renderSidebar(day);
    renderTabs();
    renderMarket(day);
    renderIndustry(day);
    renderSelection(day);
    renderXray(day);
    renderVerification(day);
  }

  document.addEventListener("click", function (event) {
    var el = event.target.closest ? event.target.closest("button, a, tr[data-row-code]") : null;
    if (!el) return;
    if (el.matches("[data-term]")) { event.preventDefault(); openTerm(el.getAttribute("data-term"), el); return; }
    if (el.matches("[data-tab]")) { event.preventDefault(); switchTab(el.getAttribute("data-tab")); return; }
    if (el.matches("[data-goto-tab]")) {
      event.preventDefault();
      switchTab(el.getAttribute("data-goto-tab"));
      var statusTarget = $("data-status");
      if (statusTarget && statusTarget.scrollIntoView) statusTarget.scrollIntoView({ block: "start" });
      return;
    }
    if (el.matches("[data-date]")) { event.preventDefault(); selectDate(el.getAttribute("data-date")); return; }
    if (el.matches("[data-open-stock]")) { event.preventDefault(); openStock(el.getAttribute("data-open-stock"), el); return; }
    if (el.matches("tr[data-row-code]")) {
      var rowCode = el.getAttribute("data-row-code");
      var button = el.querySelector("[data-open-stock]");
      openStock(rowCode, button || el);
      return;
    }
    if (el.matches("[data-toggle-watch]")) { event.preventDefault(); toggleWatch(el.getAttribute("data-toggle-watch")); return; }
    if (el.matches("[data-scope]")) {
      event.preventDefault();
      state.scope = el.getAttribute("data-scope");
      renderSelectionTable(currentDay());
      return;
    }
    if (el.matches("[data-industry-horizon]")) {
      event.preventDefault();
      state.industryHorizon = el.getAttribute("data-industry-horizon");
      renderIndustry(currentDay());
      return;
    }
    if (el.matches("[data-industry-group]")) {
      event.preventDefault();
      var group = el.getAttribute("data-industry-group");
      state.industryGroup = state.industryGroup === group ? null : group;
      renderIndustry(currentDay());
      return;
    }
    if (el.matches("[data-range]")) {
      event.preventDefault();
      state.chartRange = el.getAttribute("data-range");
      Array.prototype.forEach.call(document.querySelectorAll("[data-range]"), function (btn) {
        btn.setAttribute("aria-pressed", btn.getAttribute("data-range") === state.chartRange ? "true" : "false");
      });
      try { renderChart(state.activeStock); } catch (err) {
        var cw = $("chart-wrap");
        if (cw) cw.innerHTML = '<p class="empty-note">圖表暫時無法顯示，文字卡仍可使用。</p>';
      }
      return;
    }
    if (el.matches("[data-market-range]")) {
      event.preventDefault();
      state.marketRange = el.getAttribute("data-market-range");
      Array.prototype.forEach.call(document.querySelectorAll("[data-market-range]"), function (btn) {
        btn.setAttribute("aria-pressed", btn.getAttribute("data-market-range") === state.marketRange ? "true" : "false");
      });
      try { renderMarketChart(currentDay()); } catch (err) {
        var mw = $("market-chart-wrap");
        if (mw) mw.innerHTML = '<p class="empty-note">大盤圖表暫時無法顯示。</p>';
      }
      return;
    }
    if (el.matches("[data-hc-term]")) {
      state.hcSelected = el.getAttribute("data-hc-term");
      renderHelpCenterList();
      renderHelpCenterDetail();
      var active = document.querySelector('[data-hc-term="' + state.hcSelected + '"]');
      if (active) active.focus();
      return;
    }
    if (el.matches("[data-hc-cat]")) {
      state.hcCategory = el.getAttribute("data-hc-cat");
      renderHelpCenter();
      return;
    }
    if (el.id === "search-clear") {
      state.search = "";
      var si = $("search-input");
      if (si) { si.value = ""; si.focus(); }
      renderSelectionTable(currentDay());
      return;
    }
    if (el.id === "quick-detail-btn") {
      event.preventDefault();
      var quick = $("quick-search-select");
      if (quick && quick.value) openStock(quick.value, el);
      return;
    }
    if (el.id === "xray-prev") { event.preventDefault(); moveStock(-1); return; }
    if (el.id === "xray-next") { event.preventDefault(); moveStock(1); return; }
    if (el.id === "export-watchlist") { event.preventDefault(); exportWatchlist(); return; }
    if (el.id === "reset-watchlist") { event.preventDefault(); resetWatchlist(); return; }
  });

  document.addEventListener("change", function (event) {
    var t = event.target;
    if (!t) return;
    if (t.id === "xray-stock-select") {
      state.activeStock = t.value;
      state.chartRange = "6M";
      state.showMA5 = false;
      renderQuickSearch();
      renderXray(currentDay());
      var sel = $("xray-stock-select");
      if (sel) sel.focus();
      announce("已切換至 " + state.activeStock + " " + stockName(state.activeStock));
      return;
    }
    if (t.id === "toggle-ma5") {
      state.showMA5 = !!t.checked;
      try { renderChart(state.activeStock); } catch (err) {
        var cw = $("chart-wrap");
        if (cw) cw.innerHTML = '<p class="empty-note">圖表暫時無法顯示，文字卡仍可使用。</p>';
      }
      return;
    }
    if (t.id === "group-filter") {
      state.groupFilter = t.value;
      renderSelectionTable(currentDay());
      return;
    }
  });

  document.addEventListener("input", function (event) {
    var t = event.target;
    if (!t) return;
    if (t.id === "search-input") {
      state.search = t.value;
      renderSelectionTable(currentDay());
      return;
    }
    if (t.id === "capital-input") {
      var v = parseFloat(t.value);
      state.capital = (isFinite(v) && v >= 0) ? v : 0;
      renderLab(currentDay());
      return;
    }
    if (t.id === "hc-search") {
      state.hcQuery = t.value;
      renderHelpCenterList();
      return;
    }
  });

  var tabsEl = document.querySelector(".tabs");
  if (tabsEl) {
    tabsEl.addEventListener("keydown", function (event) {
      var idx = TABS.indexOf(state.activeTab);
      var nextIdx = null;
      if (event.key === "ArrowRight") nextIdx = (idx + 1) % TABS.length;
      else if (event.key === "ArrowLeft") nextIdx = (idx - 1 + TABS.length) % TABS.length;
      else if (event.key === "Home") nextIdx = 0;
      else if (event.key === "End") nextIdx = TABS.length - 1;
      if (nextIdx === null) return;
      event.preventDefault();
      switchTab(TABS[nextIdx]);
      var btn = $("tab-btn-" + TABS[nextIdx]);
      if (btn) btn.focus();
    });
  }

  $("page-help-btn").addEventListener("click", function () {
    var pageId = PAGE_BY_TAB[state.activeTab] || "market";
    openHelpDrawer("本頁說明", pageHelpHtml(pageId), $("page-help-btn"));
  });
  $("help-center-btn").addEventListener("click", function () { openHelpCenter($("help-center-btn")); });
  $("guide-open-btn").addEventListener("click", function () { openGuide($("guide-open-btn")); });
  $("guide-start").addEventListener("click", function () { openGuide($("guide-start")); });
  $("help-drawer-close").addEventListener("click", closeHelpDrawer);
  $("help-center-close").addEventListener("click", closeHelpCenter);
  $("help-center-modal").addEventListener("click", function (event) { if (event.target === $("help-center-modal")) closeHelpCenter(); });
  $("guide-close").addEventListener("click", closeGuide);
  $("guide-modal").addEventListener("click", function (event) { if (event.target === $("guide-modal")) closeGuide(); });
  $("guide-prev").addEventListener("click", function () { state.guideStep = Math.max(0, state.guideStep - 1); renderGuide(); });
  $("guide-next").addEventListener("click", function () {
    var steps = DATA.help.guide || [];
    if (state.guideStep >= steps.length - 1) closeGuide();
    else { state.guideStep += 1; renderGuide(); }
  });

  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape") {
      if (!$("help-drawer").hidden) { event.preventDefault(); closeHelpDrawer(); return; }
      if (!$("guide-modal").hidden) { event.preventDefault(); closeGuide(); return; }
      if (!$("help-center-modal").hidden) { event.preventDefault(); closeHelpCenter(); return; }
      if (document.activeElement === $("search-input") && state.search) {
        event.preventDefault();
        state.search = "";
        $("search-input").value = "";
        renderSelectionTable(currentDay());
      }
      return;
    }
    if (event.key === "Tab") {
      if (!$("help-drawer").hidden) { trapFocus($("help-drawer"), event); return; }
      if (!$("guide-modal").hidden) { trapFocus($("guide-modal").querySelector(".modal"), event); return; }
      if (!$("help-center-modal").hidden) { trapFocus($("help-center-modal").querySelector(".modal"), event); return; }
    }
  });

  renderAll();
})();
"""
