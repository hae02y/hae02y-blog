function resizedCanvas(bitmap: ImageBitmap, maxEdge: number) {
  const scale = Math.min(1, maxEdge / Math.max(bitmap.width, bitmap.height));
  const canvas = document.createElement('canvas');
  canvas.width = Math.max(1, Math.round(bitmap.width * scale));
  canvas.height = Math.max(1, Math.round(bitmap.height * scale));
  const ctx = canvas.getContext('2d');
  if (!ctx) throw new Error('표지 사진을 변환하지 못했어요. 다른 사진을 선택해 주세요.');
  ctx.fillStyle = '#fff';
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  return canvas;
}

async function encode(canvas: HTMLCanvasElement, type: string, quality: number) {
  const blob = await new Promise<Blob | null>(resolve => canvas.toBlob(resolve, type, quality));
  if (!blob) throw new Error('사진을 변환하지 못했어요. 다른 사진을 선택해 주세요.');
  return blob;
}

async function publicCover(bitmap: ImageBitmap) {
  const canvas = resizedCanvas(bitmap, 1280);
  let blob = await encode(canvas, 'image/webp', 0.82);
  // Browsers without WebP encoding can silently return a PNG.
  const type = blob.type === 'image/webp' ? 'image/webp' : 'image/jpeg';
  if (blob.type !== type) blob = await encode(canvas, type, 0.82);
  if (blob.size > 300 * 1024) blob = await encode(canvas, type, 0.72);
  if (blob.size > 300 * 1024) blob = await encode(resizedCanvas(bitmap, 960), type, 0.72);
  if (blob.type !== type) throw new Error('표지 변환을 지원하지 않는 브라우저입니다.');
  return new File([blob], type === 'image/webp' ? 'cover.webp' : 'cover.jpg', { type });
}

export async function prepareCover(file: File) {
  const bitmap = await createImageBitmap(file).catch(() => null);
  if (!bitmap) throw new Error('사진을 열 수 없어요. JPG 또는 PNG로 다시 올려 주세요.');
  try {
    // Keep OCR independent of the smaller image sent to public storage.
    const ocr = await encode(resizedCanvas(bitmap, 1800), 'image/jpeg', 0.9);
    const upload = await publicCover(bitmap);
    return { upload, local: new File([ocr], 'scan.jpg', { type: ocr.type }) };
  } finally {
    bitmap.close();
  }
}

type CoverLine = { text: string; height: number; confidence: number };
const credit = /^(?:저자\s*[:：]?\s*|글\s+|by\s+)(.+)$|^(.+?)(?:\s*지음|\s*지은이|\s+저|\s*씀)(?:\s|$)/i;

function titleFrom(lines: CoverLine[]) {
  const candidates = lines.filter(({ text, confidence }) =>
    confidence >= 65 &&
    (/[가-힣]{2}|[0-9]{2}/.test(text) || (/[a-z]{3}/i.test(text) && confidence >= 85)) &&
    !credit.test(text) && !/옮김|번역|출판사|[ㅏ-ㅣㄱ-ㅎ=|]/.test(text));
  const largest = Math.max(...candidates.map(line => line.height));
  // Avoid selecting a small subtitle when the large lettering was unreadable.
  const prominent = Math.max(...lines.filter(line => /[가-힣]{2}/.test(line.text)).map(line => line.height));
  if (largest < prominent * 0.65) return '';
  return candidates.filter(line => line.height >= largest * 0.76 && line.height >= 0.055)
    .slice(0, 3).map(line => line.text).join(' ');
}

// A second pass separates light lettering from dark artwork and enlarges small covers.
async function highContrast(file: File) {
  const bitmap = await createImageBitmap(file);
  const canvas = document.createElement('canvas');
  canvas.height = 1000;
  canvas.width = Math.min(1800, Math.round(bitmap.width * canvas.height / bitmap.height));
  const ctx = canvas.getContext('2d');
  if (!ctx) {
    bitmap.close();
    throw new Error('사진 명암을 조정할 수 없어요.');
  }
  ctx.imageSmoothingQuality = 'high';
  ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  bitmap.close();
  const pixels = ctx.getImageData(0, 0, canvas.width, canvas.height);
  const rgb = pixels.data;
  for (let i = 0; i < rgb.length; i += 4) {
    const dark = rgb[i] + rgb[i + 1] + rgb[i + 2] < 3 * 115;
    rgb[i] = rgb[i + 1] = rgb[i + 2] = dark ? 0 : 255;
  }
  ctx.putImageData(pixels, 0, 0);
  return canvas;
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
    async function recognize(image: File | HTMLCanvasElement): Promise<CoverLine[]> {
      const source = image instanceof File ? await createImageBitmap(image) : image;
      const height = source.height;
      if (source instanceof ImageBitmap) source.close();
      const { data } = await worker.recognize(image, {}, { blocks: true });
      return (data.blocks ?? []).flatMap(block => block.paragraphs.flatMap(p => p.lines))
        .map(({ text, bbox, confidence }) => ({
          text: text.trim().replace(/^[|.'`\s]+|[|\s]+$/g, ''),
          height: (bbox.y1 - bbox.y0) / height,
          confidence,
        }))
        .filter(line => /[가-힣a-zA-Z0-9]/.test(line.text));
    }

    const original = await recognize(file);
    const title = titleFrom(original);
    const extra = !title
      ? await highContrast(file).then(recognize).catch(() => [])
      : [];
    const lines = [...original, ...extra];
    const match = lines.map(line => line.text.match(credit)).find(Boolean);
    return {
      title: title || titleFrom(extra),
      author: (match?.[1] ?? match?.[2] ?? '').trim(),
      lines: Array.from(new Set(lines
        .filter(line => line.confidence >= 40 || line.text.length > 3)
        .sort((a, b) => b.confidence - a.confidence)
        .map(line => line.text))),
    };
  } finally {
    await worker.terminate();
  }
}
