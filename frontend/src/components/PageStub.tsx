import type { ReactNode } from 'react'

interface PageStubProps {
  title: string
  description: string
  badge?: string
  children?: ReactNode
}

export function PageStub({ title, description, badge = 'Foundation Stub', children }: PageStubProps) {
  return (
    <div className="space-y-6">
      <div className="bg-slate-900 border border-slate-800 rounded-xl p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-xl font-semibold text-slate-100">{title}</h2>
            <p className="text-sm text-slate-400 mt-1">{description}</p>
          </div>
          <span className="px-2.5 py-1 rounded-md text-xs font-medium bg-slate-800 text-cyan-300 border border-slate-700">
            {badge}
          </span>
        </div>
        {children && <div className="mt-6">{children}</div>}
      </div>
    </div>
  )
}
