// T02.3 Scalability report v1 (PowerPoint). node docs/scalability/build_pptx.js  (needs pptxgenjs; reads measured.json, cost.json)
const fs = require('fs');
const path = require('path');
const pptxgen = require('pptxgenjs');

const HERE = __dirname;
const M = JSON.parse(fs.readFileSync(path.join(HERE, 'measured.json'), 'utf8'));
const C = JSON.parse(fs.readFileSync(path.join(HERE, 'cost.json'), 'utf8'));
const A = C.assumptions;
const OUT = path.join(HERE, 'PrescribeX_Scalability_Report_v1.pptx');
const SKILL = process.env.PPTX_SKILL_DIR;   // for scripts/apply_theme.js

const THEME = {
  name: 'PrescribeX Scale',
  headFontFace: 'Arial', bodyFontFace: 'Arial',
  colors: { dk1: '0B0B0B', lt1: 'FFFFFF', dk2: '14273F', lt2: 'EEF3F9', accent1: '2A78D6', accent2: 'EB6834',
    accent3: '1BAF7A', accent4: 'EDA100', accent5: '6250D6', accent6: '52514E', hlink: '2A78D6', folHlink: '6250D6' },
};
const HEX = { prev: '2A78D6', tuned: 'EB6834', ink: '0B0B0B', ink2: '52514E', grid: 'E4E3DF', navy: '14273F', tint: 'EEF3F9' };

const pres = new pptxgen();
pres.layout = 'LAYOUT_WIDE';            // 13.33 x 7.5 in
pres.author = 'Tanim';
pres.title = 'PrescribeX Scalability Report v1';
pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
const S = pres.SchemeColor;

const FOOT = { x: 0.6, y: 7.0, w: 9, h: 0.3, fontSize: 10, color: S.accent6 };
pres.defineSlideMaster({
  title: 'TITLE_DARK', background: { color: S.text2 },
  objects: [
    { placeholder: { options: { name: 'title', type: 'title', x: 0.8, y: 1.6, w: 11.7, h: 2.1, fontSize: 44, bold: true, color: S.background1, valign: 'bottom' }, text: '' } },
    { placeholder: { options: { name: 'body', type: 'body', x: 0.8, y: 3.8, w: 11.7, h: 2.3, fontSize: 20, color: S.background2, valign: 'top' }, text: '' } },
  ],
});
pres.defineSlideMaster({
  title: 'CONTENT', background: { color: S.background1 },
  objects: [
    { placeholder: { options: { name: 'title', type: 'title', x: 0.6, y: 0.3, w: 12.1, h: 1.0, fontSize: 28, bold: true, color: S.text2, valign: 'middle' }, text: '' } },
    { text: { text: 'PrescribeX Scalability Report v1  ·  T02.3', options: { ...FOOT } } },
  ],
  slideNumber: { x: 12.2, y: 7.0, w: 0.6, h: 0.3, fontSize: 10, color: S.accent6, align: 'right' },
});

const chartBase = () => ({
  catAxisLabelColor: HEX.ink2, valAxisLabelColor: HEX.ink2, catAxisLabelFontFace: '+mn-lt', valAxisLabelFontFace: '+mn-lt',
  catAxisLabelFontSize: 12, valAxisLabelFontSize: 11, valGridLine: { color: HEX.grid, size: 0.75 }, catGridLine: { style: 'none' },
  showValue: true, dataLabelPosition: 'outEnd', dataLabelFontSize: 12, dataLabelColor: HEX.ink, dataLabelFontFace: '+mn-lt',
  barGapWidthPct: 60, showTitle: true, titleFontSize: 14, titleColor: HEX.ink, titleFontFace: '+mn-lt',
  legendFontSize: 12, legendColor: HEX.ink2, legendFontFace: '+mn-lt', valAxisLineShow: false,
});
const twoSeries = (labels, prev, tuned) => [
  { name: 'Previous (bf16)', labels, values: prev }, { name: 'Tuned (FP8)', labels, values: tuned }];

