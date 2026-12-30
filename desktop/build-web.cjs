// Rebuild the offline Web UI from lockfile-pinned packages.
const fs = require("node:fs");
const path = require("node:path");
const { execFileSync } = require("node:child_process");
const dest = path.resolve(__dirname, "../src/tnlx/web/static");
fs.mkdirSync(dest, { recursive: true });
function copy(source, output) {
  const data = fs.readFileSync(path.join(__dirname, "node_modules", source), "utf8");
  fs.writeFileSync(path.join(dest, output), data.replace(/\r\n/g, "\n").trimEnd() + "\n");
}
copy("htmx.org/dist/htmx.min.js", "htmx.min.js");
copy("htmx-ext-json-enc/json-enc.js", "json-enc.js");
for (const name of ["htmx.org", "htmx-ext-json-enc", "tailwindcss"]) {
  copy(name + "/LICENSE", name + ".LICENSE");
}
execFileSync(process.execPath, [
  require.resolve("tailwindcss/lib/cli.js"),
  "--config", "tailwind.legacy.cjs", "--minify", "--output", path.join(dest, "tailwind.css"),
], { cwd: __dirname, stdio: "inherit" });
