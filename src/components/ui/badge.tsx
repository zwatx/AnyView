import type { HTMLAttributes, ReactNode } from 'react'
import { cn } from '@/lib/utils'

type BadgeProps = HTMLAttributes<HTMLSpanElement> & {
  children: ReactNode
  tone?: 'neutral' | 'green' | 'red' | 'blue' | 'amber'
}

const tones = {
  neutral: 'border-[var(--border)] bg-[var(--panel-2)] text-[var(--text-2)]',
  green: 'border-transparent bg-[var(--ok-bg)] text-[var(--ok)]',
  red: 'border-transparent bg-[var(--err-bg)] text-[var(--err)]',
  blue: 'border-transparent bg-[var(--accent-bg)] text-[var(--accent)]',
  amber: 'border-transparent bg-[var(--warn-bg)] text-[var(--warn)]',
}

export function Badge({ tone = 'neutral', className, children, ...props }: BadgeProps) {
  return (
    <span
      className={cn('inline-flex h-[18px] items-center gap-[5px] rounded-full border px-[7px] text-[10.5px] font-medium leading-none', tones[tone], className)}
      {...props}
    >
      {children}
    </span>
  )
}
