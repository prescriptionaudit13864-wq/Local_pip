// Charts for the T02.3 scalability report (Word version): SVG drawn here, rasterised to PNG with sharp.
//   node docs/scalability/build_charts.js        (needs sharp; reads measured.json and cost.json)
// Palette: validated two-series pair (dataviz reference, light): previous = blue, tuned = orange.
const fs = require('fs');
const path = require('path');
const sharp = require('sharp');

const HERE = __dirname;
const M = JSON.parse(fs.readFileSync(path.join(HERE, 'measured.json'), 'utf8'));
const C = JSON.parse(fs.readFileSync(path.join(HERE, 'cost.json'), 'utf8'));
const OUT = path.join(HERE, 'charts');
fs.mkdirSync(OUT, { recursive: true });

const PREV = '#2a78d6', TUNED = '#eb6834', INK = '#0b0b0b', INK2 = '#52514e', GRID = '#e4e3df', SURF = '#ffffff';
const W = 640, H = 340, PAD = { l: 56, r: 20, t: 52, b: 44 };
const esc = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;');

function niceMax(v) {
  const p = Math.pow(10, Math.floor(Math.log10(v)));
  for (const m of [1, 2, 2.5, 5, 10]) if (m * p >= v) return m * p;
  return 10 * p;
}

// Grouped (or single-series) bar chart with value labels, recessive grid and an optional reference line.
function bars({ title, unit, cats, series, fmt = (v) => v.toFixed(1), ref }) {
  const max = niceMax(Math.max(...series.flatMap(s => s.values), ref ? ref.value : 0) * 1.15);
  const pw = W - PAD.l - PAD.r, ph = H - PAD.t - PAD.b;
  const y = (v) => PAD.t + ph - (v / max) * ph;
  const groupW = pw / cats.length;
  const barW = Math.min(64, (groupW * 0.62) / series.length);
  let svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}" font-family="Arial, Helvetica, sans-serif">`;
  svg += `<rect width="${W}" height="${H}" fill="${SURF}"/>`;
  svg += `<text x="${PAD.l - 44}" y="22" font-size="15" font-weight="bold" fill="${INK}">${esc(title)}</text>`;
  for (let i = 0; i <= 4; i++) {
    const v = (max / 4) * i, yy = y(v);
    svg += `<line x1="${PAD.l}" x2="${W - PAD.r}" y1="${yy}" y2="${yy}" stroke="${GRID}" stroke-width="1"/>`;
    svg += `<text x="${PAD.l - 8}" y="${yy + 4}" font-size="11" fill="${INK2}" text-anchor="end">${+v.toFixed(2)}</text>`;
  }
  svg += `<text x="14" y="${PAD.t + ph / 2}" font-size="11" fill="${INK2}" transform="rotate(-90 14 ${PAD.t + ph / 2})" text-anchor="middle">${esc(unit)}</text>`;
  cats.forEach((c, i) => {
    const gx = PAD.l + groupW * i + groupW / 2;
    const total = barW * series.length + 2 * (series.length - 1);
    series.forEach((s, k) => {
      const v = s.values[i];
      const x = gx - total / 2 + k * (barW + 2);
      const top = y(v), h = PAD.t + ph - top;
      const r = Math.min(4, h);
      svg += `<path d="M${x},${PAD.t + ph} V${top + r} Q${x},${top} ${x + r},${top} H${x + barW - r} Q${x + barW},${top} ${x + barW},${top + r} V${PAD.t + ph} Z" fill="${s.color}"/>`;
      svg += `<text x="${x + barW / 2}" y="${top - 6}" font-size="12" fill="${INK}" text-anchor="middle">${esc(fmt(v))}</text>`;
    });
    svg += `<text x="${gx}" y="${H - PAD.b + 20}" font-size="12" fill="${INK2}" text-anchor="middle">${esc(c)}</text>`;
  });
  svg += `<line x1="${PAD.l}" x2="${W - PAD.r}" y1="${PAD.t + ph}" y2="${PAD.t + ph}" stroke="${INK2}" stroke-width="1"/>`;
  if (ref) {
    svg += `<line x1="${PAD.l}" x2="${W - PAD.r}" y1="${y(ref.value)}" y2="${y(ref.value)}" stroke="${INK2}" stroke-width="1.5" stroke-dasharray="6 4"/>`;
    svg += `<text x="${W - PAD.r}" y="${y(ref.value) - 6}" font-size="11" fill="${INK2}" text-anchor="end">${esc(ref.label)}</text>`;
  }
  if (series.length > 1) {   // legend for two or more series (values are also labelled on the bars)
    let lx = PAD.l;
    series.forEach(s => {
      svg += `<rect x="${lx}" y="32" width="12" height="12" rx="2" fill="${s.color}"/>`;
      svg += `<text x="${lx + 18}" y="42" font-size="12" fill="${INK2}">${esc(s.name)}</text>`;
      lx += 30 + s.name.length * 7;
    });
  }
  return svg + '</svg>';
}

const two = (a, b) => [{ name: 'Previous (bf16)', color: PREV, values: a }, { name: 'Tuned (FP8)', color: TUNED, values: b }];
const charts = {
  wait: bars({ title: 'Median wait per section (both checks)', unit: 'seconds', cats: ['20 doctors', '30 doctors'],
    series: two([M.prev20.p50, M.prev30.p50], [M.tuned20.p50, M.tuned30.p50]), fmt: v => v.toFixed(1) + ' s' }),
  wait_p95: bars({ title: 'Slowest 5% of section checks', unit: 'seconds', cats: ['20 doctors', '30 doctors'],
    series: two([M.prev20.p95, M.prev30.p95], [M.tuned20.p95, M.tuned30.p95]), fmt: v => v.toFixed(1) + ' s' }),
  throughput: bars({ title: 'Section checks finished per minute', unit: 'checks per minute', cats: ['20 doctors', '30 doctors'],
    series: two([M.prev20.per_min, M.prev30.per_min], [M.tuned20.per_min, M.tuned30.per_min]), fmt: v => v.toFixed(0) }),
  final_check: bars({ title: 'Final check: all 30 doctors press at once', unit: 'seconds', cats: ['Median doctor', 'Last doctor'],
    series: two([M.final_burst_previous.median_s, M.final_burst_previous.last_s], [M.final_burst_tuned_fp8.median_s, M.final_burst_tuned_fp8.last_s]),
    fmt: v => v.toFixed(0) + ' s' }),
  energy: bars({ title: 'GPU energy per prescription', unit: 'Wh', cats: ['20 doctors', '30 doctors'],
    series: two([M.prev20.wh_per_rx, M.prev30.wh_per_rx], [M.tuned20.wh_per_rx, M.tuned30.wh_per_rx]), fmt: v => v.toFixed(2) + ' Wh' }),
  cost: bars({ title: 'Cost per prescription, one RTX 5090 PC', unit: 'Taka', cats: C.scenarios.map(s => `${s.doctors} doctors`),
    series: [{ name: 'Cost', color: PREV, values: C.scenarios.map(s => s.tk_per_rx) }], fmt: v => v.toFixed(2) + ' Tk',
    ref: { value: 10, label: '10 Tk limit' } }),
};

(async () => {
  for (const [name, svg] of Object.entries(charts)) {
    fs.writeFileSync(path.join(OUT, `${name}.svg`), svg);
    await sharp(Buffer.from(svg), { density: 192 }).png().toFile(path.join(OUT, `${name}.png`));
  }
  console.log('charts:', Object.keys(charts).join(', '));
})();
