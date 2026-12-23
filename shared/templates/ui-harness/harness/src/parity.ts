// Parity mode (#572): the deterministic pixel comparison between a
// screenshot and the project's reference image of the same route and
// breakpoint. Pure functions, no browser, tested directly.
//
// PNG is read and written with Node's zlib only: the harness takes no new
// package (the suite installs nothing). The reader accepts what Playwright,
// browsers and design tools export (8-bit RGB and RGBA, not interlaced) and
// refuses anything else by name, with the remedy. It never guesses.

import * as zlib from 'node:zlib';

/** 4 bytes per pixel (R, G, B, A), row by row from the top-left. */
export interface Rgba {
  width: number;
  height: number;
  data: Uint8Array;
}

/** The message says what was found and the remedy; the caller adds the file name. */
export class PngError extends Error {}

const SIGNATURE = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);
const REMEDY = 'save it as an 8-bit RGB or RGBA PNG without interlacing';
const SIZE_REMEDY = 'capture it at the breakpoint width';
const COLOUR_KEY_REMEDY = 'save it as an 8-bit RGBA PNG, or without transparency';
const COLOUR_RGB = 2;
const COLOUR_RGBA = 6;
const BIT_DEPTH = 8;
const BYTES_PER_PIXEL: Record<number, number> = {
  [COLOUR_RGB]: 3,
  [COLOUR_RGBA]: 4,
};
const COLOUR_NAMES: Record<number, string> = {
  0: 'greyscale',
  2: 'RGB',
  3: 'palette',
  4: 'greyscale with alpha',
  6: 'RGBA',
};
const IHDR_LENGTH = 13;
const CHUNK_OVERHEAD = 12; // length, type, CRC
const ANCILLARY_BIT = 0x20; // set in a chunk type's first letter when a reader may skip the chunk
/**
 * FR-7, FR-8: the most pixels an image, or the area two images cover together,
 * may have: 256 MiB at 4 bytes a pixel. A 3840-pixel-wide page 16384 pixels
 * tall fits. It bounds what a small file can make the harness allocate.
 */
const MAX_PIXELS = 2 ** 26;
const MAX_CHANNEL = 255;
const OPAQUE = 255;

function refuse(found: string, remedy = REMEDY): never {
  throw new PngError(`${found}; ${remedy}`);
}

function paeth(a: number, b: number, c: number): number {
  const p = a + b - c;
  const pa = Math.abs(p - a);
  const pb = Math.abs(p - b);
  const pc = Math.abs(p - c);
  if (pa <= pb && pa <= pc) return a;
  if (pb <= pc) return b;
  return c;
}

