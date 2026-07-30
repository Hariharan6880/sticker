import * as api from '../api'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'

function statusOf(item, regeneratingId) {
  if (item.asset_id === regeneratingId) return 'regenerating'
  return item.status === 'ok' ? 'ready' : 'failed'
}

// Left master list: every generated/queued person, selectable.
export default function PersonList({
  items, total, sessionId, versions, selected, onSelect, onBack, regeneratingId, anchorId,
}) {
  const ready = items.filter((i) => i.status === 'ok').length
  const pending = Math.max(0, total - items.length)

  return (
    <div className="flex flex-col h-full border-r bg-background">
      <div className="p-3 border-b flex items-center gap-2">
        <Button variant="ghost" size="sm" onClick={onBack}>←</Button>
        <span className="text-sm font-medium">{ready} / {total} ready</span>
      </div>
      <div className="flex-1 overflow-y-auto">
        {items.map((it) => {
          const st = statusOf(it, regeneratingId)
          const isSel = selected === it.asset_id
          const src = it.status === 'ok'
            ? api.imageUrl(sessionId, it.file, versions[it.asset_id] || 0) : null
          return (
            <button
              key={it.asset_id}
              onClick={() => onSelect(it.asset_id)}
              className={[
                'w-full flex items-center gap-3 px-3 py-2 text-left border-b',
                isSel ? 'bg-primary/10 border-l-2 border-l-primary' : 'hover:bg-muted/50',
              ].join(' ')}
            >
              <div className="w-9 h-9 rounded-full overflow-hidden border shrink-0 bg-muted">
                {src && <img src={src} alt="" className="w-full h-full object-cover" />}
              </div>
              <div className="min-w-0 flex-1">
                <div className="text-sm truncate">{it.name || it.asset_id}</div>
                <div className="flex gap-1 mt-0.5">
                  <Badge variant={st === 'ready' ? 'secondary' : st === 'failed' ? 'destructive' : 'outline'}>
                    {st}
                  </Badge>
                  {it.asset_id === anchorId && <Badge className="text-[10px]">anchor</Badge>}
                </div>
              </div>
            </button>
          )
        })}
        {Array.from({ length: pending }).map((_, i) => (
          <div key={`ph-${i}`} className="w-full flex items-center gap-3 px-3 py-2 border-b">
            <div className="w-9 h-9 rounded-full bg-muted animate-pulse shrink-0" />
            <Badge variant="outline">{i === 0 ? 'generating' : 'queued'}</Badge>
          </div>
        ))}
      </div>
    </div>
  )
}
