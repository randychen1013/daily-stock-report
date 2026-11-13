import fs from 'node:fs/promises';
import path from 'node:path';
import { SpreadsheetFile, Workbook } from '@oai/artifact-tool';
import { prepareWorkbook } from './model.mjs';
import { prepareMvpWorkbook } from './mvp-model.mjs';

const [inputPath, outputPath, metadataPath, mode] = process.argv.slice(2);
if (!inputPath || !outputPath || !outputPath.endsWith('.xlsx') || (mode && mode !== '--mvp')) {
  throw new Error('Usage: render.mjs input.json output.xlsx [metadata.json] [--mvp]');
}
if ((await fs.stat(inputPath)).size > 64 * 1024 * 1024) throw new Error('Input exceeds 64 MiB');
const source = JSON.parse(await fs.readFile(inputPath, 'utf8'));
const metadata = metadataPath ? JSON.parse(await fs.readFile(metadataPath, 'utf8')) : {};
const model = mode === '--mvp' ? prepareMvpWorkbook(source, metadata) : prepareWorkbook(source, metadata);
await fs.mkdir(path.dirname(outputPath), {recursive: true, mode: 0o700});
const workbook = Workbook.create();
const widths = [18, 25, 19, 14, 14, 14, 14, 12, 12, 12, 18, 25, 27, 24, 17, 20, 21, 52, 27];
const summaries = [];
for (const market of model.markets) {
  const sheet = workbook.worksheets.add(market.sheetName);
  sheet.showGridLines = false;
  sheet.tabColor = '#243B53';
  const last = 6 + market.rows.length;
  const endColumn = market.headers.length === 19 ? 'S' : 'R';
  const used = sheet.getRange(`A1:${endColumn}${last}`);
  used.format.font = {name: 'Arial', size: 11, color: '#1F2937'};
  used.format.verticalAlignment = 'center';
  for (let i = 0; i < market.headers.length; i++) {
    sheet.getRangeByIndexes(0, i, last, 1).format.columnWidth = widths[i];
  }
  sheet.getRange(`A1:${endColumn}1`).format.rowHeight = 10;
  sheet.getRange('A2').values = [[market.title]];
  sheet.getRange(`A2:${endColumn}2`).format.font = {name: 'Arial', size: 18, bold: true, color: '#243B53'};
  sheet.getRange(`A2:${endColumn}2`).format.rowHeight = 31;
  sheet.getRange(`A2:${endColumn}2`).format.borders = {bottom: {style: 'thin', color: '#A8B8C8'}};
  sheet.getRange('A3:N3').values = [['行情日', market.asOfDate, null, '基準', market.benchmark,
    null, '股票數', market.stockCount, null, '全市場PR已排名', market.rankedCount, null, '價格口徑', market.priceBasisLabel ?? model.priceBasisLabel]];
  sheet.getRange('B3').setNumberFormat('yyyy-mm-dd');
  sheet.getRange(`A3:${endColumn}5`).format.rowHeight = 23;
  sheet.getRange('A4:B4').values = [['資料狀態', market.scopeLabel ?? model.scopeLabel]];
  sheet.getRange('B4').format.font = {name: 'Arial', size: 11, bold: true, color: '#9A3412'};
  sheet.getRange('A5:B5').values = [['計算說明', market.explanation ?? `股價／均線單位：${market.currency}。PR依可用期間計算。63／252為交易日近似。比較使用未四捨五入值。`]];
  sheet.getRange(`A5:${endColumn}5`).format.font = {name: 'Arial', size: 10, color: '#52616B'};
  const address = `A6:${endColumn}${last}`;
  sheet.getRange(address).values = [market.headers, ...market.rows];
  const table = sheet.tables.add(address, true, `Verification${market.sheetName === '台股' ? 'TW' : 'US'}`);
  table.style = 'TableStyleMedium2';
  table.showFilterButton = true;
  const header = sheet.getRange(`A6:${endColumn}6`);
  header.format = {fill: '#243B53', font: {name: 'Arial', size: 11, bold: true, color: '#FFFFFF'},
    horizontalAlignment: 'center', verticalAlignment: 'center', wrapText: true, rowHeight: 43};
  const body = sheet.getRange(`A7:${endColumn}${last}`);
  body.format.rowHeight = 25;
  sheet.getRange(`D7:G${last}`).setNumberFormat('#,##0.0000');
  sheet.getRange(`D7:G${last}`).format.horizontalAlignment = 'right';
  sheet.getRange(`H7:K${last}`).format.horizontalAlignment = 'center';
  sheet.getRange(`K7:K${last}`).setNumberFormat('0');
  sheet.getRange(`N7:N${last}`).setNumberFormat('yyyy-mm-dd');
  sheet.getRange(`N7:Q${last}`).format.horizontalAlignment = 'center';
  sheet.getRange(`R7:R${last}`).format.wrapText = true;
  if (endColumn === 'S') {
    sheet.getRange(`S7:S${last}`).setNumberFormat('0');
    sheet.getRange(`S7:S${last}`).format.horizontalAlignment = 'center';
  }
  body.format.autofitRows();
  body.conditionalFormats.add('containsText', {text: '資料不足', format: {fill: '#FFF3D6', font: {color: '#8A4B08'}}});
  sheet.freezePanes.freezeRows(6);
  sheet.freezePanes.freezeColumns(2);
  summaries.push({sheet: market.sheetName, stocks: market.rows.length, table_range: address});
}
workbook.recalculate();
const previewDirectory = path.join(path.dirname(outputPath), 'previews');
await fs.mkdir(previewDirectory, {recursive: true, mode: 0o700});
for (const market of model.markets) {
  const endColumn = market.headers.length === 19 ? 'S' : 'R';
  const inspection = await workbook.inspect({kind: 'table', range: `${market.sheetName}!A6:${endColumn}10`,
    include: 'values,formulas', tableMaxRows: 5, tableMaxCols: market.headers.length, maxChars: 4000});
  await fs.writeFile(path.join(previewDirectory, `${market.sheetName}-inspect.ndjson`), inspection.ndjson, {mode: 0o600});
  const preview = await workbook.render({sheetName: market.sheetName, range: `A1:${endColumn}13`, scale: 1.4, format: 'png'});
  await fs.writeFile(path.join(previewDirectory, `${market.sheetName}.png`), new Uint8Array(await preview.arrayBuffer()), {mode: 0o600});
}
const errors = await workbook.inspect({kind: 'match', searchTerm: '#REF!|#DIV/0!|#VALUE!|#NAME\\?|#NUM!|#NULL!',
  options: {useRegex: true, maxResults: 20}, maxChars: 2000});
await fs.writeFile(path.join(previewDirectory, 'error-scan.ndjson'), errors.ndjson, {mode: 0o600});
const output = await SpreadsheetFile.exportXlsx(workbook);
await output.save(outputPath);
await fs.chmod(outputPath, 0o600);
process.stdout.write(JSON.stringify({status: 'exported', is_demo: source.is_demo, sheets: summaries}) + '\n');
