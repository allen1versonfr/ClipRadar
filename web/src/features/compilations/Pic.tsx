import { useState } from 'react'

/** A clip's or a compilation's picture. Nothing when it can't be made: the box behind it stays. */
export function Pic({ src }: { src: string }) {
  const [bad, setBad] = useState('')
  return bad === src ? null : <img src={src} alt="" loading="lazy" decoding="async" draggable={false} onError={() => setBad(src)} />
}
