/* Build CareMemory's user-facing Excel artifacts with @oai/artifact-tool. */
import fs from "node:fs/promises";
import path from "node:path";
import { SpreadsheetFile, Workbook } from "@oai/artifact-tool";

const [mode, target] = process.argv.slice(2);
if (!['generated', 'run'].includes(mode) || !target) throw new Error('Usage: build_workbooks.mjs generated|run <directory>');
const navy = '#17365D', teal = '#0F766E', pale = '#EAF4F4', border = '#D9E2F3';
const readJson = async (file) => JSON.parse(await fs.readFile(file, 'utf8'));
const readJsonl = async (file) => (await fs.readFile(file, 'utf8')).split(/\r?\n/).filter(Boolean).map(JSON.parse);
const toText = (value) => value === null || value === undefined ? '' : typeof value === 'object' ? JSON.stringify(value) : value;

function flatten(row) {
  const out = {};
  for (const [key, value] of Object.entries(row || {})) {
    if (value && typeof value === 'object' && !Array.isArray(value)) {
      for (const [subKey, subValue] of Object.entries(value)) out[`${key}.${subKey}`] = toText(subValue);
    } else out[key] = toText(value);
  }
  return out;
}
function columnName(number) { let text = ''; while (number > 0) { number--; text = String.fromCharCode(65 + number % 26) + text; number = Math.floor(number / 26); } return text; }

async function saveTableWorkbook(output, title, sheets) {
  const workbook = Workbook.create();
  for (const {name, rows} of sheets) {
    const sheet = workbook.worksheets.add(name.slice(0, 31)); sheet.showGridLines = false;
    const flat = rows.map(flatten); const headers = [...new Set(flat.flatMap(Object.keys))];
    sheet.getRange('A1').values = [[title]];
    const lastCol = columnName(Math.max(headers.length, 1));
    sheet.getRange(`A1:${lastCol}1`).merge();
    sheet.getRange('A1').format = {fill: navy, font: {bold: true, color: '#FFFFFF', size: 14}, horizontalAlignment: 'left'};
    if (headers.length) {
      sheet.getRangeByIndexes(2, 0, 1, headers.length).values = [headers];
      sheet.getRangeByIndexes(2, 0, 1, headers.length).format = {fill: teal, font: {bold: true, color: '#FFFFFF'}, wrapText: true};
      const matrix = flat.map(row => headers.map(header => row[header] ?? ''));
      if (matrix.length) sheet.getRangeByIndexes(3, 0, matrix.length, headers.length).values = matrix;
      const table = sheet.tables.add(`A3:${lastCol}${Math.max(3, 3 + matrix.length)}`, true, `${name.replace(/\W/g, '') || 'Data'}Table`);
      table.style = 'TableStyleMedium2';
      sheet.getRange(`A3:${lastCol}${Math.max(3, 3 + matrix.length)}`).format.wrapText = true;
      sheet.getRange(`A3:${lastCol}${Math.max(3, 3 + matrix.length)}`).format.borders = {preset: 'all', style: 'thin', color: border};
      sheet.getRange(`A:${lastCol}`).format.columnWidth = 18;
      sheet.getRange(`A3:${lastCol}3`).format.rowHeight = 30;
      sheet.freezePanes.freezeRows(3);
    }
  }
  const check = await workbook.inspect({kind: 'workbook,sheet,table,formula', maxChars: 3000, tableMaxRows: 4, tableMaxCols: 8});
  if (String(check.ndjson || check).includes('#REF!')) throw new Error(`Formula error in ${output}`);
  for (const sheet of sheets) {
    const preview = await workbook.render({sheetName: sheet.name.slice(0, 31), autoCrop: 'all', scale: 1, format: 'png'});
    await fs.writeFile(`${output}.${sheet.name}.png`, new Uint8Array(await preview.arrayBuffer()));
  }
  const file = await SpreadsheetFile.exportXlsx(workbook); await file.save(output);
}

async function buildGenerated(dir) {
  const profiles = await readJson(path.join(dir, 'profiles.json'));
  await saveTableWorkbook(path.join(dir, 'profiles.xlsx'), 'CareMemory Resident Profiles', [
    {name: 'Profiles', rows: profiles.map(({care_plan, ...rest}) => rest)},
    {name: 'CarePlan', rows: profiles.flatMap(profile => profile.care_plan.map(task => ({resident_id: profile.resident_id, display_name: profile.display_name, ...task})))}
  ]);
  await saveTableWorkbook(path.join(dir, 'observations.xlsx'), 'CareMemory Raw Observations', [{name: 'Observations', rows: await readJsonl(path.join(dir, 'observations.jsonl'))}]);
  const truth = await readJson(path.join(dir, 'ground_truth.json'));
  await saveTableWorkbook(path.join(dir, 'ground_truth.xlsx'), 'CareMemory Evaluation-only Labels', [{name: 'GroundTruth', rows: Object.entries(truth.residents).flatMap(([resident_id, record]) => (record.expected_trends || []).map(trend => ({resident_id, ...trend})).concat(record.expected_follow_up ? [{resident_id, kind: 'follow_up', ...record.expected_follow_up}] : []))}]);
}

