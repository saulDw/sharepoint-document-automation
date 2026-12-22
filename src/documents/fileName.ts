/** Removes what Windows and SharePoint do not accept in file and folder names. */
export function safeName(name: string): string {
  return name
    .replace(/["*:<>?/\\|#%\u0000-\u001f]/g, ' ')
    .replace(/\s+/g, ' ')
    .replace(/^[ .~]+|[ .]+$/g, '')
    .slice(0, 100)
    .trim();
}

/** Builds a file name that is not in `taken` yet. */
export function documentFileName(reference: string, templateName: string, taken: string[]): string {
  const base = [reference, templateName].map(safeName).filter(Boolean).join(' - ');
  const used = new Set(taken.map((name) => name.toLowerCase()));
  let name = `${base}.docx`;
  for (let n = 2; used.has(name.toLowerCase()); n += 1) name = `${base} (${n}).docx`;
  return name;
}
