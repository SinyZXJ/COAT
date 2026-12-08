// IndexedDB owns browser drafts and recording fragments; the server owns delivery.
const database = new Promise((resolve, reject) => {
  const request = indexedDB.open('coat', 1);
  request.onupgradeneeded = () => {
    request.result.createObjectStore('drafts');
    request.result.createObjectStore('recordings', { keyPath: 'key' });
  };
  request.onsuccess = () => resolve(request.result);
  request.onerror = () => reject(request.error);
});
async function transaction(store, mode, action) {
  const db = await database;
  return new Promise((resolve, reject) => {
    const tx = db.transaction(store, mode);
    const request = action(tx.objectStore(store));
    tx.oncomplete = () => resolve(request?.result);
    tx.onerror = () => reject(tx.error);
    tx.onabort = () => reject(tx.error || new Error('Local storage was interrupted.'));
  });
}
export const readDraft = (key) => transaction('drafts', 'readonly', (s) => s.get(key));
export const saveDraft = (key, value) => transaction('drafts', 'readwrite', (s) => s.put(value, key));
export const deleteDraft = (key) => transaction('drafts', 'readwrite', (s) => s.delete(key));
export const saveRecording = (value) => transaction('recordings', 'readwrite', (s) => s.put(value));
export async function recordingParts(token) {
  const rows = await transaction('recordings', 'readonly', (s) => s.getAll());
  return rows.filter((r) => r.token === token).sort((a, b) => a.offset - b.offset);
}
export async function clearRecording(token) {
  const rows = await recordingParts(token);
  for (const row of rows) await transaction('recordings', 'readwrite', (s) => s.delete(row.key));
}
export function uuid() {
  if (crypto.randomUUID) return crypto.randomUUID();
  const a = crypto.getRandomValues(new Uint8Array(16));
  a[6] = (a[6] & 15) | 64;
  a[8] = (a[8] & 63) | 128;
  return [...a]
    .map((b, i) => ([4, 6, 8, 10].includes(i) ? '-' : '') + b.toString(16).padStart(2, '0'))
    .join('');
}
export async function inlineAsset(item) {
  const dataURL = await new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(item.blob);
  });
  return { media_type: item.media_type, data_base64: dataURL.slice(dataURL.indexOf(',') + 1) };
}
export async function upload(api, base, item, state, persist, progress) {
  // Browsers omit SubtleCrypto on plain HTTP LAN origins.
  if (!globalThis.crypto?.subtle) return inlineAsset(item);
  if (!state.sha256) {
    state.sha256 = [...new Uint8Array(await crypto.subtle.digest('SHA-256', await item.blob.arrayBuffer()))]
      .map((b) => b.toString(16).padStart(2, '0'))
      .join('');
    await persist();
  }
  let remote = await api(base + '/uploads', {
    method: 'POST',
    body: { id: state.id, size: item.blob.size, sha256: state.sha256, media_type: item.media_type },
  });
  while (remote.offset < remote.size) {
    const part = item.blob.slice(remote.offset, remote.offset + remote.chunk_size);
    remote = await api(base + '/uploads/' + state.id, {
      method: 'PUT',
      body: part,
      headers: { 'Content-Type': 'application/octet-stream', 'Upload-Offset': String(remote.offset) },
    });
    progress(remote.offset / remote.size);
  }
  await api(base + '/uploads/' + state.id + '/complete', { method: 'POST', body: {} });
  return { upload_id: state.id };
}
