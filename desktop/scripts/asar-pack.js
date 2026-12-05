// 极简 asar 打包闭环：从 shell 目录重打 app.asar
// 用法：node asar-pack.js [输出asar路径] [壳源码目录]
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');

const ROOT = path.join(__dirname, '..');
const extractDir = process.argv[3] || path.join(ROOT, 'shell');
const outAsar = process.argv[2] || path.join(ROOT, 'dist', 'app.asar');
const FILES = ['icon.png', 'main.js', 'package.json', 'preload.js'];

const sha256 = (b) => crypto.createHash('sha256').update(b).digest('hex');

const filesMeta = {};
const blobs = [];
let offset = 0;
for (const name of FILES) {
  const buf = fs.readFileSync(path.join(extractDir, name));
  const hash = sha256(buf);
  filesMeta[name] = { size: buf.length, offset: String(offset),
    integrity: { algorithm: 'SHA256', hash, blockSize: 4194304, blocks: [hash] } };
  blobs.push(buf);
  offset += buf.length;
}

const jsonBuf = Buffer.from(JSON.stringify({ files: filesMeta }));
const jsonLen = jsonBuf.length;
const padJson = (4 - (jsonLen % 4)) % 4;
const jsonSection = Buffer.alloc(4 + jsonLen + padJson);
jsonSection.writeUInt32LE(jsonLen, 0);
jsonBuf.copy(jsonSection, 4);
const payloadLen = jsonSection.length;

// header: u32[0]=4(外层占位) u32[1]=headerBufLen u32[2]=payloadLen u32[3]=jsonLen JSON pad
const headerBuf = Buffer.alloc(4 + payloadLen);
headerBuf.writeUInt32LE(payloadLen, 0);
jsonSection.copy(headerBuf, 4);
const headerBufLen = headerBuf.length;

const headerHead = Buffer.alloc(16);
headerHead.writeUInt32LE(4, 0);
headerHead.writeUInt32LE(headerBufLen, 4);
headerHead.writeUInt32LE(payloadLen, 8);
headerHead.writeUInt32LE(jsonLen, 12);

const headerLen = 16 + jsonLen + padJson;
const dataBase = Math.ceil(headerLen / 4) * 4;
const headerFinal = Buffer.alloc(dataBase);
headerHead.copy(headerFinal, 0);
jsonBuf.copy(headerFinal, 16);

const out = Buffer.concat([headerFinal, ...blobs]);
fs.writeFileSync(outAsar, out);
console.log('packed', outAsar, 'headerLen', headerLen, 'dataBase', dataBase, 'size', out.length);
