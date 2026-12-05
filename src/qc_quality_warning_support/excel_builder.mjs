import fs from "node:fs/promises";
import { FileBlob, SpreadsheetFile, Workbook } from "@oai/artifact-tool";


if (process.argv[2] === "--inspect") {
  const inputPath = process.argv[3];
  if (!inputPath) {
    throw new Error("缺少需要检查的 Excel 路径");
  }
  const input = await FileBlob.load(inputPath);
  const savedWorkbook = await SpreadsheetFile.importXlsx(input);
  const summary = await savedWorkbook.inspect({
    kind: "workbook,sheet,table",
    maxChars: 10000,
    tableMaxRows: 8,
    tableMaxCols: 8,
    tableMaxCellChars: 80,
  });
  const errors = await savedWorkbook.inspect({
    kind: "match",
    searchTerm: "#REF!|#DIV/0!|#VALUE!|#NAME\\?|#N/A|#NUM!|#NULL!|#SPILL!|#CALC!",
    options: { useRegex: true, maxResults: 100 },
    summary: "saved workbook formula error scan",
  });
  console.log(summary.ndjson);
  console.log(errors.ndjson);
  process.exit(0);
}


let inputText = "";
for await (const chunk of process.stdin) {
  inputText += chunk;
}
const report = JSON.parse(inputText);
const outputPath = process.argv[2];

if (!outputPath) {
  throw new Error("缺少 Excel 输出路径");
}

const workbook = Workbook.create();
const countSheet = workbook.worksheets.add("数量变化");
const accuracySheet = workbook.worksheets.add("准确率");
const fontName = "Arial";
const headerRow = 6;
const firstDataRow = headerRow + 1;
const lastDataRow = headerRow + report.rows.length;


function setCommonLayout(sheet, title, context, sourceText, lastColumn) {
  sheet.showGridLines = false;
  sheet.getRange(`A1:${lastColumn}${lastDataRow}`).format.font = {
    name: fontName,
    size: 10,
    color: "#1F2937",
  };

  sheet.getRange("A2").values = [[title]];
  sheet.getRange("A2").format.font = {
    name: fontName,
    size: 14,
    bold: true,
    color: "#1F2937",
  };
  sheet.getRange(`A2:${lastColumn}2`).format.borders = {
    bottom: { style: "thin", color: "#9CA3AF" },
  };

  sheet.getRange("A3").values = [[context]];
  sheet.getRange("A4").values = [[sourceText]];
  sheet.getRange(`A3:${lastColumn}4`).format.font = {
    name: fontName,
    size: 9,
    italic: true,
    color: "#4B5563",
  };

  sheet.getRange(`A${headerRow}:${lastColumn}${headerRow}`).format = {
    fill: "#1F4E78",
    font: { name: fontName, size: 10, bold: true, color: "#FFFFFF" },
    horizontalAlignment: "center",
    verticalAlignment: "center",
    borders: {
      insideVertical: { style: "thin", color: "#FFFFFF" },
      bottom: { style: "thin", color: "#1F4E78" },
    },
  };
  sheet.getRange(`A${firstDataRow}:${lastColumn}${lastDataRow}`).format.verticalAlignment = "center";
  sheet.freezePanes.freezeRows(headerRow);
  sheet.freezePanes.freezeColumns(1);
}


const windowContext =
  `D-2：${report.windows[0]}；D-1：${report.windows[1]}；` +
  `最新日：${report.windows[2]}`;
const sourceText =
  `生成时间：${report.generatedAt}；排除会话类型：${report.excludedSession}；` +
  `数据来源：${report.source}`;


const countHeaders = [
  "质检项",
  "D-2",
  "D-1",
  "最新日",
  "前两日均值",
  "差值",
  "波动状态",
];
const countRows = report.rows.map((row) => [
  row.name,
  row.counts[0],
  row.counts[1],
  row.counts[2],
  row.previousAverage,
  row.change,
  row.anomaly,
]);
countSheet.getRange(`A${headerRow}:G${lastDataRow}`).values = [
  countHeaders,
  ...countRows,
];
const countTable = countSheet.tables.add(
  `A${headerRow}:G${lastDataRow}`,
  true,
  "CountChangeTable",
);
countTable.style = "TableStyleMedium2";
setCommonLayout(
  countSheet,
  "质检项数量变化",
  windowContext,
  sourceText,
  "G",
);
countSheet.tabColor = "#1F4E78";
countSheet.getRange(`B${firstDataRow}:D${lastDataRow}`).format.numberFormat = "#,##0";
countSheet.getRange(`E${firstDataRow}:F${lastDataRow}`).format.numberFormat = "#,##0.0";
countSheet.getRange(`A${firstDataRow}:A${lastDataRow}`).format.horizontalAlignment = "left";
countSheet.getRange(`B${firstDataRow}:F${lastDataRow}`).format.horizontalAlignment = "right";
countSheet.getRange(`G${firstDataRow}:G${lastDataRow}`).format.horizontalAlignment = "center";
countSheet.getRange(`A1:A${lastDataRow}`).format.columnWidth = 44;
countSheet.getRange(`B1:D${lastDataRow}`).format.columnWidth = 12;
countSheet.getRange(`E1:F${lastDataRow}`).format.columnWidth = 14;
countSheet.getRange(`G1:G${lastDataRow}`).format.columnWidth = 16;
countSheet.getRange(`G${firstDataRow}:G${lastDataRow}`).conditionalFormats.add(
  "containsText",
  {
    text: "异常",
    format: { fill: "#FDE9E7", font: { bold: true, color: "#B91C1C" } },
  },
);


