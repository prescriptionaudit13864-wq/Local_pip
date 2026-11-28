// T02.3 Scalability report v1 (Word). node docs/scalability/build_docx.js  (needs docx; run build_charts.js first)
const fs = require('fs');
const path = require('path');
const {
  Document, Packer, Paragraph, TextRun, Table, TableRow, TableCell, ImageRun, HeadingLevel, AlignmentType,
  WidthType, ShadingType, BorderStyle, LevelFormat, Footer, PageNumber, TableOfContents,
} = require('docx');

const HERE = __dirname;
const M = JSON.parse(fs.readFileSync(path.join(HERE, 'measured.json'), 'utf8'));
const C = JSON.parse(fs.readFileSync(path.join(HERE, 'cost.json'), 'utf8'));
const A = C.assumptions;
const OUT = path.join(HERE, 'PrescribeX_Scalability_Report_v1.docx');

const FONT = 'Arial', INK = '0B0B0B', INK2 = '52514E', HEAD = '1F3A5F', TINT = 'EEF3F9', LINE = 'D0D7E1';
const PAGE_W = 11906 - 2 * 1134;   // A4 width minus 2 cm margins, in DXA

const p = (text, opts = {}) => new Paragraph({ spacing: { after: 120 }, ...opts.para,
  children: (Array.isArray(text) ? text : [text]).map(t => typeof t === 'string' ? new TextRun({ text: t, ...opts.run }) : t) });
const b = (text) => new TextRun({ text, bold: true });
const h1 = (text) => new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun(text)] });
const h2 = (text) => new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun(text)] });
const bullet = (children) => new Paragraph({ numbering: { reference: 'bullets', level: 0 }, spacing: { after: 60 },
  children: (Array.isArray(children) ? children : [children]).map(t => typeof t === 'string' ? new TextRun(t) : t) });
const caption = (text) => p(text, { run: { italics: true, color: INK2, size: 18 }, para: { spacing: { after: 240 } } });
const img = (file, w = 600) => {
  const h = Math.round(w * 340 / 640);
  return new Paragraph({ alignment: AlignmentType.CENTER, spacing: { before: 120, after: 60 },
    children: [new ImageRun({ type: 'png', data: fs.readFileSync(path.join(HERE, 'charts', file)), transformation: { width: w, height: h },
      altText: { title: file, description: file.replace('.png', ''), name: file } })] });
};

const border = { style: BorderStyle.SINGLE, size: 4, color: LINE };
const borders = { top: border, bottom: border, left: border, right: border };
function table(head, rows, widths) {
  const total = widths.reduce((a, c) => a + c, 0);
  const cell = (text, header, w, i) => new TableCell({
    width: { size: w, type: WidthType.DXA }, borders,
    shading: header ? { type: ShadingType.CLEAR, fill: HEAD, color: 'auto' } : (i % 2 ? { type: ShadingType.CLEAR, fill: TINT, color: 'auto' } : undefined),
    margins: { top: 60, bottom: 60, left: 100, right: 100 },
    children: [new Paragraph({ children: [new TextRun({ text: String(text), bold: header, color: header ? 'FFFFFF' : INK, size: 19 })] })],
  });
  return new Table({
    width: { size: total, type: WidthType.DXA }, columnWidths: widths,
    rows: [new TableRow({ tableHeader: true, children: head.map((t, k) => cell(t, true, widths[k], 0)) }),
      ...rows.map((r, i) => new TableRow({ children: r.map((t, k) => cell(t, false, widths[k], i)) }))],
  });
}
const spacer = () => new Paragraph({ spacing: { after: 120 }, children: [] });
const pct = (a, c) => `${c < a ? '−' : '+'}${Math.abs(Math.round((c - a) / a * 100))}%`;
const busy = C.capacity[0], normal = C.capacity[1];
const sc = Object.fromEntries(C.scenarios.map(s => [s.doctors, s]));

