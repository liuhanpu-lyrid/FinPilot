import type { ButtonHTMLAttributes, ReactNode, SelectHTMLAttributes } from 'react'

const BUTTON = {
  primary: 'bg-teal text-white hover:bg-teal/90',
  secondary: 'border border-teal bg-white text-teal hover:bg-teal/5',
  danger: 'border border-danger bg-white text-danger hover:bg-red-50',
  ghost: 'text-navy underline',
} as const

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: keyof typeof BUTTON
}

export function Button({ variant = 'primary', className = '', type = 'button', ...props }: ButtonProps): ReactNode {
  return (
    <button
      type={type}
      className={`inline-flex min-h-11 items-center justify-center rounded-md px-4 py-2 text-sm font-semibold disabled:opacity-60 ${BUTTON[variant]} ${className}`}
      {...props}
    />
  )
}

export function Card({ title, children, className = '' }: { title?: string; children: ReactNode; className?: string }): ReactNode {
  return (
    <section className={`rounded-xl border border-slate-200 bg-white p-6 shadow-sm ${className}`}>
      {title ? <h2 className="text-lg font-semibold text-navy">{title}</h2> : null}
      {children}
    </section>
  )
}

export function MetricCard({ label, value }: { label: string; value: string }): ReactNode {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4">
      <p className="text-xs font-medium tracking-wide text-slate-500 uppercase">{label}</p>
      <p className="mt-2 text-2xl font-semibold text-navy">{value}</p>
    </div>
  )
}

export function Alert({ tone, children }: { tone: 'error' | 'success' | 'info'; children: ReactNode }): ReactNode {
  const styles = {
    error: 'border-danger/30 bg-red-50 text-danger',
    success: 'border-teal/30 bg-teal/5 text-teal',
    info: 'border-slate-200 bg-slate-50 text-slate-700',
  }[tone]
  return (
    <p role={tone === 'error' ? 'alert' : 'status'} className={`rounded-md border px-3 py-2 text-sm ${styles}`}>
      {children}
    </p>
  )
}

export function EmptyState({ children }: { children: ReactNode }): ReactNode {
  return <p className="mt-4 text-sm text-slate-600">{children}</p>
}

export function SelectField({ label, children, ...props }: SelectHTMLAttributes<HTMLSelectElement> & { label: string; children: ReactNode }): ReactNode {
  return (
    <label className="block text-sm font-medium text-navy">
      {label}
      <select className="mt-1 min-h-11 w-full rounded-md border border-slate-300 bg-white px-3 py-2" {...props}>
        {children}
      </select>
    </label>
  )
}
