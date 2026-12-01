import { cloneElement, isValidElement, useId, type ReactElement, type ReactNode } from 'react'

/** A short explanation that comes up when the pointer rests on a setting, or it has the keyboard's focus (5.7.4).
 *  Wraps the control itself; the text is also read out with it (aria-describedby). No text: the control as it is. */
export function Tip({ text, children, wide, start }: { text?: ReactNode; children: ReactElement; wide?: boolean; start?: boolean }) {
  const id = useId()
  if (!text || !isValidElement(children)) return children
  const child = cloneElement(children as ReactElement<{ 'aria-describedby'?: string }>, { 'aria-describedby': id })
  return (
    // start (5.9.0): the bubble starts at the control's left edge instead of centring on it, for a control at the left
    // of a narrow panel (Exports' clip panel), where a centred bubble ran off the panel's edge
    <span className={'tip' + (wide ? ' tip-wide' : '') + (start ? ' tip-start' : '')}>
      {child}
      <span role="tooltip" id={id} className="tip-bubble">{text}</span>
    </span>
  )
}

/** A small "?" next to a setting's name, for a setting whose control can't carry the explanation itself.
 *  Its own name never repeats the setting's ("What this does", the explanation read with it): a name with the setting
 *  in it would be found in place of the setting itself by anything looking the setting up by its name. */
export function Help({ text, label }: { text: ReactNode; label: string }) {
  return (
    <Tip text={text} wide>
      <button type="button" className="help-dot" aria-label="What this does" data-help={label}>?</button>
    </Tip>
  )
}
