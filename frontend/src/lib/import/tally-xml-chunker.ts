export const DEFAULT_XML_CHUNK_THRESHOLD_BYTES = 5 * 1024 * 1024; // 5 MB
export const DEFAULT_XML_MAX_CHUNK_BYTES = 4 * 1024 * 1024; // 4 MB UTF-8 per chunk
const READ_SLICE_BYTES = 4 * 1024 * 1024; // 4 MB aligned streaming slices

const DEFAULT_TALLY_PREFIX =
  "<ENVELOPE><HEADER><TALLYREQUEST>Import Data</TALLYREQUEST></HEADER><BODY><IMPORTDATA><REQUESTDESC><REPORTNAME>All Masters</REPORTNAME></REQUESTDESC><REQUESTDATA>";
const DEFAULT_TALLY_SUFFIX = "</REQUESTDATA></IMPORTDATA></BODY></ENVELOPE>";

export interface ChunkTallyXmlOptions {
  maxChunkBytes?: number;
  onProgress?: (percent: number) => void;
}

/**
 * Returns true if the file is an XML export large enough to benefit from
 * client-side chunking before uploading to /api/v1/accounting/import/.
 */
export function shouldChunkXmlFile(
  file: Pick<File, "name" | "size">,
  thresholdBytes: number = DEFAULT_XML_CHUNK_THRESHOLD_BYTES
): boolean {
  return Boolean(
    file &&
      file.name.toLowerCase().endsWith(".xml") &&
      typeof file.size === "number" &&
      file.size > thresholdBytes
  );
}

/**
 * Streams a File in 4 MB slices and yields decoded text strings without
 * loading the entire multi-hundred-MB raw byte buffer into memory at once.
 */
async function* streamDecodeXmlFile(
  file: File,
  onProgress?: (percent: number) => void
): AsyncGenerator<string, void, unknown> {
  const headerBuf = new Uint8Array(await file.slice(0, Math.min(64, file.size)).arrayBuffer());
  let encoding: "utf-16le" | "utf-16be" | "utf-8" = "utf-8";
  let startOffset = 0;

  if (headerBuf.length >= 2 && headerBuf[0] === 0xff && headerBuf[1] === 0xfe) {
    encoding = "utf-16le";
    startOffset = 2;
  } else if (headerBuf.length >= 2 && headerBuf[0] === 0xfe && headerBuf[1] === 0xff) {
    encoding = "utf-16be";
    startOffset = 2;
  } else if (headerBuf.includes(0)) {
    encoding = "utf-16le";
  } else if (
    headerBuf.length >= 3 &&
    headerBuf[0] === 0xef &&
    headerBuf[1] === 0xbb &&
    headerBuf[2] === 0xbf
  ) {
    startOffset = 3;
  }

  const decoder = new TextDecoder(encoding, { fatal: false });
  for (let offset = startOffset; offset < file.size; offset += READ_SLICE_BYTES) {
    const end = Math.min(file.size, offset + READ_SLICE_BYTES);
    const sliceBytes = new Uint8Array(await file.slice(offset, end).arrayBuffer());
    const text = decoder.decode(sliceBytes, { stream: end < file.size });
    if (text) yield text;
    if (onProgress && file.size > 0) {
      onProgress(Math.min(99, Math.round((end / file.size) * 100)));
    }
  }
  const tail = decoder.decode();
  if (tail) yield tail;
}

/**
 * Splits a large Tally XML export (UTF-8 or UTF-16LE/BE) into valid <ENVELOPE>
 * UTF-8 XML File chunks, each <= maxChunkBytes, preserving every <TALLYMESSAGE>.
 */