/** FR-7. 8-bit RGB (colour type 2) or RGBA (6), not interlaced. RGB gets alpha 255. */
export function decodePng(bytes: Uint8Array): Rgba {
  const buf = Buffer.from(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  if (buf.length < SIGNATURE.length || !buf.subarray(0, SIGNATURE.length).equals(SIGNATURE)) {
    refuse('not a PNG file (no PNG signature)');
  }
  let pos = SIGNATURE.length;
  let header: { width: number; height: number; colour: number } | null = null;
  const idat: Buffer[] = [];
  let ended = false;
  while (pos < buf.length) {
    if (pos + CHUNK_OVERHEAD > buf.length) refuse('a PNG cut short (a chunk header is incomplete)');
    const length = buf.readUInt32BE(pos);
    const type = buf.toString('latin1', pos + 4, pos + 8);
    const start = pos + 8;
    const end = start + length;
    if (end + 4 > buf.length) refuse(`a PNG cut short (the ${type} chunk is incomplete)`);
    if (crc32(buf.subarray(pos + 4, end)) !== buf.readUInt32BE(end)) {
      refuse(`a damaged PNG (the checksum of the ${type} chunk does not match)`);
    }
    if (!header && type !== 'IHDR') refuse(`a PNG whose first chunk is ${type}, not IHDR`);
    if (type === 'IHDR') {
      if (header) refuse('a PNG with a second IHDR chunk');
      if (length !== IHDR_LENGTH) refuse(`a PNG with an IHDR of ${length} bytes`);
      const width = buf.readUInt32BE(start);
      const height = buf.readUInt32BE(start + 4);
      const depth = buf[start + 8];
      const colour = buf[start + 9];
      const compression = buf[start + 10];
      const filterMethod = buf[start + 11];
      const interlace = buf[start + 12];
      if (width === 0 || height === 0) refuse(`a PNG of ${width}x${height} pixels`);
      if (colour !== COLOUR_RGB && colour !== COLOUR_RGBA) {
        refuse(`a ${depth}-bit ${COLOUR_NAMES[colour] ?? `colour type ${colour}`} PNG`);
      }
      if (depth !== BIT_DEPTH) refuse(`a ${depth}-bit ${COLOUR_NAMES[colour]} PNG`);
      if (compression !== 0) refuse(`a PNG with an unknown compression method ${compression}`);
      if (filterMethod !== 0) refuse(`a PNG with an unknown filter method ${filterMethod}`);
      if (interlace !== 0) refuse('an interlaced PNG');
      if (width * height > MAX_PIXELS) {
        refuse(`a PNG of ${width}x${height} pixels, more than the ${MAX_PIXELS} the harness accepts`, SIZE_REMEDY);
      }
      header = { width, height, colour };
    } else if (type === 'IDAT') {
      idat.push(buf.subarray(start, end));
    } else if (type === 'IEND') {
      ended = true;
      break;
    } else if (type === 'tRNS') {
      // One colour is meant to be transparent: decoding it opaque would be a guess.
      refuse('a PNG with a transparent colour key (a tRNS chunk)', COLOUR_KEY_REMEDY);
    } else if (type !== 'PLTE' && (buf[pos + 4] & ANCILLARY_BIT) === 0) {
      refuse(`a PNG with an unknown critical chunk ${type}`);
    }
    pos = end + 4;
  }
  if (!header) refuse('a PNG with no IHDR chunk');
  if (!ended) refuse('a PNG cut short (no IEND chunk)');
  if (idat.length === 0) refuse('a PNG with no image data (no IDAT chunk)');

  const { width, height, colour } = header;
  const bpp = BYTES_PER_PIXEL[colour];
  const stride = width * bpp;
  const rawLength = height * (1 + stride);
  let raw: Buffer;
  try {
    raw = zlib.inflateSync(Buffer.concat(idat), { maxOutputLength: rawLength });
  } catch (e) {
    if ((e as NodeJS.ErrnoException).code === 'ERR_BUFFER_TOO_LARGE') {
      refuse(`a PNG whose image data is more than the ${rawLength} bytes its header needs`);
    }
    refuse(`a PNG whose image data cannot be decompressed (${(e as Error).message})`);
  }
  if (raw.length !== rawLength) {
    refuse(`a PNG whose image data is ${raw.length} bytes, not the ${rawLength} its header needs`);
  }

  const rows = new Uint8Array(height * stride);
  for (let y = 0; y < height; y++) {
    const filter = raw[y * (1 + stride)];
    const src = y * (1 + stride) + 1;
    const dst = y * stride;
    for (let i = 0; i < stride; i++) {
      const x = raw[src + i];
      const a = i >= bpp ? rows[dst + i - bpp] : 0;
      const b = y > 0 ? rows[dst - stride + i] : 0;
      const c = i >= bpp && y > 0 ? rows[dst - stride + i - bpp] : 0;
      let v: number;
      switch (filter) {
        case 0:
          v = x;
          break;
        case 1:
          v = x + a;
          break;
        case 2:
          v = x + b;
          break;
        case 3:
          v = x + ((a + b) >> 1);
          break;
        case 4:
          v = x + paeth(a, b, c);
          break;
        default:
          refuse(`a PNG with an unknown scanline filter ${filter} on row ${y}`);
      }
      rows[dst + i] = v & MAX_CHANNEL;
    }
  }

  if (colour === COLOUR_RGBA) return { width, height, data: rows };
  const data = new Uint8Array(width * height * 4);
  for (let p = 0; p < width * height; p++) {
    data[p * 4] = rows[p * 3];
    data[p * 4 + 1] = rows[p * 3 + 1];
    data[p * 4 + 2] = rows[p * 3 + 2];
    data[p * 4 + 3] = OPAQUE;
  }
  return { width, height, data };
}

// Table-driven CRC-32 (the PNG polynomial), so the harness does not depend
// on a Node version that has zlib.crc32.
const CRC_TABLE = (() => {
  const t = new Uint32Array(256);
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    t[n] = c >>> 0;
  }
  return t;
})();

function crc32(bytes: Buffer): number {
  let c = 0xffffffff;
  for (let i = 0; i < bytes.length; i++) c = CRC_TABLE[(c ^ bytes[i]) & 0xff] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}

