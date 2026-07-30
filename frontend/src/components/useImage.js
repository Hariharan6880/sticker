import { useEffect, useState } from 'react'

// Minimal HTMLImageElement loader for react-konva (avoids the use-image dep).
export default function useImage(url) {
  const [img, setImg] = useState(null)
  useEffect(() => {
    if (!url) { setImg(null); return }
    const im = new window.Image()
    im.crossOrigin = 'anonymous'
    const onLoad = () => setImg(im)
    im.addEventListener('load', onLoad)
    im.src = url
    return () => im.removeEventListener('load', onLoad)
  }, [url])
  return img
}
