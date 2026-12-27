// Stay below the multipart request limit, including form headers.
const uploadLimit = 4 * 1024 * 1024;

async function compress(file: File): Promise<File> {
  if (file.size < 256 * 1024 || !['image/jpeg', 'image/png'].includes(file.type)) return file;
  // acTL precedes the first IDAT in animated PNGs. Keep animation intact.
  if (file.type === 'image/png') {
    const bytes = new DataView(await file.arrayBuffer());
    for (let i = 8; i + 8 <= bytes.byteLength; i += 12 + bytes.getUint32(i)) {
      const chunk = bytes.getUint32(i + 4);
      if (chunk === 0x6163544c) return file;
      if (chunk === 0x49444154) break;
    }
  }
  const bitmap = await createImageBitmap(file);
  try {
    const canvas = document.createElement('canvas');
    const context = canvas.getContext('2d');
    if (!context) return file;
    for (const edge of [2560, 1800, 1280]) {
      const scale = Math.min(1, edge / Math.max(bitmap.width, bitmap.height));
      canvas.width = Math.max(1, Math.round(bitmap.width * scale));
      canvas.height = Math.max(1, Math.round(bitmap.height * scale));
      context.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
      const blob = await new Promise<Blob | null>(resolve => canvas.toBlob(resolve, 'image/webp', 0.9));
      if (blob?.type !== 'image/webp') return file;
      if (blob.size <= uploadLimit && blob.size < file.size) {
        return new File([blob], file.name.replace(/\.[^.]+$/, '') + '.webp', { type: blob.type });
      }
      if (file.size <= uploadLimit) return file;
    }
    return file;
  } finally {
    bitmap.close();
  }
}

export async function prepareArticleImage(file: File) {
  const upload = await compress(file).catch(() => file);
  if (upload.size > uploadLimit) throw new Error('이미지를 4MB 이하로 줄인 후 다시 선택해 주세요.');
  return upload;
}
