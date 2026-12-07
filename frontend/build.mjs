import fs from "node:fs";
import path from "node:path";
import { stripTypeScriptTypes } from "node:module";

const srcPath = path.resolve("src/app.ts");
const distDir = path.resolve("dist");
fs.mkdirSync(distDir, { recursive: true });
const tsSource = fs.readFileSync(srcPath, "utf8");
const jsOutput = stripTypeScriptTypes(tsSource, { mode: "strip" });
fs.writeFileSync(path.join(distDir, "app.js"), jsOutput, "utf8");
console.log("Built frontend/dist/app.js from frontend/src/app.ts");
