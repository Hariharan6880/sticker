import { useEffect, useMemo, useRef, useState } from 'react'
import { toast } from 'sonner'
import * as api from './api'
import FileDrop from './components/FileDrop'
import PersonList from './components/PersonList'
import StickerCanvas from './components/StickerCanvas'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { Label } from '@/components/ui/label'
import { Badge } from '@/components/ui/badge'
import { Progress } from '@/components/ui/progress'
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from '@/components/ui/select'
import { Dialog, DialogContent, DialogTitle } from '@/components/ui/dialog'

const CHECKER = {
  backgroundImage:
    'linear-gradient(45deg,#e2e2e5 25%,transparent 25%),linear-gradient(-45deg,#e2e2e5 25%,transparent 25%),linear-gradient(45deg,transparent 75%,#e2e2e5 75%),linear-gradient(-45deg,transparent 75%,#e2e2e5 75%)',
  backgroundSize: '16px 16px',
  backgroundPosition: '0 0,0 8px,8px -8px,-8px 0',
}
const DEFAULT_LAYOUT = { x: 0.28, y: 0.03, w: 0.44 } // bottom-left fractions
const THEMES = ['cartoon', 'realistic', '3d', 'watercolor']
const THEME_LABELS = { cartoon: 'Cartoon', realistic: 'Realistic', '3d': '3D render', watercolor: 'Watercolor' }
const COMPOSITIONS = ['popout', 'contained']

function useJob(jobId) {
  const [job, setJob] = useState(null)
  useEffect(() => {
    if (!jobId) { setJob(null); return }
    let active = true
    const tick = async () => {
      try {
        const j = await api.getJob(jobId)
        if (!active) return
        setJob(j)
        if (j.state !== 'done') setTimeout(tick, 2000)
      } catch { if (active) setTimeout(tick, 2500) }
    }
    tick()
    return () => { active = false }
  }, [jobId])
  return job
}

// View-only sample tile (preview on click). Can be picked as the style anchor.
function SampleThumb({ item, sessionId, isAnchor, onPick, version = 0, restyling }) {
  const [open, setOpen] = useState(false)
  const ok = item.status === 'ok'
  const src = ok ? api.imageUrl(sessionId, item.file, version) : null
  return (
    <figure className="flex flex-col items-center gap-1.5">
      <button type="button" onClick={() => ok && setOpen(true)}
        className={[
          'w-full aspect-square rounded-lg overflow-hidden border relative',
          isAnchor ? 'ring-2 ring-primary' : '',
        ].join(' ')}
        style={ok ? CHECKER : undefined} title={ok ? 'Click to preview' : undefined}>
        {ok ? <img src={src} alt={item.asset_id} className="w-full h-full object-contain" />
            : <div className="w-full h-full grid place-items-center bg-destructive/10 text-destructive text-[10px] p-1 text-center">{item.stage}: {item.error}</div>}
        {restyling && !isAnchor && (
          <div className="absolute inset-0 grid place-items-center bg-background/70">
            <Badge variant="secondary" className="text-[10px]">restyling…</Badge>
          </div>
        )}
      </button>
      <figcaption className="text-xs text-muted-foreground truncate max-w-full">{item.name || item.asset_id}</figcaption>
      {ok && (
        isAnchor
          ? <Badge className="text-[10px]">style anchor</Badge>
          : <button type="button" onClick={() => onPick(item.asset_id)}
              className="text-[10px] text-primary hover:underline">Use as style</button>
      )}
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-w-[560px]">
          <DialogTitle className="text-base">{item.name || item.asset_id}</DialogTitle>
          {src && <div className="rounded-lg overflow-hidden border" style={CHECKER}><img src={src} alt="" className="w-full object-contain" /></div>}
        </DialogContent>
      </Dialog>
    </figure>
  )
}

function JobHeader({ job }) {
  const pct = job?.total ? (job.completed / job.total) * 100 : 0
  return (
    <div className="flex flex-col gap-1">
      <Progress value={pct} />
      <p className="text-xs text-muted-foreground">
        {job?.completed || 0} / {job?.total || 0}{job?.state === 'done' ? ' — done' : '…'}
      </p>
    </div>
  )
}

