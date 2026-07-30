import { useEffect, useRef } from 'react'
import { Stage, Layer, Image as KImage, Transformer } from 'react-konva'
import useImage from './useImage'

const SIZE = 450

const CHECKER = {
  backgroundImage:
    'linear-gradient(45deg,#e2e2e5 25%,transparent 25%),linear-gradient(-45deg,#e2e2e5 25%,transparent 25%),linear-gradient(45deg,transparent 75%,#e2e2e5 75%),linear-gradient(-45deg,transparent 75%,#e2e2e5 75%)',
  backgroundSize: '16px 16px',
  backgroundPosition: '0 0,0 8px,8px -8px,-8px 0',
}

// Canvas playground: the selected sticker (base) + the shared text-decor
// overlay (draggable / resizable). Layout is bottom-left fractions:
//   x = decor left / SIZE, y = decor bottom-from-canvas-bottom / SIZE,
//   w = decor width / SIZE  (aspect preserved).
export default function StickerCanvas({ stickerSrc, decorSrc, layout, onLayoutChange }) {
  const base = useImage(stickerSrc)
  const decor = useImage(decorSrc)
  const decorRef = useRef(null)
  const trRef = useRef(null)

  const natW = decor?.width || 1
  const natH = decor?.height || 1
  const dw = layout.w * SIZE
  const dh = dw * (natH / natW)
  const dx = layout.x * SIZE
  const dy = SIZE - layout.y * SIZE - dh   // bottom-left -> konva top-left/y-down

  // Attach the transformer to the decor node once it's on the canvas.
  useEffect(() => {
    if (decor && decorRef.current && trRef.current) {
      trRef.current.nodes([decorRef.current])
      trRef.current.getLayer()?.batchDraw()
    }
  }, [decor, stickerSrc])

  // Convert a konva node's box back into bottom-left fractions.
  const commit = (node) => {
    const w = node.width() * node.scaleX()
    const h = node.height() * node.scaleY()
    node.scaleX(1); node.scaleY(1); node.width(w); node.height(h)
    onLayoutChange({
      w: w / SIZE,
      x: node.x() / SIZE,
      y: (SIZE - node.y() - h) / SIZE,
    })
  }

  return (
    <div className="rounded-lg border overflow-hidden" style={{ width: SIZE, height: SIZE, ...CHECKER }}>
      <Stage width={SIZE} height={SIZE}>
        <Layer>
          {base && <KImage image={base} width={SIZE} height={SIZE} listening={false} />}
          {decor && (
            <>
              <KImage
                ref={decorRef}
                image={decor}
                x={dx}
                y={dy}
                width={dw}
                height={dh}
                draggable
                onDragEnd={(e) => commit(e.target)}
                onTransformEnd={(e) => commit(e.target)}
              />
              <Transformer
                ref={trRef}
                keepRatio
                rotateEnabled={false}
                enabledAnchors={['top-left', 'top-right', 'bottom-left', 'bottom-right']}
                boundBoxFunc={(oldBox, newBox) => (newBox.width < 20 ? oldBox : newBox)}
              />
            </>
          )}
        </Layer>
      </Stage>
    </div>
  )
}
