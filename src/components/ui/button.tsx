import type { ButtonHTMLAttributes, ReactNode } from 'react'
import { cn } from '@/lib/utils'

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  active?: boolean
  children: ReactNode
}

export function Button({ active, className, children, type = 'button', ...props }: ButtonProps) {
  return (
    <button
      type={type}
      className={cn(
        'inline-flex h-7 items-center justify-center gap-1.5 rounded-md border px-2.5 text-[12px] font-medium transition focus:outline-none focus:ring-2 focus:ring-[var(--accent-bg)] disabled:pointer-events-none disabled:opacity-50',
        active
          ? 'border-transparent bg-[var(--accent)] text-[oklch(0.14_0.006_240)] hover:brightness-105'
          : 'border-[var(--border)] bg-[var(--panel)] text-[var(--text)] hover:bg-[var(--panel-2)]',
        className,
      )}
      {...props}
    >
      {children}
    </button>
  )
}
