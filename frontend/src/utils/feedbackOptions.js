export function parseSelectOptions(value) {
  const text = Array.isArray(value) ? value.join(',') : (value || '');
  return [...new Set(text.split(',').map(option => option.trim()).filter(Boolean))];
}
