/**
 * Spec 005 T059 — RFC 6238 for the sweep scripts: the code an authenticator app would show
 * for a base32 secret, at the current 30-second step plus `offsetSteps`. A module of its own
 * so `sweep-live-dom.mjs` can use it without importing `sweep-seed.mjs`, which seeds on
 * import.
 */
import { createHmac } from 'node:crypto';

const ALPHABET = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';

export function totp(secretBase32, offsetSteps = 0) {
  let bits = '';
  for (const char of secretBase32.replace(/=+$/, '')) {
    bits += ALPHABET.indexOf(char).toString(2).padStart(5, '0');
  }
  const key = Buffer.from(bits.match(/.{8}/g).map((byte) => parseInt(byte, 2)));
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 30000) + offsetSteps));
  const digest = createHmac('sha1', key).update(counter).digest();
  const offset = digest[digest.length - 1] & 0x0f;
  return String((digest.readUInt32BE(offset) & 0x7fffffff) % 1_000_000).padStart(6, '0');
}
