import type { ReactNode } from 'react'

/** 5.35.0: a screen with nothing in it says what it's for and gives the one next step as a button, instead of a
 *  sentence on an empty page. `action` goes to another screen (a #hash link), so it works without any state. */
export function EmptyState({ title, children, action, testId, role }: {
  title: string; children: ReactNode; action?: { href: string; label: string }; testId?: string; role?: 'status'
}) {
  return (
    <div className="empty-state" data-testid={testId} role={role}>
      <h2>{title}</h2>
      <p>{children}</p>
      {action && <a className="btn primary" href={action.href}>{action.label}</a>}
    </div>
  )
}
