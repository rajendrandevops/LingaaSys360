// Lossless PNG container optimization. No drawing, resampling or pixel changes.
import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { deflateSync, inflateSync } from 'node:zlib';
import { createHash } from 'node:crypto';
import { Buffer } from 'node:buffer';
import { URL } from 'node:url';
import console from 'node:console';

const root = new URL('../public/', import.meta.url);
mkdirSync(new URL('brand/', root), { recursive: true });
function crc32(bytes) {
  let value = 0xffffffff;
  for (const byte of bytes) {
    value ^= byte;
    for (let bit = 0; bit < 8; bit++)
      value = (value >>> 1) ^ (value & 1 ? 0xedb88320 : 0);
  }
  return (value ^ 0xffffffff) >>> 0;
}
const manifest = [];
for (const [source, target] of [
  ['lingaasys360-original.png', 'lingaasys360-logo.png'],
  ['lingaasys360-ui-reference.png', 'lingaasys360-reference.png'],
]) {
  const input = readFileSync(new URL(source, root));
  if (input.subarray(0, 8).toString('hex') !== '89504e470d0a1a0a')
    throw new Error('Expected original PNG source');
  const chunks = [];
  for (let offset = 8; offset < input.length;) {
    const size = input.readUInt32BE(offset);
    const bytes = input.subarray(offset, offset + size + 12);
    chunks.push({ type: bytes.subarray(4, 8).toString(), bytes });
    offset += size + 12;
  }
  const pixels = inflateSync(
    Buffer.concat(
      chunks
        .filter((c) => c.type === 'IDAT')
        .map((c) => c.bytes.subarray(8, -4)),
    ),
  );
  const compressed = deflateSync(pixels, { level: 9 });
  if (!inflateSync(compressed).equals(pixels))
    throw new Error('PNG integrity failure');
  const data = Buffer.concat([Buffer.from('IDAT'), compressed]);
  const length = Buffer.alloc(4);
  length.writeUInt32BE(compressed.length);
  const crc = Buffer.alloc(4);
  crc.writeUInt32BE(crc32(data));
  let inserted = false;
  const encoded = Buffer.concat([
    input.subarray(0, 8),
    ...chunks.flatMap((c) => {
      if (c.type !== 'IDAT') return [c.bytes];
      if (inserted) return [];
      inserted = true;
      return [Buffer.concat([length, data, crc])];
    }),
  ]);
  const output = encoded.length < input.length ? encoded : input;
  writeFileSync(new URL('brand/' + target, root), output);
  manifest.push({
    source,
    target,
    sourceBytes: input.length,
    outputBytes: output.length,
    sourceSha256: createHash('sha256').update(input).digest('hex'),
    scanlineSha256: createHash('sha256').update(pixels).digest('hex'),
    pixelDataUnchanged: true,
  });
}
writeFileSync(
  new URL('brand/provenance.json', root),
  JSON.stringify(manifest, null, 2) + '\n',
);
console.log(
  manifest.map(({ source, sourceBytes, outputBytes }) => ({
    source,
    sourceBytes,
    outputBytes,
  })),
);