function stat(slide, x, y, w, big, label, color, size = 48) {
  slide.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h: 2.1, fill: { color: S.background2 }, line: { type: 'none' }, rectRadius: 0.12, objectName: `stat ${label}` });
  slide.addText(big, { x: x + 0.3, y: y + 0.2, w: w - 0.6, h: 1.1, fontSize: size, bold: true, color, isTextBox: true, margin: 0, valign: 'bottom' });
  slide.addText(label, { x: x + 0.3, y: y + 1.35, w: w - 0.6, h: 0.65, fontSize: 15, color: S.text1, isTextBox: true, margin: 0, valign: 'top' });
}
function note(slide, text, opts = {}) {
  slide.addText(text, { x: 0.6, y: 6.35, w: 12.1, h: 0.55, fontSize: 12, color: S.accent6, italic: true, isTextBox: true, margin: 0, valign: 'top', ...opts });
}
function bullets(slide, items, x, y, w, h, size = 16) {
  slide.addText(items.map((t, i) => ({ text: t, options: { bullet: true, breakLine: i < items.length - 1, paraSpaceAfter: 10 } })),
    { x, y, w, h, fontSize: size, color: S.text1, isTextBox: true, valign: 'top' });
}
const busy = C.capacity[0], normal = C.capacity[1];
const sc = Object.fromEntries(C.scenarios.map(s => [s.doctors, s]));

// 1. Title
pres.addSection({ title: 'Introduction' });
let s = pres.addSlide({ masterName: 'TITLE_DARK', sectionTitle: 'Introduction' });
s.addText('PrescribeX: how many doctors one GPU can serve', { placeholder: 'title' });
s.addText('Scalability report v1 · plan task T02.3 · Tanim · 29 November 2026', { placeholder: 'body' });

// 2. Answers
s = pres.addSlide({ masterName: 'CONTENT', sectionTitle: 'Introduction' });
s.addText('One GPU serves the pilot for about 1 Tk a prescription', { placeholder: 'title' });
stat(s, 0.6, 1.6, 3.85, `~${Math.round(busy.doctors_at_70pct / 10) * 10}`, 'doctors per GPU in a busy clinic (70% of capacity)', S.accent1);
stat(s, 4.74, 1.6, 3.85, `${M.tuned30.p50.toFixed(1)} s`, 'median wait per section with 30 doctors writing at once', S.accent2);
stat(s, 8.88, 1.6, 3.85, `${sc[25].tk_per_rx} Tk`, 'per prescription with 25 doctors (limit 10 Tk)', S.accent3);
bullets(s, [
  `Pilot plan of 25–50 doctors fits on one PC; ${normal.doctors_at_70pct} doctors at a normal clinic pace.`,
  `Speed tuning (FP8, T02.2) cut the wait from ${M.prev30.p50.toFixed(1)} s to ${M.tuned30.p50.toFixed(1)} s and halved GPU energy per prescription.`,
  `No failed checks; the same errors caught before and after tuning (${M.tuned30.caught} of ${M.tuned30.errors}).`,
], 0.6, 4.0, 12.1, 2.2, 17);
note(s, 'Speed, load and energy measured on this PC; cost uses stated assumptions (slide 9).');