const accuracyHeaders = [
  "质检项",
  "三日模型不合规",
  "人工不合规",
  "人工合规",
  "已复检量",
  "准确率",
  "状态",
];
const accuracyRows = report.rows.map((row) => [
  row.name,
  row.counts[0] + row.counts[1] + row.counts[2],
  row.manualBad,
  row.manualGood,
  row.reviewed,
  row.accuracy,
  row.accuracyStatus,
]);
accuracySheet.getRange(`A${headerRow}:G${lastDataRow}`).values = [
  accuracyHeaders,
  ...accuracyRows,
];
const accuracyTable = accuracySheet.tables.add(
  `A${headerRow}:G${lastDataRow}`,
  true,
  "AccuracyTable",
);
accuracyTable.style = "TableStyleMedium2";
setCommonLayout(
  accuracySheet,
  "质检项准确率",
  windowContext,
  sourceText + `；预警口径：已复检量≥${report.minimumReviewed}且准确率<60%`,
  "G",
);
accuracySheet.tabColor = "#5B9BD5";
accuracySheet.getRange(`B${firstDataRow}:E${lastDataRow}`).format.numberFormat = "#,##0";
accuracySheet.getRange(`F${firstDataRow}:F${lastDataRow}`).format.numberFormat = "0.0%";
accuracySheet.getRange(`A${firstDataRow}:A${lastDataRow}`).format.horizontalAlignment = "left";
accuracySheet.getRange(`B${firstDataRow}:F${lastDataRow}`).format.horizontalAlignment = "right";
accuracySheet.getRange(`G${firstDataRow}:G${lastDataRow}`).format.horizontalAlignment = "center";
accuracySheet.getRange(`A1:A${lastDataRow}`).format.columnWidth = 44;
accuracySheet.getRange(`B1:E${lastDataRow}`).format.columnWidth = 15;
accuracySheet.getRange(`F1:F${lastDataRow}`).format.columnWidth = 12;
accuracySheet.getRange(`G1:G${lastDataRow}`).format.columnWidth = 18;
accuracySheet.getRange(`G${firstDataRow}:G${lastDataRow}`).conditionalFormats.add(
  "containsText",
  {
    text: "低于60%预警",
    format: { fill: "#FDE9E7", font: { bold: true, color: "#B91C1C" } },
  },
);
accuracySheet.getRange(`G${firstDataRow}:G${lastDataRow}`).conditionalFormats.add(
  "containsText",
  {
    text: "样本不足",
    format: { fill: "#FFF2CC", font: { color: "#8A5A00" } },
  },
);
accuracySheet.getRange(`G${firstDataRow}:G${lastDataRow}`).conditionalFormats.add(
  "containsText",
  {
    text: "待标注",
    format: { fill: "#E5E7EB", font: { color: "#4B5563" } },
  },
);


workbook.recalculate();

const countCheck = await workbook.inspect({
  kind: "table",
  range: `数量变化!A2:G${lastDataRow}`,
  include: "values,formulas",
  tableMaxRows: 12,
  tableMaxCols: 7,
});
const accuracyCheck = await workbook.inspect({
  kind: "table",
  range: `准确率!A2:G${lastDataRow}`,
  include: "values,formulas",
  tableMaxRows: 12,
  tableMaxCols: 7,
});
const errorCheck = await workbook.inspect({
  kind: "match",
  searchTerm: "#REF!|#DIV/0!|#VALUE!|#NAME\\?|#N/A|#NUM!|#NULL!|#SPILL!|#CALC!",
  options: { useRegex: true, maxResults: 100 },
  summary: "final formula error scan",
});

if (process.env.QC_EXCEL_VERIFY === "1") {
  console.log(countCheck.ndjson);
  console.log(accuracyCheck.ndjson);
  console.log(errorCheck.ndjson);
}

const previewDir = process.env.QC_EXCEL_PREVIEW_DIR;
if (previewDir) {
  await fs.mkdir(previewDir, { recursive: true });
  for (const sheetName of ["数量变化", "准确率"]) {
    const preview = await workbook.render({
      sheetName,
      range: `A1:G${Math.min(lastDataRow, 30)}`,
      scale: 1,
      format: "png",
    });
    const previewBytes = new Uint8Array(await preview.arrayBuffer());
    await fs.writeFile(`${previewDir}/${sheetName}.png`, previewBytes);
  }
}

const output = await SpreadsheetFile.exportXlsx(workbook);
await output.save(outputPath);

console.log(JSON.stringify({
  outputPath,
  sheetNames: ["数量变化", "准确率"],
  rowCount: report.rows.length,
}));
