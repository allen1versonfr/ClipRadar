import { useEffect, useRef } from 'react'

/** The room behind the video: a soft blur of the clip's own picture (docs/plans/fresh-look.md §2). The picture shrunk to a
 *  few pixels and stretched back, drawn once per clip: no live blur, so it costs nothing while the video plays. */
export function Room({ thumb }: { thumb: string }) {
  const cv = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    if (!thumb) return
    const img = new Image()
    img.onload = () => {
      const g = cv.current?.getContext('2d'), tiny = document.createElement('canvas')
      tiny.width = 8; tiny.height = 5
      const t = tiny.getContext('2d')
      if (!g || !t) return
      t.drawImage(img, 0, 0, 8, 5)
      g.imageSmoothingQuality = 'high'
      g.drawImage(tiny, 0, 0, g.canvas.width, g.canvas.height)
    }
    img.src = thumb
    return () => { img.onload = null }
  }, [thumb])
  return <canvas ref={cv} className="rv-room" width={128} height={80} aria-hidden="true" />
}
