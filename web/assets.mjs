import { cpSync, mkdirSync } from "node:fs";
mkdirSync("public/pdf", { recursive: true });
for (const item of [
  "build/pdf.worker.min.mjs",
  "cmaps",
  "standard_fonts",
  "wasm",
]) {
  cpSync(
    "node_modules/pdfjs-dist/" + item,
    "public/pdf/" + item.split("/").pop(),
    { recursive: true },
  );
}
