// Regenerate GitHub artwork with Node.js. The ghost silhouette comes from the app icon.
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { join } from "node:path";

const root = fileURLToPath(new URL("../", import.meta.url));
const icon = readFileSync(join(root, "src/ghostco/browser/ghost-company.svg"), "utf8");
const body = icon.match(/<g id="body">[\s\S]*?<\/g>/)?.[0];
if (!body || !body.includes("currentColor")) throw Error("Check the application icon");
const navy = "#161630", lavender = "#CCCAFF", coral = "#FF985F", mint = "#88EDCB";
const versions = new Map([
  ["v0.1.0", ["Private approvals", mint, "tick"]],
  ["v0.1.1", ["Group requests", coral, "send"]],
  ["v0.1.2", ["Room setup", lavender, "room"]],
  ["v0.1.3", ["Three bot accounts", mint, "chat"]],
  ["v0.1.4", ["Meet the team", coral, "heart"]],
  ["v0.1.5", ["In-chat guide", lavender, "sparkle"]],
  ["v0.1.6", ["Review in chat", mint, "tick"]],
  ["v0.1.7", ["Ghost workspace", coral, "room"]],
  ["v0.1.8", ["Chat diagrams", lavender, "chat"]],
  ["v0.1.9", ["Team skills", mint, "heart"]],
  ["v0.1.10", ["Personal plans", coral, "tick"]],
  ["v0.1.11", ["Two languages", lavender, "chat"]],
  ["v0.1.12", ["Touch checks", mint, "tick"]],
  ["v0.1.13", ["Owner tools", coral, "chat"]],
  ["v0.2.0", ["DM recovery", lavender, "tick"]],
  ["v0.3.0", ["Team safeguards", mint, "chat"]],
  ["v0.3.1", ["Agent runtimes", coral, "chat"]],
  ["v0.3.2", ["Case lookup", lavender, "tick"]],
  ["v0.4.0", ["Shared drive", mint, "folder"]],
  ["v0.4.1", ["Local models", coral, "chat"]],
  ["v0.4.2", ["Clearer replies", lavender, "chat"]],
  ["v0.4.3", ["Five daily tasks", mint, "tick"]],
  ["v0.5.0", ["Departments", lavender, "room"]],
  ["v0.5.1", ["Role questions", mint, "chat"]],
  ["v0.6.0", ["Issue and PR links", coral, "room"]],
  ["v0.7.0", ["Channel headers", mint, "room"]],
  ["v0.8.1", ["Windows paths", coral, "folders"]],
  ["v0.8.2", ["Check totals", mint, "calculator"]],
  ["v0.8.3", ["Source review", lavender, "sourceReview"]],
]);
const symbols = {
  calculator: '<rect x="-17" y="-21" width="34" height="42" rx="5"/><path d="M-8-10H8M-8 1h.2M0 1h.2M8 1h.2M-8 11h.2M0 11h.2M8 11h.2"/>',
  sourceReview: '<path d="M-5 20H-18V-21H4L14-11V-5M3-20V-10H13M-9-2h4"/><circle cx="7" cy="10" r="10"/><path d="m15 18 6 6"/>',
  folders: '<path d="M-19-4v-13h13l6 6h16v6M-10-2H2l5 5h13v15h-30ZM-20 3v10h4"/>',
  folder: '<path d="M-22-11q0-5 5-5h11l6 6h17q5 0 5 5v16q0 5-5 5h-34q-5 0-5-5zM-22-3h44"/>',
  tick: '<path d="m-19 0 13 13 25-28"/>',
  send: '<path d="m-21-4 41-16-16 41-7-18zM-3 3 20-20"/>',
  room: '<path d="m-5-20-6 40M12-20 6 20M-19-7h39M-20 7h39"/>',
  chat: '<path d="M-21 3v-11q0-9 10-9h22q10 0 10 9V3q0 9-10 9H-2l-12 9v-9q-7-1-7-9zM-9-3H9"/>',
  heart: '<path fill="currentColor" d="M0 18C-42-9-14-28 0-12 14-28 42-9 0 18Z"/>',
  sparkle: '<path fill="currentColor" d="M0-20Q3-3 19 0 3 3 0 20-3 3-19 0-3-3 0-20Z"/>',
};
function ghost(x, y, size, angle, color, prop = "") {
  return `<g transform="translate(${x} ${y}) rotate(${angle}) scale(${size}) translate(-50 -45)">
    <use href="#body" color="${navy}" stroke="${navy}" stroke-width="10" stroke-linejoin="round"/>
    <use href="#body" color="${color}"/>
    ${prop}
  </g>`;
}
const specs = `<g fill="none" stroke="${navy}" stroke-width="3.3"><circle cx="37" cy="42" r="12"/><circle cx="61" cy="42" r="12"/></g>`;
const phones = `<path d="M15 40a35 34 0 0 1 70 0" stroke="${navy}" stroke-width="4" fill="none"/><g fill="${navy}"><rect x="8" y="34" width="14" height="24" rx="6"/><rect x="78" y="34" width="14" height="24" rx="6"/></g>`;
const check = `<path d="m43 63 5 5 10-11" stroke="${navy}" stroke-width="4" stroke-linecap="round" stroke-linejoin="round" fill="none"/>`;
const smile = `<path d="M44 55q5 7 11 0" fill="none" stroke="${navy}" stroke-width="3.5" stroke-linecap="round"/><path d="M26 53h6m34 0h6" stroke="#FF9169" stroke-width="4" stroke-linecap="round"/>`;
const star = (x, y, scale, color) => `<g color="${color}" transform="translate(${x} ${y}) scale(${scale})">${symbols.sparkle}</g>`;
function header(version, copy, accent, mark) {
  const release = Boolean(version);
  const title = release ? `Ghost Company ${version} — ${copy}` : `Ghost Company — ${copy}`;
  return `<svg xmlns="http://www.w3.org/2000/svg" width="1440" height="408" viewBox="0 0 1440 408" role="img" aria-labelledby="title">
<title id="title">${title}</title>
<defs>
  ${body}
  <linearGradient id="sky" x2="1" y2=".3"><stop stop-color="${navy}"/><stop offset="1" stop-color="#29264F"/></linearGradient>
  <pattern id="dots" width="26" height="26" patternUnits="userSpaceOnUse"><circle cx="3" cy="3" r="2.1" fill="#817DB6" opacity=".39"/></pattern>
</defs>
<rect width="1440" height="408" rx="32" fill="url(#sky)"/>
<path d="M1040 0h368q32 0 32 32v344q0 32-32 32H835Z" fill="url(#dots)"/>
<g font-family="Arial, Helvetica, sans-serif" font-weight="700">
${release ? `  <text x="72" y="102" font-size="47" letter-spacing="-1" fill="#FFFFFF">Ghost Company</text>
  <text x="69" y="229" font-size="${copy.length > 16 ? 86 : 96}" letter-spacing="-3" fill="${accent}">${copy}</text>
  <text x="74" y="335" font-size="60" fill="#FFFFFF">${version}</text>` : `  <g fill="${accent}"><rect x="76" y="76" width="77" height="11" rx="5.5"/><circle cx="178" cy="81.5" r="5.5"/><circle cx="200" cy="81.5" r="5.5"/></g>
  <text x="65" y="223" font-size="108" letter-spacing="-5" fill="#FFFFFF">Ghost Company</text>
  <text x="73" y="317" font-size="46" letter-spacing="-.6" fill="${accent}">${copy}</text>`}
</g>
<path d="M900 293C866 160 1021 82 1174 123S1364 336 1210 350 890 325 934 229C968 154 1258 129 1360 270" stroke="${lavender}" stroke-width="3" stroke-dasharray="9 14" stroke-linecap="round" fill="none" opacity=".65"/>
${star(960,68,.85,mint)}${star(1360,227,.9,lavender)}${star(1260,349,.69,coral)}${star(890,335,.55,coral)}
${ghost(1062,126,1.52,-13,lavender,specs)}
${ghost(1227,155,1.73,14,coral,phones)}
${ghost(1005,266,1.67,-16,mint,check)}
${ghost(1148,266,2.06,8,"#FFFFFF",smile)}
<g transform="translate(1334 79) rotate(10)">
  <path d="M-52-13q0-31 31-31h42q31 0 31 31v26q0 29-31 29H-6l-25 20V41q-21-4-21-28Z" fill="${accent}" stroke="${navy}" stroke-width="7" stroke-linejoin="round"/>
  <g fill="none" color="${navy}" stroke="${navy}" stroke-width="6" stroke-linecap="round" stroke-linejoin="round">${symbols[mark]}</g>
</g>
</svg>
`;
}
const dest = join(root, "assets");
mkdirSync(dest, { recursive: true });
writeFileSync(join(dest, "readme-header.svg"), header("", "One human CEO. Four AI ghosts.", mint, "heart"));
writeFileSync(join(dest, "readme-header-ja.svg"), header("", "社長はひとり、社員は4人のAI。", mint, "heart"));
for (const [version, data] of versions) {
  writeFileSync(join(dest, `release-header-${version}.svg`), header(version, ...data));
}
