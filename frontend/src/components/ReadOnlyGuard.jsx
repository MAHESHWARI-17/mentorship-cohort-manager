export function blockReadOnly(event) {
  const control = event.target.closest?.('button, input, select, textarea, [role="button"], a');
  if (!control || control.closest('[data-readonly-allow]')) return;
  if (control.tagName === 'A' && control.getAttribute('href')?.startsWith('/')) return;
  event.preventDefault(); event.stopPropagation();
}
