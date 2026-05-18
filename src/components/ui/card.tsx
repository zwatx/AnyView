import type { HTMLAttributes, ReactNode } from 'react'
import { cn } from '@/lib/utils'

type CardProps = HTMLAttributes<HTMLElement> & {
  children: ReactNode
}

export function Card({ className, children, ...props }: CardProps) {
  return (
    <section
      className={cn('overflow-hidden rounded-lg border border-[var(--border)] bg-[var(--panel)]', className)}
      {...props}
    >
      {children}
    </section>
  )
}