async function buildDashboard(dir) {
  const get = async (file) => { try { return file.endsWith('.jsonl') ? await readJsonl(path.join(dir, file)) : await readJson(path.join(dir, file)); } catch { return []; } };
  const states = (await get('daily_states.jsonl')).length ? await get('daily_states.jsonl') : await get('rule_daily_states.jsonl');
  const trends = (await get('llm_trends.jsonl')).length ? await get('llm_trends.jsonl') : await get('rule_trends.jsonl');
  const tasks = (await get('llm_follow_ups.json')).length ? await get('llm_follow_ups.json') : await get('rule_follow_ups.json');
  const evaluation = await get('evaluation.json');
  const workbook = Workbook.create(); const overview = workbook.worksheets.add('Overview'); overview.showGridLines = false;
  // Create these before formulas refer to them; artifact-tool requires stable sheet ids.
  for (const name of ['DailyStateData', 'TrendData', 'FollowUpData']) workbook.worksheets.add(name);
  overview.getRange('A1:H1').merge(); overview.getRange('A1').values = [['CareMemory Research Dashboard']]; overview.getRange('A1:H1').format = {fill: navy, font: {bold: true, color: '#FFFFFF', size: 16}};
  overview.getRange('A3:B8').values = [['Run ID', path.basename(dir)], ['Daily states', states.length], ['Trend candidates', trends.length], ['Follow-up candidates', tasks.length], ['LLM event evidence rate', evaluation.llm_event_evidence_pass_rate ?? ''], ['Forbidden conclusions', evaluation.forbidden_conclusion_count ?? '']];
  overview.getRange('A3:A8').format = {fill: teal, font: {bold: true, color: '#FFFFFF'}}; overview.getRange('A3:B8').format.borders = {preset: 'all', style: 'thin', color: border};
  overview.getRange('A:A').format.columnWidth = 25; overview.getRange('B:B').format.columnWidth = 18; overview.getRange('D:E').format.columnWidth = 18;
  overview.getRange('D3:E6').values = [['Metric', 'Formula'], ['States', ''], ['Trends', ''], ['Follow-ups', '']];
  overview.getRange('E4:E6').formulas = [[`=ROWS(DailyStateData!A4:A${Math.max(4, states.length + 3)})`], [`=ROWS(TrendData!A4:A${Math.max(4, trends.length + 3)})`], [`=ROWS(FollowUpData!A4:A${Math.max(4, tasks.length + 3)})`]];
  overview.getRange('D3:E3').format = {fill: teal, font: {bold: true, color: '#FFFFFF'}};
  const chart = overview.charts.add('bar', overview.getRange('D3:E6')); chart.title = 'Candidate artifact counts'; chart.hasLegend = false; chart.setPosition('G3', 'N18');
  const addData = (name, rows) => { const sheet = workbook.worksheets.getItem(name); sheet.showGridLines = false; const flat = rows.map(flatten); const headers = [...new Set(flat.flatMap(Object.keys))]; if (!headers.length) { sheet.getRange('A1').values = [['No rows generated yet']]; return; } sheet.getRangeByIndexes(2, 0, 1, headers.length).values = [headers]; sheet.getRangeByIndexes(2, 0, 1, headers.length).format = {fill: teal, font: {bold: true, color: '#FFFFFF'}}; if (flat.length) sheet.getRangeByIndexes(3, 0, flat.length, headers.length).values = flat.map(row => headers.map(key => row[key] ?? '')); sheet.freezePanes.freezeRows(3); sheet.getRange(`A1:${columnName(headers.length)}`).format.columnWidth = 17; };
  addData('DailyStateData', states); addData('TrendData', trends); addData('FollowUpData', tasks);
  const check = await workbook.inspect({kind: 'workbook,sheet,formula,drawing', maxChars: 4000}); if (String(check.ndjson || check).includes('#REF!')) throw new Error('Dashboard formula error');
  for (const name of ['Overview', 'DailyStateData', 'TrendData', 'FollowUpData']) { const preview = await workbook.render({sheetName: name, autoCrop: 'all', scale: 1, format: 'png'}); await fs.writeFile(path.join(dir, `research_dashboard.${name}.png`), new Uint8Array(await preview.arrayBuffer())); }
  const out = await SpreadsheetFile.exportXlsx(workbook); await out.save(path.join(dir, 'research_dashboard.xlsx'));
}

async function buildRun(dir) {
  const files = (await fs.readdir(dir)).filter(file => /\.(json|jsonl)$/.test(file) && file !== 'run_manifest.json');
  for (const file of files) {
    const rows = file.endsWith('.jsonl') ? await readJsonl(path.join(dir, file)) : await readJson(path.join(dir, file));
    await saveTableWorkbook(path.join(dir, file.replace(/\.jsonl?$/, '.xlsx')), `CareMemory ${file.replace(/\.jsonl?$/, '')}`, [{name: 'Data', rows: Array.isArray(rows) ? rows : [rows]}]);
  }
  await buildDashboard(dir);
}

if (mode === 'generated') await buildGenerated(target); else await buildRun(target);
console.log(`Excel files built for ${target}`);
