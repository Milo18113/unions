import { b64ToBytes, bytesToB64, randomString } from './b64.js'

// Same format the engine reads: AES-256-GCM, 12-byte IV, ciphertext||tag, fixed AAD.
const AAD = new TextEncoder().encode('unions-token-v1')

export function randomKey() {
  return bytesToB64(crypto.getRandomValues(new Uint8Array(32)))
}

export async function encryptToken(refreshToken, keyB64, iv = crypto.getRandomValues(new Uint8Array(12))) {
  const key = await crypto.subtle.importKey('raw', b64ToBytes(keyB64), 'AES-GCM', false, ['encrypt'])
  const ct = await crypto.subtle.encrypt({ name: 'AES-GCM', iv, additionalData: AAD }, key,
    new TextEncoder().encode(refreshToken))
  return { iv: bytesToB64(iv), ct: bytesToB64(new Uint8Array(ct)) }
}

export async function decryptToken(doc, keyB64) {
  const key = await crypto.subtle.importKey('raw', b64ToBytes(keyB64), 'AES-GCM', false, ['decrypt'])
  const pt = await crypto.subtle.decrypt({ name: 'AES-GCM', iv: b64ToBytes(doc.iv), additionalData: AAD }, key,
    b64ToBytes(doc.ct))
  return new TextDecoder().decode(pt)
}

export const randomTopic = () => 'unions-' + randomString(14)
export const randomId = () => 'u_' + randomString(10)