function chunk(type: string, body: Buffer): Buffer {
  const head = Buffer.alloc(8);
  head.writeUInt32BE(body.length, 0);
  head.write(type, 4, 'latin1');
  const crc = Buffer.alloc(4);
  crc.writeUInt32BE(crc32(Buffer.concat([head.subarray(4), body])), 0);
  return Buffer.concat([head, body, crc]);
}

/** 8-bit RGBA, filter 0 on every row, one IDAT. */
export function encodePng(img: Rgba): Buffer {
  const stride = img.width * 4;
  const ihdr = Buffer.alloc(IHDR_LENGTH);
  ihdr.writeUInt32BE(img.width, 0);
  ihdr.writeUInt32BE(img.height, 4);
  ihdr[8] = BIT_DEPTH;
  ihdr[9] = COLOUR_RGBA;
  // compression 0, filter method 0, interlace 0: already zero.
  const raw = Buffer.alloc(img.height * (1 + stride));
  for (let y = 0; y < img.height; y++) {
    raw[y * (1 + stride)] = 0;
    Buffer.from(img.data.buffer, img.data.byteOffset + y * stride, stride).copy(raw, y * (1 + stride) + 1);
  }
  return Buffer.concat([
    SIGNATURE,
    chunk('IHDR', ihdr),
    chunk('IDAT', zlib.deflateSync(raw)),
    chunk('IEND', Buffer.alloc(0)),
  ]);
}

/** FR-8: per-channel difference at or below which two pixels match. */
export const PIXEL_TOLERANCE = 16;

const MISMATCH = [255, 0, 255, 255]; // #ff00ff
const LIGHTEN_SHIFT = 2; // a matching pixel moves 3/4 of the way to white
const LIGHTEN_FACTOR = 3;
const SCORE_SCALE = 10000; // percent with two decimals

/** FR-8, FR-9. pixelScore is 0 to 100 with two decimals. */
export function diffPixels(
  shot: Rgba,
  ref: Rgba,
  tolerance: number,
): { pixelScore: number; sizeMismatch: boolean; diff: Rgba } {
  const width = Math.max(shot.width, ref.width);
  const height = Math.max(shot.height, ref.height);
  if (width * height > MAX_PIXELS) {
    refuse(
      `the two images together cover ${width}x${height} pixels, more than the ${MAX_PIXELS} the harness accepts`,
      'capture the reference at the breakpoint width',
    );
  }
  const data = new Uint8Array(width * height * 4);
  let matching = 0;
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      const out = (y * width + x) * 4;
      const inShot = x < shot.width && y < shot.height;
      const inRef = x < ref.width && y < ref.height;
      let match = false;
      if (inShot && inRef) {
        const s = (y * shot.width + x) * 4;
        const r = (y * ref.width + x) * 4;
        match = true;
        for (let ch = 0; ch < 4; ch++) {
          if (Math.abs(shot.data[s + ch] - ref.data[r + ch]) > tolerance) {
            match = false;
            break;
          }
        }
      }
      if (match) {
        matching++;
        // The screenshot's pixel, lightened. Never a reference pixel (FR-9).
        const s = (y * shot.width + x) * 4;
        for (let ch = 0; ch < 3; ch++) {
          const c = shot.data[s + ch];
          data[out + ch] = c + (((MAX_CHANNEL - c) * LIGHTEN_FACTOR) >> LIGHTEN_SHIFT);
        }
        data[out + 3] = OPAQUE;
      } else {
        data.set(MISMATCH, out);
      }
    }
  }
  // FR-8: 100 is reserved for identical and 0 for no pixel in common, so
  // rounding never reaches either bound from a partial match.
  const total = width * height;
  let scaled = Math.round((SCORE_SCALE * matching) / total);
  if (matching < total) scaled = Math.min(scaled, SCORE_SCALE - 1);
  if (matching > 0) scaled = Math.max(scaled, 1);
  return {
    pixelScore: scaled / 100,
    sizeMismatch: shot.width !== ref.width || shot.height !== ref.height,
    diff: { width, height, data },
  };
}

/** FR-3: 'reports@1440.png'. */
export function referenceName(route: string, width: number): string {
  const name = route.replace(/^\/+|\/+$/g, '').replace(/\W+/g, '_') || 'root';
  return `${name}@${width}.png`;
}