const children = [
  new Paragraph({ heading: HeadingLevel.TITLE, children: [new TextRun('PrescribeX: Scalability Report v1')] }),
  p('How many doctors one GPU can serve, how long they wait, and what a prescription costs', { run: { color: INK2, size: 26 } }),
  p([b('Plan task: '), 'T02.3 (week W02)    ', b('Author: '), 'Tanim    ', b('Date: '), '29 November 2026'], { run: { size: 20 } }),
  p([b('Status: '), 'version 1. All speed, load and energy figures are measured; cost figures use stated assumptions (Section 6) to be replaced with the project\'s real prices.'], { run: { size: 20 } }),
  new TableOfContents('Contents', { hyperlink: true, headingStyleRange: '1-2' }),

  h1('1. Summary'),
  p('PrescribeX checks each section of a prescription with two model layers (a fine-tuned fast check and a clinical reviewer) served by vLLM on one PC with an NVIDIA RTX 5090 (32 GB). This report answers the three questions of plan task T02.3.'),
  table(['Question', 'Answer'], [
    ['How many doctors can one GPU serve?', `About ${busy.doctors_at_70pct} doctors in a busy outpatient clinic and ${normal.doctors_at_70pct} in a normal one, keeping the GPU at 70% of its measured capacity. The pilot (25–50 doctors) fits on one PC.`],
    ['How long does a doctor wait?', `With 30 doctors writing at once, ${M.tuned30.p50} s per section (median), 95% within ${M.tuned30.p95} s. The final check takes ${M.final_burst_tuned_fp8.median_s} s for the median doctor even when all 30 press it in the same second.`],
    ['What does a prescription cost?', `${sc[25].tk_per_rx} Tk with 25 doctors and ${sc[50].tk_per_rx} Tk with 50 (limit: 10 Tk). Under the plan's limit from ${C.breakeven_rx_per_day} prescriptions a day; electricity is under 0.1 Tk of it.`],
    ['Did the speed tuning (T02.2) help?', `Yes: FP8 weights cut the median wait from ${M.prev30.p50} s to ${M.tuned30.p50} s at 30 doctors (${pct(M.prev30.p50, M.tuned30.p50)}), raised throughput ${pct(M.prev30.per_min, M.tuned30.per_min)}, halved GPU energy per prescription, and caught the same errors.`],
  ], [3000, PAGE_W - 3000]),
  spacer(),

  h1('2. What was measured'),
  bullet([b('Hardware: '), 'one PC, NVIDIA RTX 5090 (32 GB), power limited to 400 W, Windows 11 with vLLM 0.34 in WSL2 Ubuntu.']),
  bullet([b('Model: '), 'Gemma 4 12B with the PrescribeX v5 LoRA adapter; base model loaded once, adapter chosen per request (layer 1), base model alone for the clinical reviewer (layer 2).']),
  bullet([b('Path: '), 'the real pilot path: public HTTPS link (Cloudflare Tunnel) → doctor sign-in → app server (saves each section) → audit server → vLLM.']),
  bullet([b('Workload: '), 'synthetic prescriptions with known errors, all different: 100 for 20 doctors, 150 for 30 doctors (5 per doctor). Each section is saved, checked by layer 1, then reviewed by layer 2, as the app does.']),
  bullet([b('Pace: '), 'simulated doctors paused 3–8 s between sections; real doctors take 1–3 minutes. The tests are therefore stress tests: 30 simulated doctors create the load of many more real ones.']),
  bullet([b('Two serving settings: '), '"Previous" = bf16 weights, GPU share 0.88 (as first deployed); "Tuned" = FP8 weights, GPU share 0.95 (T02.2 result, now the default).']),
  bullet([b('Recorded: '), 'every check\'s wait (save, layer 1, layer 2), checks per minute, errors caught against the known answers, GPU use, power and memory every 0.5 s.']),

  h1('3. Speed under load'),
  img('wait.png'), caption('Figure 1. Median wait per section for both checks, previous vs tuned serving.'),
  img('wait_p95.png'), caption('Figure 2. The slowest 5% of section checks.'),
  table(['Measure', 'Previous, 20', 'Tuned, 20', 'Previous, 30', 'Tuned, 30'], [
    ['Section checks (failed)', `${M.prev20.checks} (0)`, `${M.tuned20.checks} (0)`, `${M.prev30.checks} (0)`, `${M.tuned30.checks} (0)`],
    ['Wait per section, median', `${M.prev20.p50} s`, `${M.tuned20.p50} s`, `${M.prev30.p50} s`, `${M.tuned30.p50} s`],
    ['Wait per section, 95% within', `${M.prev20.p95} s`, `${M.tuned20.p95} s`, `${M.prev30.p95} s`, `${M.tuned30.p95} s`],
    ['Slowest check', `${M.prev20.mx} s`, `${M.tuned20.mx} s`, `${M.prev30.mx} s`, `${M.tuned30.mx} s`],
    ['Medicine section, median', `${M.prev20.rx_p50} s`, `${M.tuned20.rx_p50} s`, `${M.prev30.rx_p50} s`, `${M.tuned30.rx_p50} s`],
    ['Checks per minute', M.prev20.per_min, M.tuned20.per_min, M.prev30.per_min, M.tuned30.per_min],
  ], [2840, 1600, 1600, 1600, 1998]),
  caption('Table 1. Speed under load. 20 doctors: 100 prescriptions; 30 doctors: 150 prescriptions.'),
  img('throughput.png'), caption('Figure 3. Section checks finished per minute.'),
  h2('Final check'),
  p(`The final "AI Audit" re-checks the whole prescription. In the worst case, all 30 doctors pressed it in the same second: the median doctor waited ${M.final_burst_tuned_fp8.median_s} s (previous: ${M.final_burst_previous.median_s} s) and the last ${M.final_burst_tuned_fp8.last_s} s (previous: ${M.final_burst_previous.last_s} s), with no failures and the same errors caught (${M.final_burst_tuned_fp8.caught} of ${M.final_burst_tuned_fp8.errors}). One doctor alone gets it in about 9 s.`),
  img('final_check.png'), caption('Figure 4. Final check with all 30 doctors pressing at the same moment.'),

  h1('4. How many doctors one GPU can serve'),
  p(`Measured capacity (tuned serving, final code): ${M.final30.per_min} section checks per minute at a median wait of ${M.final30.p50} s. One prescription needs about ${C.per_rx_checks} section-check equivalents: ${M.final30.checks_per_rx} section checks (including re-checks after the doctor fixes an alert) plus the final check, counted as 3.`),
  table(['Clinic load', 'Checks per doctor per minute', 'Doctors at full measured capacity', 'Doctors at 70% (recommended)'],
    C.capacity.map(c => [c.label, c.checks_per_doctor_min, c.doctors_at_4s, c.doctors_at_70pct]), [3500, 1900, 1900, PAGE_W - 7300]),
  caption('Table 2. Doctors per RTX 5090. 70% leaves room for bursts (several final checks at once).'),
  bullet([b('Recommendation: '), `plan for about 50 doctors per RTX 5090 PC. The pilot (25–50 doctors) needs one PC; more doctors means a second PC or GPU, which scales linearly (vLLM serves one copy per GPU).`]),
  bullet([b('What limits capacity: '), 'GPU memory for requests in progress (the KV cache), not the model weights. FP8 weights freed 6.4× more cache; that is why the tuned setting doubled capacity.']),
  bullet([b('If doctors write faster than assumed, '), 'waits grow gradually (Table 1: 20 → 30 stress doctors raised the median from 2.9 s to 4.1 s); no checks failed in any run after the audit server\'s connection queue was raised to 128.']),

  h1('5. GPU load and energy'),
  table(['Measure', 'Previous, 30 doctors', 'Tuned, 30 doctors'], [
    ['GPU busy (mean)', `${M.prev30.util}%`, `${M.tuned30.util}%`],
    ['GPU power, mean / peak (cap 400 W)', `${M.prev30.power} / ${M.prev30.power_max} W`, `${M.tuned30.power} / ${M.tuned30.power_max} W`],
    ['GPU memory', `${M.prev30.mem} GB`, `${M.tuned30.mem} GB`],
    ['GPU energy for the workload', `${M.prev30.gpu_wh} Wh`, `${M.tuned30.gpu_wh} Wh`],
    ['GPU energy per prescription', `${M.prev30.wh_per_rx} Wh`, `${M.tuned30.wh_per_rx} Wh`],
  ], [3600, 2700, PAGE_W - 6300]),
  caption('Table 3. GPU load during the 30-doctor runs. Memory is reserved by vLLM at start; it does not grow with doctors.'),
  img('energy.png'), caption('Figure 5. GPU energy per prescription.'),
  p('Power stayed under the 400 W cap in every run (peak 366 W previous, 337 W tuned). FP8 draws less power and finishes sooner, so each prescription costs about half the GPU energy.'),

  h1('6. Cost per prescription'),
  p([b('Method. '), 'Daily cost = electricity (PC switched on all clinic day, plus the GPU energy each prescription uses) + the PC\'s price spread over its life + internet. Cost per prescription = daily cost ÷ prescriptions per day.']),
  table(['Input', 'Value', 'Source'], [
    ['Electricity price', `${A.tariff_tk_per_kwh} Tk per kWh`, 'Assumption (commercial tariff about 11–14 Tk/kWh): replace'],
    ['PC price', `${A.pc_cost_tk.toLocaleString('en-US')} Tk`, 'Assumption: replace with the purchase price'],
    ['PC life', `${A.pc_life_years} years, ${A.working_days_per_year} working days a year`, 'Assumption'],
    ['Internet', `${A.internet_tk_per_month.toLocaleString('en-US')} Tk per month`, 'Assumption'],
    ['PC on per day', `${A.hours_on_per_day} hours`, 'Assumption'],
    ['Rest of the PC (CPU, disks, fans)', `${A.rest_of_pc_w} W`, 'Assumption (not measured at the wall)'],
    ['GPU idle with the model loaded', `${A.gpu_idle_w} W`, 'Measured (22–30 W)'],
    ['GPU energy per prescription', `${A.gpu_wh_per_rx} Wh`, 'Measured: section checks with re-checks + final check'],
    ['Prescriptions per doctor per day', `${A.rx_per_doctor_per_day}`, 'Assumption'],
  ], [3300, 2600, PAGE_W - 5900]),
  caption('Table 4. Cost inputs. Change them in docs/scalability/cost_model.py and rerun to update every figure.'),
  img('cost.png'), caption('Figure 6. Cost per prescription against the plan\'s 10 Tk limit.'),
  table(['Doctors', 'Prescriptions a day', 'Hardware a day', 'Electricity a day', 'Internet a day', 'Cost per prescription'],
    C.scenarios.map(s => [s.doctors, s.rx_per_day, `${s.hardware_tk_day} Tk`, `${s.electricity_tk_day} Tk`, `${s.internet_tk_day} Tk`, `${s.tk_per_rx} Tk`]),
    [1200, 1700, 1600, 1600, 1500, PAGE_W - 7600]),
  caption('Table 5. Cost per prescription by number of doctors.'),
  bullet([b('Hardware dominates '), `(${Math.round(sc[25].hardware_tk_day / sc[25].total_tk_day * 100)}% of the daily cost at 25 doctors). Electricity is about ${sc[25].electricity_tk_per_rx} Tk per prescription.`]),
  bullet([b('Break-even: '), `the cost stays under 10 Tk from ${C.breakeven_rx_per_day} prescriptions a day (about ${Math.ceil(C.breakeven_rx_per_day / A.rx_per_doctor_per_day)} doctors at ${A.rx_per_doctor_per_day} prescriptions each).`]),
  bullet([b('Worst case '), `(PC 1,000,000 Tk over 2 years, electricity 15 Tk/kWh, 20 prescriptions per doctor): ${C.worst_case.map(w => `${w.tk_per_rx} Tk with ${w.doctors} doctors`).join(', ')}. Still under 10 Tk.`]),
  bullet([b('Not included: '), 'staff time, cooling, backup power (UPS), and the GPU being unavailable for training while it serves the pilot.']),

  h1('7. Accuracy under load'),
  p(`Speed did not cost accuracy. On the same 150 prescriptions (130 known errors), previous and tuned serving caught ${M.prev30.caught} and ${M.tuned30.caught} errors; after this week\'s false-alert fixes the tuned server catches ${M.final30.caught} with 19 false alerts (from 50). Answers were scored strictly: an error counts only when an alert names its line and is the right kind (docs/weekly_report_W01_W02.md).`),

  h1('8. Limits and next steps'),
  bullet('Synthetic prescriptions and a compressed writing pace; the real pilot will give real waits and load.'),
  bullet('Doctor capacity is derived from measured throughput and an assumed clinic pace (4–6 minutes per prescription); confirm with the pilot\'s own logs.'),
  bullet('Cost inputs are assumptions until replaced with the actual PC price, tariff and internet plan.'),
  bullet('Whole-PC power was not measured at the wall; a plug-in power meter would replace the 120 W estimate.'),
  bullet('Next (W03): T03.2 "never block the doctor" (timeout and fallback when the model is slow or down) and T03.1 API contract v1.'),
  spacer(),
  p([b('Sources in the repository: '), 'docs/vllm_tuning_report.md, docs/pilot30_report.md, docs/weekly_report_W01_W02.md, benchmark/results/tuning/, benchmark/results/pilot30/, docs/scalability/ (measured.json, cost.json, cost_model.py).'], { run: { size: 18, color: INK2 } }),
];

