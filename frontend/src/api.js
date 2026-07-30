// Thin wrapper around the backend API. All paths are relative (/api/...)
// and proxied to FastAPI by vite.config.js.

async function post(path, formData) {
  const res = await fetch(path, { method: 'POST', body: formData })
  if (!res.ok) {
    let detail = res.statusText
    try { detail = (await res.json()).detail || detail } catch { /* ignore */ }
    throw new Error(detail)
  }
  return res.json()
}

export function uploadCsv(file) {
  const fd = new FormData()
  fd.append('file', file)
  return post('/api/upload/csv', fd)
}

export function uploadScene(sessionId, file) {
  const fd = new FormData()
  fd.append('session_id', sessionId)
  fd.append('file', file)
  return post('/api/upload/scene', fd)
}

export function uploadTextDecor(sessionId, file) {
  const fd = new FormData()
  fd.append('session_id', sessionId)
  fd.append('file', file)
  return post('/api/upload/textdecor', fd)
}

export function uploadReference(sessionId, file) {
  const fd = new FormData()
  fd.append('session_id', sessionId)
  fd.append('file', file)
  return post('/api/upload/reference', fd)
}

export function validate(sessionId) {
  const fd = new FormData()
  fd.append('session_id', sessionId)
  return post('/api/validate', fd)
}

function genForm(sessionId, { prompt, framing, composition, theme }) {
  const fd = new FormData()
  fd.append('session_id', sessionId)
  fd.append('prompt', prompt || '')
  fd.append('framing', framing)
  fd.append('composition', composition)
  fd.append('theme', theme || 'cartoon')
  return fd
}

export function generateSample(sessionId, opts) {
  return post('/api/generate/sample', genForm(sessionId, opts))
}

export function generateFull(sessionId, opts, styleAssetId = '') {
  const fd = genForm(sessionId, opts)
  fd.append('style_asset_id', styleAssetId || '')
  return post('/api/generate/full', fd)
}

export async function getJob(jobId) {
  const res = await fetch(`/api/job/${jobId}`)
  if (!res.ok) throw new Error('job poll failed')
  return res.json()
}

export function regenerate(sessionId, { asset_id, prompt, framing, composition, theme, feedback, style_asset_id }) {
  const fd = new FormData()
  fd.append('session_id', sessionId)
  fd.append('asset_id', asset_id)
  fd.append('prompt', prompt || '')
  fd.append('framing', framing)
  fd.append('composition', composition)
  fd.append('theme', theme || 'cartoon')
  fd.append('feedback', feedback || '')
  fd.append('style_asset_id', style_asset_id || '')
  return post('/api/regenerate', fd)
}

export function restyle(sessionId, { style_asset_id, scope, prompt, framing, composition, theme }) {
  const fd = new FormData()
  fd.append('session_id', sessionId)
  fd.append('style_asset_id', style_asset_id)
  fd.append('scope', scope)
  fd.append('prompt', prompt || '')
  fd.append('framing', framing)
  fd.append('composition', composition)
  fd.append('theme', theme || 'cartoon')
  return post('/api/restyle', fd)
}

export function previewMatrix(sessionId, { prompt, framing, themes, compositions }) {
  const fd = new FormData()
  fd.append('session_id', sessionId)
  fd.append('prompt', prompt || '')
  fd.append('framing', framing)
  fd.append('themes', themes.join(','))
  fd.append('compositions', compositions.join(','))
  return post('/api/preview/matrix', fd)
}

export function previewImageUrl(sessionId, filename) {
  return `/api/preview/${sessionId}/${filename}`
}

export function imageUrl(sessionId, filename, version = 0) {
  // version bumps after a regenerate to bust the browser cache (same filename).
  return `/api/image/${sessionId}/${filename}${version ? `?v=${version}` : ''}`
}

export function downloadUrl(sessionId) {
  return `/api/download/${sessionId}`
}

export function textDecorUrl(sessionId) {
  return `/api/textdecor/${sessionId}`
}

export function saveBatch(sessionId, { batch_name, x, y, w }) {
  const fd = new FormData()
  fd.append('session_id', sessionId)
  fd.append('batch_name', batch_name)
  fd.append('x', x)
  fd.append('y', y)
  fd.append('w', w)
  return post('/api/batch/save', fd)
}

export function batchDownloadUrl(sessionId, batchName) {
  return `/api/batch/${sessionId}/${encodeURIComponent(batchName)}/download`
}