export async function splitTallyXmlFileIntoChunks(
  file: File,
  options: ChunkTallyXmlOptions = {}
): Promise<File[]> {
  const maxChunkBytes = options.maxChunkBytes ?? DEFAULT_XML_MAX_CHUNK_BYTES;
  const encoder = new TextEncoder();

  let buffer = "";
  let envelopePrefix: string | null = null;
  let prefixBytes = 0;
  let matchingSuffix = DEFAULT_TALLY_SUFFIX;
  let suffixBytes = encoder.encode(DEFAULT_TALLY_SUFFIX).byteLength;
  let currentMessages: string[] = [];
  let currentBytes = 0;
  let totalMessagesFound = 0;
  const rawChunks: string[][] = [];

  const buildMatchingSuffix = (prefix: string): string => {
    const upper = prefix.toUpperCase();
    const parts: string[] = [];
    if (upper.includes("<REQUESTDATA")) parts.push("</REQUESTDATA>");
    if (upper.includes("<IMPORTDATA")) parts.push("</IMPORTDATA>");
    if (upper.includes("<BODY")) parts.push("</BODY>");
    if (upper.includes("<ENVELOPE")) parts.push("</ENVELOPE>");
    return parts.length > 0 ? parts.join("") : DEFAULT_TALLY_SUFFIX;
  };

  const flushChunk = () => {
    if (currentMessages.length === 0) return;
    rawChunks.push(currentMessages);
    currentMessages = [];
    currentBytes = 0;
  };

  for await (const piece of streamDecodeXmlFile(file, options.onProgress)) {
    buffer += piece;

    // Extract Tally <ENVELOPE>...<REQUESTDATA> prefix before the first <TALLYMESSAGE
    if (envelopePrefix === null) {
      const firstMsgIdx = buffer.search(/<TALLYMESSAGE\b/i);
      if (firstMsgIdx !== -1) {
        const rawPrefix = buffer.slice(0, firstMsgIdx);
        // Output chunks are UTF-8, so normalize any UTF-16 XML declaration if present
        envelopePrefix = rawPrefix.replace(
          /(<\?xml[^>]*encoding\s*=\s*["'])[^"']+(["'][^>]*\?>)/i,
          "$1UTF-8$2"
        );
        prefixBytes = encoder.encode(envelopePrefix).byteLength;
        matchingSuffix = buildMatchingSuffix(envelopePrefix);
        suffixBytes = encoder.encode(matchingSuffix).byteLength;
        buffer = buffer.slice(firstMsgIdx);
      } else {
        // Keep a small overlap in case "<TALLYMESSAGE" spans a slice boundary
        if (buffer.length > 64 * 1024) {
          // Avoid unbounded growth if no TALLYMESSAGE exists at all
          if (buffer.length > 2 * 1024 * 1024) {
            return [file];
          }
        }
        continue;
      }
    }

    // Extract complete <TALLYMESSAGE ...>...</TALLYMESSAGE> blocks from buffer
    while (true) {
      const startIdx = buffer.search(/<TALLYMESSAGE\b/i);
      if (startIdx === -1) {
        // Retain tail in case "<TALLYMESSAGE" spans the next slice
        if (buffer.length > 32) {
          buffer = buffer.slice(-32);
        }
        break;
      }

      const closeMatch = /<\/TALLYMESSAGE\s*>/i.exec(buffer.slice(startIdx));
      if (!closeMatch) {
        // Wait for the closing tag in the next slice
        if (startIdx > 0) {
          buffer = buffer.slice(startIdx);
        }
        break;
      }

      const endIdx = startIdx + closeMatch.index + closeMatch[0].length;
      const msgXml = buffer.slice(startIdx, endIdx);
      buffer = buffer.slice(endIdx);
      totalMessagesFound++;

      const msgByteLen = encoder.encode(msgXml).byteLength + 1;

      if (
        currentMessages.length > 0 &&
        prefixBytes + currentBytes + msgByteLen + suffixBytes > maxChunkBytes
      ) {
        flushChunk();
      }

      currentMessages.push(msgXml);
      currentBytes += msgByteLen;
    }
  }

  flushChunk();
  options.onProgress?.(100);

  if (totalMessagesFound === 0 || rawChunks.length === 0) {
    return [file];
  }

  const finalPrefix = envelopePrefix || DEFAULT_TALLY_PREFIX;
  // Reconstruct the true closing tags from the tail if present, otherwise matched suffix
  const tailCloseIdx = buffer.search(/<\/REQUESTDATA\s*>/i);
  const finalSuffix = tailCloseIdx !== -1 ? buffer.slice(tailCloseIdx) : matchingSuffix;

  const baseName = file.name.replace(/\.xml$/i, "");
  return rawChunks.map((msgs, idx) => {
    const xmlStr = `${finalPrefix}\n${msgs.join("\n")}\n${finalSuffix}`;
    const chunkName =
      rawChunks.length === 1
        ? file.name
        : `${baseName}_part${idx + 1}of${rawChunks.length}.xml`;
    return new File([xmlStr], chunkName, { type: "application/xml" });
  });
}