const doc = new Document({
  creator: 'Tanim', title: 'PrescribeX Scalability Report v1', description: 'Plan task T02.3',
  styles: {
    default: { document: { run: { font: FONT, size: 22, color: INK } } },
    paragraphStyles: [
      { id: 'Title', name: 'Title', basedOn: 'Normal', run: { font: FONT, size: 48, bold: true, color: HEAD }, paragraph: { spacing: { before: 0, after: 120 }, keepNext: true } },
      { id: 'Heading1', name: 'Heading 1', basedOn: 'Normal', next: 'Normal', quickFormat: true, run: { font: FONT, size: 32, bold: true, color: HEAD }, paragraph: { spacing: { before: 360, after: 120 }, keepNext: true, outlineLevel: 0 } },
      { id: 'Heading2', name: 'Heading 2', basedOn: 'Normal', next: 'Normal', quickFormat: true, run: { font: FONT, size: 26, bold: true, color: HEAD }, paragraph: { spacing: { before: 240, after: 100 }, keepNext: true, outlineLevel: 1 } },
    ],
  },
  numbering: { config: [{ reference: 'bullets', levels: [{ level: 0, format: LevelFormat.BULLET, text: '•', alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 540, hanging: 270 } } } }] }] },
  features: { updateFields: true },
  sections: [{
    properties: { page: { margin: { top: 1134, bottom: 1134, left: 1134, right: 1134 } } },
    footers: { default: new Footer({ children: [new Paragraph({ alignment: AlignmentType.RIGHT, children: [
      new TextRun({ text: 'PrescribeX Scalability Report v1  ·  page ', color: INK2, size: 16 }),
      new TextRun({ children: [PageNumber.CURRENT], color: INK2, size: 16 })] })] }) },
    children,
  }],
});

Packer.toBuffer(doc).then(buf => { fs.writeFileSync(OUT, buf); console.log('wrote', OUT); });