// 3. Setup
pres.addSection({ title: 'Measurements' });
s = pres.addSlide({ masterName: 'CONTENT', sectionTitle: 'Measurements' });
s.addText('Tested on the real pilot path with synthetic doctors', { placeholder: 'title' });
const steps = ['Doctors (browser)', 'Cloudflare link', 'App + sign-in', 'Audit server', 'vLLM on RTX 5090'];
steps.forEach((t, i) => {
  const x = 0.6 + i * 2.5;
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y: 1.6, w: 2.05, h: 1.0, fill: { color: i === 4 ? S.text2 : S.background2 }, line: { type: 'none' }, rectRadius: 0.1, objectName: `step ${t}` });
  s.addText(t, { x, y: 1.6, w: 2.05, h: 1.0, fontSize: 15, bold: true, align: 'center', valign: 'middle', color: i === 4 ? S.background1 : S.text2, isTextBox: true });
  if (i < 4) s.addShape(pres.shapes.RIGHT_ARROW, { x: x + 2.1, y: 1.95, w: 0.35, h: 0.3, fill: { color: S.accent6 }, line: { type: 'none' }, objectName: `arrow ${i}` });
});
s.addTable([
  [{ text: 'Item', options: { bold: true, color: 'FFFFFF', fill: { color: HEX.navy } } }, { text: 'Value', options: { bold: true, color: 'FFFFFF', fill: { color: HEX.navy } } }],
  ['Hardware', 'One PC, NVIDIA RTX 5090 32 GB, power capped at 400 W'],
  ['Model', 'Gemma 4 12B + PrescribeX v5 adapter (fast check) and base model (clinical reviewer)'],
  ['Workload', '20 doctors × 100 and 30 doctors × 150 different synthetic prescriptions with known errors'],
  ['Pace', '3–8 s between sections (real doctors: 1–3 min): a stress test'],
  ['Compared', 'Previous serving (bf16, GPU share 0.88) vs tuned (FP8, 0.95)'],
], { x: 0.6, y: 3.0, w: 12.1, colW: [2.4, 9.7], fontSize: 14, color: HEX.ink, border: { type: 'solid', color: HEX.grid, pt: 0.75 }, fill: { color: 'FFFFFF' }, rowH: 0.48 });

// 4. Median wait
s = pres.addSlide({ masterName: 'CONTENT', sectionTitle: 'Measurements' });
s.addText('Tuning cut the wait per section by two-thirds', { placeholder: 'title' });
s.addChart(pres.charts.BAR, twoSeries(['20 doctors', '30 doctors'], [M.prev20.p50, M.prev30.p50], [M.tuned20.p50, M.tuned30.p50]), {
  x: 0.6, y: 1.5, w: 7.6, h: 4.7, barDir: 'col', chartColors: [HEX.prev, HEX.tuned], ...chartBase(),
  title: 'Median wait per section, seconds', showLegend: true, legendPos: 't', dataLabelFormatCode: '0.0" s"', valAxisMinVal: 0 });
stat(s, 8.6, 1.6, 4.1, `${M.prev30.p50.toFixed(1)} → ${M.tuned30.p50.toFixed(1)} s`, 'median wait with 30 doctors at once', S.accent2, 34);
stat(s, 8.6, 3.95, 4.1, `${Math.round(M.prev30.mx)} → ${Math.round(M.tuned30.mx)} s`, 'slowest single check with 30 doctors', S.accent1, 34);
note(s, 'Wait = save + fast check + clinical reviewer for one section. 0 failed checks in all four runs.');

// 5. Slowest 5% and throughput
s = pres.addSlide({ masterName: 'CONTENT', sectionTitle: 'Measurements' });
s.addText('Fewer slow checks, nearly double the throughput', { placeholder: 'title' });
s.addChart(pres.charts.BAR, twoSeries(['20 doctors', '30 doctors'], [M.prev20.p95, M.prev30.p95], [M.tuned20.p95, M.tuned30.p95]), {
  x: 0.6, y: 1.5, w: 5.9, h: 4.7, barDir: 'col', chartColors: [HEX.prev, HEX.tuned], ...chartBase(),
  title: '95% of section checks within, seconds', showLegend: true, legendPos: 't', dataLabelFormatCode: '0.0" s"', valAxisMinVal: 0 });
s.addChart(pres.charts.BAR, twoSeries(['20 doctors', '30 doctors'], [M.prev20.per_min, M.prev30.per_min], [M.tuned20.per_min, M.tuned30.per_min]), {
  x: 6.8, y: 1.5, w: 5.9, h: 4.7, barDir: 'col', chartColors: [HEX.prev, HEX.tuned], ...chartBase(),
  title: 'Section checks finished per minute', showLegend: true, legendPos: 't', dataLabelFormatCode: '0', valAxisMinVal: 0 });
note(s, `Medicine section (the slowest): median ${M.prev30.rx_p50} s → ${M.tuned30.rx_p50} s with 30 doctors.`);