export default function App() {
  const [page, setPage] = useState('setup')
  const [sessionId, setSessionId] = useState(null)
  const [csvName, setCsvName] = useState('')
  const [report, setReport] = useState(null)
  const [sceneName, setSceneName] = useState('')
  const [scenePreview, setScenePreview] = useState('')
  const [decorName, setDecorName] = useState('')
  const [decorPreview, setDecorPreview] = useState('')
  const [referenceName, setReferenceName] = useState('')
  const [referencePreview, setReferencePreview] = useState('')

  const [prompt, setPrompt] = useState('')
  const [framing, setFraming] = useState('portrait')
  const [composition, setComposition] = useState('popout')
  const [theme, setTheme] = useState('cartoon')
  const [previewJobId, setPreviewJobId] = useState(null)
  const previewJob = useJob(previewJobId)

  const [sampleJobId, setSampleJobId] = useState(null)
  const [fullJobId, setFullJobId] = useState(null)
  const [fullOpts, setFullOpts] = useState(null)
  const [styleAnchorId, setStyleAnchorId] = useState(null)  // chosen sample
  const sampleJob = useJob(sampleJobId)
  const fullJob = useJob(fullJobId)
  const [busy, setBusy] = useState(false)

  // Full-view (master-detail) state.
  const [selectedId, setSelectedId] = useState(null)
  const [decorLayout, setDecorLayout] = useState(DEFAULT_LAYOUT)
  const [batchName, setBatchName] = useState('')
  const [overrides, setOverrides] = useState({})  // asset_id -> item (post-regen)
  const [versions, setVersions] = useState({})     // asset_id -> cache-bust n
  const [regenNote, setRegenNote] = useState('')
  const [regenAssetId, setRegenAssetId] = useState(null)
  const [regenJobId, setRegenJobId] = useState(null)
  const [saving, setSaving] = useState(false)
  const regenJob = useJob(regenJobId)

  // Restyle job (match samples / whole batch to the anchor).
  const [restyleJobId, setRestyleJobId] = useState(null)
  const restyleJob = useJob(restyleJobId)
  const restyleAppliedRef = useRef(0)

  const guard = async (fn) => {
    setBusy(true)
    try { await fn() } catch (e) { toast.error(e.message || String(e)) }
    finally { setBusy(false) }
  }

  const onCsv = (file) => guard(async () => {
    const r = await api.uploadCsv(file)
    setSessionId(r.session_id); setCsvName(r.filename)
    setReport(await api.validate(r.session_id))
  })
  const onScene = (file) => {
    if (!sessionId) { toast.error('Upload the CSV first.'); return }
    guard(async () => {
      await api.uploadScene(sessionId, file)
      setSceneName(file.name); setScenePreview(URL.createObjectURL(file))
    })
  }
  const onDecor = (file) => {
    if (!sessionId) { toast.error('Upload the CSV first.'); return }
    guard(async () => {
      await api.uploadTextDecor(sessionId, file)
      setDecorName(file.name); setDecorPreview(URL.createObjectURL(file))
    })
  }
  const onReference = (file) => {
    if (!sessionId) { toast.error('Upload the CSV first.'); return }
    guard(async () => {
      await api.uploadReference(sessionId, file)
      setReferenceName(file.name); setReferencePreview(URL.createObjectURL(file))
    })
  }

  const canGenerate = report?.valid_row_count > 0 && sceneName && !busy
  const opts = { prompt, framing, composition, theme }

  const runExplore = () => guard(async () => {
    setPreviewJobId(null)
    const r = await api.previewMatrix(sessionId, {
      prompt, framing, themes: THEMES, compositions: COMPOSITIONS,
    })
    setPreviewJobId(r.job_id)
  })
  const pickCombo = (t, c) => { setTheme(t); setComposition(c) }

  const runSample = () => guard(async () => {
    const r = await api.generateSample(sessionId, opts); setSampleJobId(r.job_id)
  })
  const runFull = () => guard(async () => {
    const r = await api.generateFull(sessionId, opts, styleAnchorId || '')
    setFullOpts(opts); setFullJobId(r.job_id)
  })

  // Default the style anchor to the first successful sample — but only if no
  // reference sticker was uploaded (the reference is the anchor otherwise).
  useEffect(() => {
    if (!styleAnchorId && !referenceName && sampleJob?.state === 'done') {
      const firstOk = (sampleJob.items || []).find((i) => i.status === 'ok')
      if (firstOk) setStyleAnchorId(firstOk.asset_id)
    }
  }, [sampleJob, styleAnchorId, referenceName])

  useEffect(() => {
    if (page === 'full' && sessionId && !fullJobId) runFull()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [page])

  // Effective items merge regen overrides on top of the full job.
  const items = useMemo(
    () => (fullJob?.items || []).map((it) => overrides[it.asset_id] || it),
    [fullJob, overrides],
  )

  // Auto-select the first person once results start arriving.
  useEffect(() => {
    if (!selectedId && items.length) setSelectedId(items[0].asset_id)
  }, [items, selectedId])

  // Apply a completed regeneration.
  useEffect(() => {
    if (regenJob?.state === 'done') {
      const res = regenJob.items?.[0]
      if (res) {
        setOverrides((o) => ({ ...o, [res.asset_id]: res }))
        setVersions((v) => ({ ...v, [res.asset_id]: (v[res.asset_id] || 0) + 1 }))
      }
      setRegenJobId(null); setRegenAssetId(null); setRegenNote('')
    }
  }, [regenJob])

  // Apply restyle results as each item completes (multi-item job).
  useEffect(() => { restyleAppliedRef.current = 0 }, [restyleJobId])
  useEffect(() => {
    const list = restyleJob?.items || []
    for (let i = restyleAppliedRef.current; i < list.length; i++) {
      const res = list[i]
      setOverrides((o) => ({ ...o, [res.asset_id]: res }))
      setVersions((v) => ({ ...v, [res.asset_id]: (v[res.asset_id] || 0) + 1 }))
    }
    restyleAppliedRef.current = list.length
  }, [restyleJob])

  // Pick an anchor AND auto-restyle the other samples to match it.
  const pickAnchor = (assetId) => {
    setStyleAnchorId(assetId)
    guard(async () => {
      const r = await api.restyle(sessionId, {
        style_asset_id: assetId, scope: 'samples', ...opts,
      })
      if (r.job_id) setRestyleJobId(r.job_id)
    })
  }
  const restyleAll = () => {
    if (!styleAnchorId) return
    guard(async () => {
      const r = await api.restyle(sessionId, {
        style_asset_id: styleAnchorId, scope: 'all', ...(fullOpts || opts),
      })
      if (r.job_id) setRestyleJobId(r.job_id)
    })
  }
  const restyling = restyleJobId && restyleJob?.state !== 'done'

  const regeneratingId = regenAssetId && regenJob?.state !== 'done' ? regenAssetId : null
  const selected = items.find((i) => i.asset_id === selectedId) || null
  const hasDecor = !!decorName
  const stickerSrc = selected?.status === 'ok'
    ? api.imageUrl(sessionId, selected.file, versions[selected.asset_id] || 0) : null

  const doRegen = () => {
    if (!selected) return
    setRegenAssetId(selected.asset_id)
    guard(async () => {
      const r = await api.regenerate(sessionId, {
        asset_id: selected.asset_id, ...fullOpts, feedback: regenNote,
        style_asset_id: styleAnchorId || '',
      })
      setRegenJobId(r.job_id)
    })
  }

  const saveAndDownload = () => {
    if (!batchName.trim()) { toast.error('Enter a batch name first.'); return }
    setSaving(true)
    guard(async () => {
      const r = await api.saveBatch(sessionId, { batch_name: batchName.trim(), ...decorLayout })
      toast.success(`Saved batch "${r.batch}" (${r.count} stickers).`)
      window.location.href = api.batchDownloadUrl(sessionId, r.batch)
    }).finally(() => setSaving(false))
  }

  // ---- Full generation page (master-detail) --------------------------------
  if (page === 'full') {
    return (
      <div className="h-screen flex bg-muted/20">
        <div className="w-72 shrink-0">
          <PersonList
            items={items}
            total={fullJob?.total || 0}
            sessionId={sessionId}
            versions={versions}
            selected={selectedId}
            onSelect={setSelectedId}
            onBack={() => setPage('setup')}
            regeneratingId={regeneratingId}
            anchorId={styleAnchorId}
          />
        </div>

        <div className="flex-1 overflow-y-auto p-6 flex flex-col items-center gap-3">
          <div className="w-full max-w-[560px]">
            <h2 className="text-base font-semibold">Position the text decor</h2>
            <p className="text-xs text-muted-foreground">
              Drag / resize once — this layout is reused for everyone. Anchored bottom-left.
            </p>
          </div>
          {selected?.status === 'ok' ? (
            <StickerCanvas
              stickerSrc={stickerSrc}
              decorSrc={hasDecor ? api.textDecorUrl(sessionId) : null}
              layout={decorLayout}
              onLayoutChange={setDecorLayout}
            />
          ) : (
            <div className="w-[450px] h-[450px] rounded-lg border grid place-items-center bg-muted text-sm text-muted-foreground">
              {selected ? `Failed: ${selected.error}` : 'Waiting for a generated sticker…'}
            </div>
          )}
          {!hasDecor && (
            <p className="text-xs text-muted-foreground">No text decor uploaded — download will be the plain stickers.</p>
          )}
        </div>

        <aside className="w-80 shrink-0 border-l bg-background p-4 flex flex-col gap-5 overflow-y-auto">
          <div>
            <JobHeader job={fullJob} />
          </div>

          <div className="flex flex-col gap-2 border-b pb-4">
            <Label className="text-xs">Style anchor</Label>
            <p className="text-xs text-muted-foreground truncate">
              {styleAnchorId
                ? (items.find((i) => i.asset_id === styleAnchorId)?.name || styleAnchorId)
                : (referenceName ? 'Uploaded reference' : 'none')}
            </p>
            {selected?.status === 'ok' && selected.asset_id !== styleAnchorId && (
              <Button variant="outline" size="sm" onClick={() => setStyleAnchorId(selected.asset_id)}
                disabled={restyling || busy}>
                Set this as style anchor
              </Button>
            )}
            {styleAnchorId && (
              <Button variant="outline" size="sm" onClick={restyleAll} disabled={restyling || busy}>
                {restyling ? 'Restyling…' : 'Restyle whole batch to anchor'}
              </Button>
            )}
            {restyling && <JobHeader job={restyleJob} />}
          </div>

          <div className="flex flex-col gap-2">
            <Label htmlFor="batch">Batch name</Label>
            <Input id="batch" value={batchName} placeholder="e.g. offsite-2026"
              onChange={(e) => setBatchName(e.target.value)} />
            <Button onClick={saveAndDownload} disabled={saving || busy || !fullJob}>
              {saving ? 'Saving…' : 'Save & download all'}
            </Button>
          </div>

          {selected && (
            <div className="flex flex-col gap-2 border-t pt-4">
              <div className="flex items-center gap-2">
                <span className="font-medium truncate">{selected.name || selected.asset_id}</span>
                {selected.status === 'ok'
                  ? <Badge variant="secondary">ready</Badge>
                  : <Badge variant="destructive">failed</Badge>}
                {selected.reused && <Badge variant="outline">reused</Badge>}
              </div>
              <Label htmlFor="note" className="text-xs">Regenerate this one</Label>
              <Textarea id="note" rows={3} placeholder="What's wrong? e.g. hand looks off, face too dark…"
                value={regenNote} onChange={(e) => setRegenNote(e.target.value)}
                disabled={!!regeneratingId} />
              <Button variant="outline" onClick={doRegen} disabled={!!regeneratingId || busy}>
                {regeneratingId === selected.asset_id ? 'Regenerating…' : 'Regenerate'}
              </Button>
            </div>
          )}

          <div className="text-[11px] text-muted-foreground border-t pt-3">
            <div className="font-medium mb-1">Layout (bottom-left)</div>
            <pre className="whitespace-pre-wrap">{JSON.stringify(decorLayout, (k, v) => typeof v === 'number' ? Number(v.toFixed(3)) : v, 2)}</pre>
          </div>
        </aside>
      </div>
    )
  }

  // ---- Setup page ----------------------------------------------------------
  const sampleReady = sampleJob?.state === 'done'
  return (
    <div className="min-h-screen bg-muted/30">
      <header className="border-b bg-background">
        <div className="mx-auto max-w-6xl px-6 py-3">
          <h1 className="text-lg font-semibold">Sticker Generator</h1>
          <p className="text-xs text-muted-foreground">Scene-fit sticker pipeline · setup</p>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-6 py-6 grid grid-cols-1 lg:grid-cols-[340px_1fr] gap-6 items-start">
        <div className="flex flex-col gap-6">
          <Card>
            <CardHeader><CardTitle className="text-base">1 · Contacts CSV</CardTitle></CardHeader>
            <CardContent className="flex flex-col gap-3">
              <FileDrop accept=".csv" onFile={onCsv} label="Contacts CSV" filename={csvName} disabled={busy} />
              {report && (
                <div className="flex flex-col gap-2">
                  <div className="flex gap-2 flex-wrap">
                    <Badge>{report.valid_row_count} ready</Badge>
                    {report.errors?.length > 0 && <Badge variant="destructive">{report.errors.length} flagged</Badge>}
                    <Badge variant="secondary">{report.row_count} rows</Badge>
                  </div>
                  {report.errors?.length > 0 && (
                    <ul className="text-xs text-muted-foreground list-disc pl-4 space-y-0.5">
                      {report.errors.map((e, i) => <li key={i}>{e}</li>)}
                    </ul>
                  )}
                </div>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader><CardTitle className="text-base">2 · Scene image</CardTitle></CardHeader>
            <CardContent className="flex flex-col gap-3">
              <FileDrop accept="image/*" onFile={onScene} label="Scene image" filename={sceneName} disabled={busy || !sessionId} />
              {!sessionId && <p className="text-xs text-muted-foreground">Upload the CSV first.</p>}
              {scenePreview && <div className="rounded-lg overflow-hidden border" style={CHECKER}><img src={scenePreview} alt="scene" className="w-full object-contain max-h-56" /></div>}
            </CardContent>
          </Card>

          <Card>
            <CardHeader><CardTitle className="text-base">3 · Text decor <span className="text-xs font-normal text-muted-foreground">(optional)</span></CardTitle></CardHeader>
            <CardContent className="flex flex-col gap-3">
              <FileDrop accept="image/*" onFile={onDecor} label="Text decor" filename={decorName} disabled={busy || !sessionId} />
              {decorPreview && <div className="rounded-lg overflow-hidden border" style={CHECKER}><img src={decorPreview} alt="text decor" className="w-full object-contain max-h-56" /></div>}
            </CardContent>
          </Card>

          <Card>
            <CardHeader><CardTitle className="text-base">4 · Reference sticker <span className="text-xs font-normal text-muted-foreground">(optional)</span></CardTitle></CardHeader>
            <CardContent className="flex flex-col gap-3">
              <FileDrop accept="image/*" onFile={onReference} label="Reference / style exemplar" filename={referenceName} disabled={busy || !sessionId} />
              <p className="text-xs text-muted-foreground">Every sticker (incl. the samples) will match this style. A picked sample can override it.</p>
              {referencePreview && <div className="rounded-lg overflow-hidden border" style={CHECKER}><img src={referencePreview} alt="reference" className="w-full object-contain max-h-56" /></div>}
            </CardContent>
          </Card>
        </div>

        <div className="flex flex-col gap-6">
          <Card>
            <CardHeader><CardTitle className="text-base">5 · Prompt & style</CardTitle></CardHeader>
            <CardContent className="flex flex-col gap-4">
              <div className="flex flex-col gap-2">
                <Label htmlFor="prompt">Prompt</Label>
                <Textarea id="prompt" rows={3} value={prompt}
                  placeholder="e.g. warm lighting, confident smile, holding a coffee mug…"
                  onChange={(e) => setPrompt(e.target.value)} />
              </div>
              <div className="grid grid-cols-3 gap-4">
                <div className="flex flex-col gap-2">
                  <Label>Theme</Label>
                  <Select value={theme} onValueChange={setTheme}>
                    <SelectTrigger><SelectValue /></SelectTrigger>
                    <SelectContent>
                      {THEMES.map((t) => <SelectItem key={t} value={t}>{THEME_LABELS[t]}</SelectItem>)}
                    </SelectContent>
                  </Select>
                </div>
                <div className="flex flex-col gap-2">
                  <Label>Framing</Label>
                  <Select value={framing} onValueChange={setFraming}>
                    <SelectTrigger><SelectValue /></SelectTrigger>
                    <SelectContent>
                      <SelectItem value="portrait">Portrait (bust)</SelectItem>
                      <SelectItem value="half">Half (waist up)</SelectItem>
                      <SelectItem value="full">Full figure</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
                <div className="flex flex-col gap-2">
                  <Label>Composition</Label>
                  <Select value={composition} onValueChange={setComposition}>
                    <SelectTrigger><SelectValue /></SelectTrigger>
                    <SelectContent>
                      <SelectItem value="popout">Pop-out (3D)</SelectItem>
                      <SelectItem value="contained">Contained</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
              </div>
              <Button onClick={runSample} disabled={!canGenerate}>Generate 5 samples</Button>
              {!canGenerate && <p className="text-xs text-muted-foreground">Needs a valid CSV and a scene image.</p>}
            </CardContent>
          </Card>

          <Card>
            <CardHeader><CardTitle className="text-base">Style explorer <span className="text-xs font-normal text-muted-foreground">(optional)</span></CardTitle></CardHeader>
            <CardContent className="flex flex-col gap-3">
              <p className="text-xs text-muted-foreground">See how every theme × composition looks on the first contact, then click one to select it.</p>
              <Button variant="outline" onClick={runExplore} disabled={!canGenerate}>
                Explore styles ({THEMES.length * COMPOSITIONS.length} previews)
              </Button>
              {previewJob && (
                <>
                  <JobHeader job={previewJob} />
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                    {(previewJob.items || []).map((it) => {
                      const sel = it.theme === theme && it.composition === composition
                      return (
                        <button key={it.label} type="button"
                          onClick={() => it.status === 'ok' && pickCombo(it.theme, it.composition)}
                          className={['flex flex-col items-center gap-1 rounded-lg border p-1',
                            sel ? 'ring-2 ring-primary' : 'hover:bg-muted/50'].join(' ')}>
                          <div className="w-full aspect-square rounded overflow-hidden" style={it.status === 'ok' ? CHECKER : undefined}>
                            {it.status === 'ok'
                              ? <img src={api.previewImageUrl(sessionId, it.file)} alt={it.label} className="w-full h-full object-contain" />
                              : <div className="w-full h-full grid place-items-center bg-destructive/10 text-destructive text-[9px] p-1 text-center">failed</div>}
                          </div>
                          <span className="text-[10px] text-muted-foreground">{THEME_LABELS[it.theme]} · {it.composition}</span>
                        </button>
                      )
                    })}
                    {previewJob.completed < previewJob.total &&
                      Array.from({ length: previewJob.total - previewJob.completed }).map((_, i) => (
                        <div key={`pph-${i}`} className="aspect-square rounded-lg border grid place-items-center bg-muted animate-pulse">
                          <Badge variant="secondary">{i === 0 ? '…' : ''}</Badge>
                        </div>
                      ))}
                  </div>
                </>
              )}
            </CardContent>
          </Card>

          {sampleJob && (
            <Card>
              <CardHeader><CardTitle className="text-base">Sample preview</CardTitle></CardHeader>
              <CardContent className="flex flex-col gap-4">
                <JobHeader job={sampleJob} />
                {styleAnchorId && (
                  <p className="text-xs text-muted-foreground">
                    {restyling ? 'Matching the other samples to the anchor…'
                      : 'Others match the picked style anchor. Click another to re-anchor.'}
                  </p>
                )}
                <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-5 gap-3">
                  {(sampleJob.items || []).map((it) => (
                    <SampleThumb key={it.asset_id} item={it} sessionId={sessionId}
                      isAnchor={styleAnchorId === it.asset_id} onPick={pickAnchor}
                      version={versions[it.asset_id] || 0} restyling={restyling} />
                  ))}
                  {sampleJob.completed < sampleJob.total &&
                    Array.from({ length: sampleJob.total - sampleJob.completed }).map((_, i) => (
                      <div key={`ph-${i}`} className="aspect-square rounded-lg border grid place-items-center bg-muted animate-pulse">
                        <Badge variant="secondary">{i === 0 ? 'generating…' : 'queued'}</Badge>
                      </div>
                    ))}
                </div>
                {sampleReady && (
                  <div className="flex gap-3">
                    <Button variant="outline" onClick={runSample} disabled={busy}>Regenerate samples</Button>
                    <Button onClick={() => setPage('full')} disabled={busy}>Proceed to full generation →</Button>
                  </div>
                )}
              </CardContent>
            </Card>
          )}
        </div>
      </main>
    </div>
  )
}
