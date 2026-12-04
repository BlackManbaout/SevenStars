// 解包 app.asar 到壳源码目录；可用参数覆盖：node asar-unpack.js [asar路径] [输出目录]
const fs = require('fs');
const path = require('path');
const ROOT = path.join(__dirname, '..');
const asar = process.argv[2] || path.join(ROOT, 'dist', 'app.asar');
const out = process.argv[3] || path.join(ROOT, 'shell');
fs.mkdirSync(out, { recursive: true });
const a = fs.readFileSync(asar);

const jsonLen = a.readUInt32LE(12);
const header = JSON.parse(a.slice(16, 16 + jsonLen).toString());
const base = Math.ceil((16 + jsonLen) / 4) * 4;
console.log('jsonLen', jsonLen, 'base', base, 'total', a.length);

const walk = (node, dir) => {
  for (const k in node.files || {}) {
    const f = node.files[k];
    const np = path.join(dir, k);
    if (f.files) walk(f, np);
    else {
      const off = Number(f.offset), size = Number(f.size);
      fs.writeFileSync(path.join(out, k), a.slice(base + off, base + off + size));
      console.log(k, 'off', off, 'size', size, 'end', base + off + size);
    }
  }
};
walk(header, out);