// 6. Final check
s = pres.addSlide({ masterName: 'CONTENT', sectionTitle: 'Measurements' });
s.addText('Final check: 30 s median even if all 30 press at once', { placeholder: 'title' });
s.addChart(pres.charts.BAR, twoSeries(['Median doctor', '95% of doctors', 'Last doctor'],
  [M.final_burst_previous.median_s, M.final_burst_previous.p95_s, M.final_burst_previous.last_s],
  [M.final_burst_tuned_fp8.median_s, M.final_burst_tuned_fp8.p95_s, M.final_burst_tuned_fp8.last_s]), {
  x: 0.6, y: 1.5, w: 7.6, h: 4.7, barDir: 'col', chartColors: [HEX.prev, HEX.tuned], ...chartBase(),
  title: 'Wait for the final check, seconds (worst case)', showLegend: true, legendPos: 't', dataLabelFormatCode: '0" s"', valAxisMinVal: 0 });
bullets(s, [
  'The final "AI Audit" re-checks the whole prescription.',
  'Worst case tested: all 30 doctors press it in the same second.',
  'One doctor alone: about 9 s.',
  `No failures; same errors caught (${M.final_burst_tuned_fp8.caught} of ${M.final_burst_tuned_fp8.errors}).`,
], 8.6, 1.7, 4.1, 4.4, 16);

// 7. Doctors per GPU
pres.addSection({ title: 'Capacity and cost' });
s = pres.addSlide({ masterName: 'CONTENT', sectionTitle: 'Capacity and cost' });
s.addText('About 50 doctors per GPU in a busy clinic', { placeholder: 'title' });
stat(s, 0.6, 1.6, 3.9, `${busy.doctors_at_70pct}`, 'doctors, busy clinic (1 prescription / 4 min)', S.accent1);
stat(s, 0.6, 3.95, 3.9, `${normal.doctors_at_70pct}`, 'doctors, normal clinic (1 prescription / 6 min)', S.accent3);
s.addTable([
  ['Clinic load', 'Checks / doctor / min', 'At full capacity', 'At 70% (plan)'].map(t => ({ text: t, options: { bold: true, color: 'FFFFFF', fill: { color: HEX.navy } } })),
  ...C.capacity.map(c => [c.label, String(c.checks_per_doctor_min), String(c.doctors_at_4s), String(c.doctors_at_70pct)]),
], { x: 4.9, y: 1.6, w: 7.8, colW: [3.3, 1.7, 1.4, 1.4], fontSize: 14, color: HEX.ink, border: { type: 'solid', color: HEX.grid, pt: 0.75 }, rowH: 0.55 });
bullets(s, [
  `Measured capacity: ${M.final30.per_min} section checks a minute at ${M.final30.p50} s median wait.`,
  `One prescription ≈ ${C.per_rx_checks} section-check equivalents (sections, re-checks, final check).`,
  'Pilot (25–50 doctors): one PC. More doctors: add a GPU; each serves its own copy.',
], 4.9, 3.6, 7.8, 2.6, 15);
note(s, 'Derived from measured throughput and an assumed clinic pace; confirm with the pilot logs.');

// 8. GPU and energy
s = pres.addSlide({ masterName: 'CONTENT', sectionTitle: 'Capacity and cost' });
s.addText('Tuned serving uses half the energy per prescription', { placeholder: 'title' });
s.addChart(pres.charts.BAR, twoSeries(['20 doctors', '30 doctors'], [M.prev20.wh_per_rx, M.prev30.wh_per_rx], [M.tuned20.wh_per_rx, M.tuned30.wh_per_rx]), {
  x: 0.6, y: 1.5, w: 7.0, h: 4.7, barDir: 'col', chartColors: [HEX.prev, HEX.tuned], ...chartBase(),
  title: 'GPU energy per prescription, Wh', showLegend: true, legendPos: 't', dataLabelFormatCode: '0.00" Wh"', valAxisMinVal: 0 });
