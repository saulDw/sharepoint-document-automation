const DOCX = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document';

export function downloadDocx(fileName: string, data: ArrayBuffer): void {
  const url = URL.createObjectURL(new Blob([data], { type: DOCX }));
  const link = document.createElement('a');
  link.href = url;
  link.download = fileName;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}
