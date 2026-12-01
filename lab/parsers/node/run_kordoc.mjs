// 표준입력: {"쪽": "한 쪽짜리 PDF 경로"} / 표준출력 마지막 부분: 쪽별 결과 JSON
import { readFile } from "node:fs/promises";
import { parse } from "kordoc";

let input = "";
for await (const chunk of process.stdin) input += chunk;
const paths = JSON.parse(input);

const out = {};
for (const [page, path] of Object.entries(paths)) {
  const start = performance.now();
  try {
    const bytes = await readFile(path);
    const buffer = bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength);
    const result = await parse(buffer, { ocr: false });
    if (!result.success) throw new Error(`${result.code ?? ""} ${result.error ?? "parse failed"}`);
    out[page] = { text: result.markdown, tables: [], seconds: (performance.now() - start) / 1000 };
  } catch (error) {
    out[page] = { text: null, tables: [], seconds: null, error: String(error.stack ?? error) };
  }
}
process.stdout.write("\n@@JSON@@\n" + JSON.stringify(out));