s.addTable([
  ['30 doctors', 'Previous', 'Tuned'].map(t => ({ text: t, options: { bold: true, color: 'FFFFFF', fill: { color: HEX.navy } } })),
  ['GPU busy', `${M.prev30.util}%`, `${M.tuned30.util}%`],
  ['Power mean', `${M.prev30.power} W`, `${M.tuned30.power} W`],
  ['Power peak (cap 400 W)', `${M.prev30.power_max} W`, `${M.tuned30.power_max} W`],
  ['GPU memory', `${M.prev30.mem} GB`, `${M.tuned30.mem} GB`],
  ['Energy, whole run', `${M.prev30.gpu_wh} Wh`, `${M.tuned30.gpu_wh} Wh`],
], { x: 7.9, y: 1.6, w: 4.8, colW: [2.2, 1.3, 1.3], fontSize: 14, color: HEX.ink, border: { type: 'solid', color: HEX.grid, pt: 0.75 }, rowH: 0.5 });
note(s, 'GPU memory is reserved by vLLM at start and does not grow with more doctors.');

// 9. Cost
s = pres.addSlide({ masterName: 'CONTENT', sectionTitle: 'Capacity and cost' });
s.addText('Cost per prescription stays far below 10 Tk', { placeholder: 'title' });
// Single bar series (no combo: a line series cannot take the bars' outEnd labels). The axis runs to the 10 Tk limit,
// so the gap between the bars and the top of the chart is the margin.
s.addChart(pres.charts.BAR, [{ name: 'Cost per prescription', labels: C.scenarios.map(x => `${x.doctors} doctors`), values: C.scenarios.map(x => x.tk_per_rx) }], {
  x: 0.6, y: 1.5, w: 7.0, h: 4.7, barDir: 'col', chartColors: [HEX.prev], ...chartBase(), barGapWidthPct: 70,
  title: 'Taka per prescription; chart top = the 10 Tk limit', showLegend: false, dataLabelFormatCode: '0.00" Tk"',
  valAxisMinVal: 0, valAxisMaxVal: 10, valAxisMajorUnit: 2 });
s.addTable([
  ['Input', 'Value'].map(t => ({ text: t, options: { bold: true, color: 'FFFFFF', fill: { color: HEX.navy } } })),
  ['PC price (assumed)', `${A.pc_cost_tk.toLocaleString('en-US')} Tk / ${A.pc_life_years} yrs`],
  ['Electricity (assumed)', `${A.tariff_tk_per_kwh} Tk per kWh`],
  ['Internet (assumed)', `${A.internet_tk_per_month.toLocaleString('en-US')} Tk / month`],
  ['GPU energy (measured)', `${A.gpu_wh_per_rx} Wh / prescription`],
  ['Break-even for 10 Tk', `${C.breakeven_rx_per_day} prescriptions / day`],
  ['Worst case, 25 doctors', `${C.worst_case[1].tk_per_rx} Tk`],
], { x: 7.9, y: 1.6, w: 4.8, colW: [2.4, 2.4], fontSize: 13, color: HEX.ink, border: { type: 'solid', color: HEX.grid, pt: 0.75 }, rowH: 0.48 });
note(s, `Hardware is ${Math.round(sc[25].hardware_tk_day / sc[25].total_tk_day * 100)}% of the cost; electricity ≈ ${sc[25].electricity_tk_per_rx} Tk per prescription. Worst case: PC 1,000,000 Tk over 2 years, 15 Tk/kWh, 20 prescriptions/doctor.`);

// 10. Conclusion
pres.addSection({ title: 'Conclusion' });
s = pres.addSlide({ masterName: 'TITLE_DARK', sectionTitle: 'Conclusion' });
s.addText('Ready to serve the pilot on one PC', { placeholder: 'title' });
s.addText([
  { text: `About 50 doctors per RTX 5090, ${M.tuned30.p50.toFixed(1)} s median wait at 30 doctors, ${sc[25].tk_per_rx} Tk per prescription at 25 doctors.`, options: { breakLine: true } },
  { text: 'Next: T03.2 never block the doctor (timeout + fallback) · T03.1 API contract · replace cost assumptions with real prices.' },
], { placeholder: 'body' });

pres.writeFile({ fileName: OUT }).then(async () => {
  if (SKILL) {
    const { applyTheme } = require(path.join(SKILL, 'scripts', 'apply_theme.js'));
    await applyTheme(OUT, THEME);
  }
  console.log('wrote', OUT);
});
