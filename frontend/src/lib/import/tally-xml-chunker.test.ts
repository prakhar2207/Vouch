import { describe, it } from "node:test";
import assert from "node:assert/strict";
import {
  shouldChunkXmlFile,
  splitTallyXmlFileIntoChunks,
} from "./tally-xml-chunker";

function encodeUtf16LeWithBom(str: string): Uint8Array {
  const bytes = new Uint8Array(2 + str.length * 2);
  bytes[0] = 0xff;
  bytes[1] = 0xfe;
  for (let i = 0; i < str.length; i++) {
    const code = str.charCodeAt(i);
    bytes[2 + i * 2] = code & 0xff;
    bytes[2 + i * 2 + 1] = code >> 8;
  }
  return bytes;
}

describe("Client-side Tally XML Chunker", () => {
  it("flags only .xml files above threshold for chunking", () => {
    assert.equal(shouldChunkXmlFile({ name: "Master.xml", size: 25 * 1024 * 1024 }), true);
    assert.equal(shouldChunkXmlFile({ name: "Master.xml", size: 5 * 1024 * 1024 }), false);
    assert.equal(shouldChunkXmlFile({ name: "Parties.xlsx", size: 25 * 1024 * 1024 }), false);
  });

  it("splits UTF-16LE Tally XML into valid UTF-8 <ENVELOPE> chunks without losing any <TALLYMESSAGE>", async () => {
    const messages = Array.from({ length: 12 }, (_, idx) =>
      `<TALLYMESSAGE><LEDGER NAME="Ledger ${idx + 1}"><PARENT>Sundry Debtors</PARENT></LEDGER></TALLYMESSAGE>`
    );
    const fullXml =
      `<?xml version="1.0" encoding="UTF-16"?>` +
      `<ENVELOPE><HEADER><TALLYREQUEST>Import Data</TALLYREQUEST></HEADER>` +
      `<BODY><IMPORTDATA><REQUESTDESC><REPORTNAME>All Masters</REPORTNAME></REQUESTDESC><REQUESTDATA>` +
      messages.join("\n") +
      `</REQUESTDATA></IMPORTDATA></BODY></ENVELOPE>`;

    const utf16Bytes = encodeUtf16LeWithBom(fullXml);
    const ab = utf16Bytes.buffer.slice(utf16Bytes.byteOffset, utf16Bytes.byteOffset + utf16Bytes.byteLength);
    const file = new File([ab], "Master.xml", { type: "application/xml" });

    // Force small chunk size (~450 bytes) to produce multiple chunks
    const chunks = await splitTallyXmlFileIntoChunks(file, { maxChunkBytes: 450 });
    assert.ok(chunks.length >= 3, `Expected >= 3 chunks, got ${chunks.length}`);

    let totalSeen = 0;
    for (let i = 0; i < chunks.length; i++) {
      const text = await chunks[i].text();
      assert.ok(text.includes("<ENVELOPE>"), "Each chunk must include <ENVELOPE>");
      assert.ok(text.includes("</ENVELOPE>"), "Each chunk must close </ENVELOPE>");
      assert.ok(text.includes("encoding=\"UTF-8\""), "UTF-16 declaration must normalize to UTF-8");
      const matches = text.match(/<TALLYMESSAGE>/g) || [];
      totalSeen += matches.length;
    }

    assert.equal(totalSeen, 12, "All 12 TALLYMESSAGE blocks must be preserved across chunks");
  });
});
