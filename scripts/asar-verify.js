const fs = require('fs');
const asar = process.argv[2];
const a = fs.readFileSync(asar);
const jsonLen = a.readUInt32LE(12);
const header = JSON.parse(a.slice(16, 16 + jsonLen).toString());
const base = Math.ceil((16 + jsonLen) / 4) * 4;
const out = {};
for (const k in header.files) {
  const f = header.files[k];
  out[k] = a.slice(base + Number(f.offset), base + Number(f.offset) + Number(f.size)).toString('utf8');
}
console.log('main has applyWindowIcon:', out['main.js'].includes('applyWindowIcon'));
console.log('main has brandImagePath:', out['main.js'].includes('brandImagePath'));
console.log('main has shell:set-icon:', out['main.js'].includes("shell:set-icon"));
console.log('preload has setIcon:', out['preload.js'].includes('setIcon'));
console.log('main head:', JSON.stringify(out['main.js'].slice(0, 40)));
console.log('main tail:', JSON.stringify(out['main.js'].slice(-40)));
