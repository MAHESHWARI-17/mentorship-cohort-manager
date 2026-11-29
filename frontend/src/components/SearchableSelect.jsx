import React, { useMemo, useState } from 'react';
import { ChevronDown, Search, Check } from 'lucide-react';

/** Searchable replacement for native select. Keeps the existing value/onChange contract. */
export function SearchableSelect({ value = '', onChange, children, className = '', disabled = false, ...props }) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const options = useMemo(() => {
    const flatten = (nodes, group = '') => React.Children.toArray(nodes).flatMap((child) => {
      if (!React.isValidElement(child)) return [];
      if (child.type === 'option') return [{ value: String(child.props.value ?? child.props.children ?? ''), label: `${group}${String(child.props.children ?? '')}`, disabled: child.props.disabled }];
      if (child.type === 'optgroup') return flatten(child.props.children, child.props.label ? `${child.props.label} · ` : group);
      return [];
    });
    return flatten(children);
  }, [children]);
  const selected = options.find((option) => option.value === String(value));
  const filtered = options.filter((option) => option.label.toLowerCase().includes(query.trim().toLowerCase()));
  const emit = (next) => { onChange?.({ target: { value: next } }); setOpen(false); setQuery(''); };
  return <div className="relative min-w-0">
    <button type="button" disabled={disabled} onClick={() => setOpen((current) => !current)} className={`${className} flex w-full items-center justify-between gap-2 text-left disabled:cursor-not-allowed disabled:opacity-50`} aria-haspopup="listbox" aria-expanded={open}>
      <span className="truncate">{selected?.label || options[0]?.label || 'Select an option'}</span><ChevronDown className="h-4 w-4 shrink-0 opacity-60" />
    </button>
    {open && <div className="absolute z-[80] mt-1 w-full min-w-[220px] overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xl">
      <div className="relative border-b border-slate-100 p-2"><Search className="absolute left-4 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400"/><input autoFocus value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search options…" className="w-full rounded-lg bg-slate-50 py-2 pl-8 pr-2 text-xs outline-none focus:ring-2 focus:ring-emerald-500" /></div>
      <div role="listbox" className="max-h-60 overflow-y-auto p-1">{filtered.map((option) => <button key={option.value} type="button" disabled={option.disabled} role="option" aria-selected={String(value) === option.value} onClick={() => emit(option.value)} className="flex w-full items-center justify-between rounded-lg px-3 py-2 text-left text-xs text-slate-700 hover:bg-emerald-50 disabled:opacity-40"><span>{option.label}</span>{String(value) === option.value && <Check className="h-3.5 w-3.5 text-emerald-600"/>}</button>)}{!filtered.length && <p className="px-3 py-4 text-center text-xs text-slate-400">No matching options</p>}</div>
    </div>}
    {open && <button type="button" aria-label="Close dropdown" className="fixed inset-0 z-[70] cursor-default" onClick={() => { setOpen(false); setQuery(''); }} />}
  </div>;
}
