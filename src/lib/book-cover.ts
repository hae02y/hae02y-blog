export async function prepareCover(file: File): Promise<File> {
  const bitmap = await createImageBitmap(file).catch(() => null);
  if (!bitmap) {
    if (file.size < 4_000_000) return file;
    throw new Error('사진을 열 수 없어요. JPG 또는 PNG로 다시 올려 주세요.');
  }
  const scale = Math.min(1, 1800 / Math.max(bitmap.width, bitmap.height));
  const canvas = document.createElement('canvas');
  canvas.width = Math.round(bitmap.width * scale);
  canvas.height = Math.round(bitmap.height * scale);
  const ctx = canvas.getContext('2d');
  if (!ctx) {
    bitmap.close();
    return file;
  }
  ctx.fillStyle = '#fff';
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  bitmap.close();
  const blob = await new Promise<Blob | null>(resolve => canvas.toBlob(resolve, 'image/jpeg', 0.9));
  return blob ? new File([blob], 'cover.jpg', { type: blob.type }) : file;
}

export async function readCover(file: File) {
  const { createWorker, PSM } = await import('tesseract.js');
  const worker = await createWorker(['kor', 'eng'], 1, {
    workerPath: '/book-ocr/worker.min.js',
    workerBlobURL: false,
    corePath: '/book-ocr',
    langPath: '/book-ocr',
    errorHandler: () => {}, // Handle rejected jobs in the form.
  });
  try {
    await worker.setParameters({ tessedit_pageseg_mode: PSM.SPARSE_TEXT });
    const { data } = await worker.recognize(file, {}, { blocks: true });
    const lines = (data.blocks ?? []).flatMap(block => block.paragraphs.flatMap(p => p.lines))
      .map(({ text, bbox }) => ({ text: text.trim(), height: bbox.y1 - bbox.y0 }))
      .filter(line => /[가-힣a-zA-Z0-9]/.test(line.text));
    const credit = /^(?:저자\s*[:：]?\s*|글\s+|by\s+)(.+)$|^(.+?)\s*(?:지음|지은이|저|씀)(?:\s|$)/i;
    const match = lines.map(line => line.text.match(credit)).find(Boolean);
    const author = (match?.[1] ?? match?.[2] ?? '').trim();
    const titles = lines.filter(line => !credit.test(line.text) && !/옮김|번역|출판사/.test(line.text));
    const largest = Math.max(...titles.map(line => line.height));
    const title = titles.filter(line => line.height >= largest * 0.8).slice(0, 3)
      .map(line => line.text).join(' ');
    return { title, author, lines: lines.map(line => line.text) };
  } finally {
    await worker.terminate();
  }
}
