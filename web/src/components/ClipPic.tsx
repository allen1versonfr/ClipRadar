import { useState } from 'react'

/** A clip's picture. A rendered clip shows a frame of itself (/api/queue/thumb), as tall as it will be posted; anything
 *  else, or one whose file has gone, the picture of its moment in the stream, cropped by the box it's in. */
export function ClipPic({ item, rendered, thumb, stamp = 0, className }: {
  item: string; rendered: boolean; thumb: string
  /** changes when the clip is rendered again, so its picture is asked for again */
  stamp?: number | undefined; className?: string
}) {
  const own = `/api/queue/thumb/${item}${stamp ? `?v=${Math.round(stamp)}` : ''}`
  const tries = [rendered && item ? own : '', thumb].filter(Boolean)
  const [bad, setBad] = useState<string[]>([])
  const src = tries.find(t => !bad.includes(t))
  return src ? <img className={className} src={src} alt="" loading="lazy" decoding="async" draggable={false}
    onError={() => setBad(b => [...b, src])} /> : null
}
