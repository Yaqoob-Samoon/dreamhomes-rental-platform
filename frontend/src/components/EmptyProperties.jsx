import { Search } from 'lucide-react';

export default function EmptyProperties({ title = 'No properties found', message, children, icon: Icon = Search }) {
  return (
    <div className="dh-panel flex min-h-[240px] flex-col items-center justify-center gap-3 px-6 py-12 text-center">
      <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-brand-50 text-brand-700">
        <Icon aria-hidden="true" className="h-6 w-6" strokeWidth={1.75} />
      </div>
      <h2 className="text-lg font-semibold text-ink-900">{title}</h2>
      {message && <p className="max-w-sm text-sm leading-relaxed text-ink-600">{message}</p>}
      {children}
    </div>
  );
}
