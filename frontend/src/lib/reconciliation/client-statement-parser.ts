import { parseSpreadsheetFileToRows } from "@/lib/import/spreadsheet-parser";

export interface ClientParsedStatementPayload {
  client_parsed: true;
  original_filename: string;
  content_type: string;
  file_size: number;
  file_hash: string;
  headers: string[];
  rows: string[][];
  worksheet_name: string;
  available_worksheets: string[];
  warnings: string[];
  date_format_hint?: string;
}

async function computeSha256Hex(buffer: ArrayBuffer): Promise<string> {
  const hashBuffer = await crypto.subtle.digest("SHA-256", buffer);
  return Array.from(new Uint8Array(hashBuffer))
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

function normalizeCell(val: unknown): string {
  if (val === null || val === undefined) return "";
  if (val instanceof Date && !Number.isNaN(val.getTime())) {
    const y = val.getFullYear();
    const m = String(val.getMonth() + 1).padStart(2, "0");
    const d = String(val.getDate()).padStart(2, "0");
    return `${y}-${m}-${d}`;
  }
  return String(val).trim();
}

async function parsePdfToTable(buffer: ArrayBuffer): Promise<{
  headers: string[];
  rows: string[][];
  warnings: string[];
}> {
  // @ts-ignore - pdfjs-dist ESM bundle
  const pdfjs = await import("pdfjs-dist/build/pdf.mjs");
  if (typeof window !== "undefined" && !pdfjs.GlobalWorkerOptions.workerSrc) {
    pdfjs.GlobalWorkerOptions.workerSrc = "/pdf.worker.min.mjs";
  }

  const doc = await pdfjs.getDocument({ data: new Uint8Array(buffer) }).promise;
  const allRows: string[][] = [];
  const warnings: string[] = [];

  for (let pageNum = 1; pageNum <= doc.numPages; pageNum++) {
    const page = await doc.getPage(pageNum);
    const content = await page.getTextContent();
    const items = (content.items as any[])
      .filter((it) => it.str && String(it.str).trim())
      .map((it) => ({
        x: Number(it.transform?.[4] ?? 0),
        y: Math.round(Number(it.transform?.[5] ?? 0) * 2) / 2,
        w: Number(it.width ?? 0),
        str: String(it.str).trim(),
      }))
      .sort((a, b) => b.y - a.y || a.x - b.x);

    // Group items into horizontal lines (Y within 3pt)
    const lines: typeof items[] = [];
    for (const item of items) {
      const lastLine = lines[lines.length - 1];
      if (!lastLine || Math.abs(lastLine[0].y - item.y) > 3) {
        lines.push([item]);
      } else {
        lastLine.push(item);
      }
    }

    // Convert each line into columns by splitting on horizontal gaps > 8pt
    for (const line of lines) {
      line.sort((a, b) => a.x - b.x);
      const cells: string[] = [];
      let current = "";
      let prevEnd = -Infinity;

      for (const tok of line) {
        if (prevEnd !== -Infinity && tok.x - prevEnd > 8) {
          cells.push(current.trim());
          current = tok.str;
        } else {
          current = current ? `${current} ${tok.str}` : tok.str;
        }
        prevEnd = tok.x + Math.max(tok.w, tok.str.length * 4);
      }
      if (current.trim()) {
        cells.push(current.trim());
      }
      if (cells.length >= 2) {
        allRows.push(cells);
      }
    }
  }

  if (allRows.length === 0) {
    warnings.push(
      "No extractable text table was found in this PDF (it may be a scanned image PDF). Switch to Manual Entry if needed."
    );
    return { headers: [], rows: [], warnings };
  }

  // Pick the first row matching common statement header keywords, or the first wide row
  const headerKeywords = ["date", "particulars", "description", "debit", "credit", "balance", "vch", "voucher", "ref", "amount"];
  let headerIdx = allRows.findIndex((r) => {
    const joined = r.join(" ").toLowerCase();
    const hits = headerKeywords.filter((kw) => joined.includes(kw)).length;
    return hits >= 2;
  });
  if (headerIdx < 0) {
    headerIdx = allRows.findIndex((r) => r.length >= 3);
  }
  if (headerIdx < 0) headerIdx = 0;

  const headers = allRows[headerIdx].map((h, idx) => h || `Column ${idx + 1}`);
  const rows = allRows.slice(headerIdx + 1);
  return { headers, rows, warnings };
}

export async function parseStatementFileOnClient(
  file: File,
  options: { worksheet_name?: string; date_format_hint?: string } = {}
): Promise<ClientParsedStatementPayload> {
  const lower = file.name.toLowerCase();
  const buffer = await file.arrayBuffer();
  const fileHash = await computeSha256Hex(buffer);

  if (lower.endsWith(".pdf")) {
    const { headers, rows, warnings } = await parsePdfToTable(buffer);
    return {
      client_parsed: true,
      original_filename: file.name,
      content_type: file.type || "application/pdf",
      file_size: file.size,
      file_hash: fileHash,
      headers,
      rows,
      worksheet_name: "",
      available_worksheets: [],
      warnings,
      date_format_hint: options.date_format_hint,
    };
  }

  if (lower.endsWith(".xlsx") || lower.endsWith(".csv")) {
    const warnings: string[] = [];
    const availableWorksheets: string[] = [];
    const chosenSheet = options.worksheet_name || "";

    const rawRows = await parseSpreadsheetFileToRows(file);
    const nonEmptyRows = rawRows
      .map((r) => (Array.isArray(r) ? r.map(normalizeCell) : []))
      .filter((r) => r.some((cell) => cell !== ""));

    let headers: string[] = [];
    let rows: string[][] = [];
    if (nonEmptyRows.length > 0) {
      headers = nonEmptyRows[0].map((h, i) => h || `Column ${i + 1}`);
      rows = nonEmptyRows.slice(1);
    }

    if (rows.length === 0) {
      warnings.push("No transaction rows were detected in the uploaded spreadsheet.");
    }

    return {
      client_parsed: true,
      original_filename: file.name,
      content_type:
        file.type ||
        (lower.endsWith(".csv")
          ? "text/csv"
          : "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
      file_size: file.size,
      file_hash: fileHash,
      headers,
      rows,
      worksheet_name: chosenSheet,
      available_worksheets: availableWorksheets,
      warnings,
      date_format_hint: options.date_format_hint,
    };
  }

  throw new Error("Unsupported statement format. Please upload a PDF, XLSX, or CSV file.");
}
