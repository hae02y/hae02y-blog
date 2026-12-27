import { createHash } from 'node:crypto';
import fs from 'node:fs/promises';
import sharp from 'sharp';

// The CMS can also reference remote URLs. Only index files actually copied by this build.
export async function buildArticleImages(files) {
  const index = {};
  const output = 'public/article-images';
  await fs.mkdir(output, { recursive: true });
  for (const file of files) {
    if (!/\.(png|jpe?g)$/i.test(file)) continue;
    const { size } = await fs.stat(file);
    if (size < 128 * 1024) continue;
    const data = await fs.readFile(file);
    if (data.includes(Buffer.from('acTL'))) continue;
    const image = sharp(data);
    const meta = await image.metadata();
    if (!meta.width || !meta.height || meta.orientation > 1 || meta.pages > 1) continue;
    const widths = [...new Set([640, 1080, 1600].map(w => Math.min(meta.width, w)))];
    const sources = [];
    for (const width of widths) {
      const encoded = await image.clone().resize({ width }).webp({ quality: 88 }).toBuffer();
      if (encoded.length >= size) {
        if (sources.length) sources.push(encodeURI(file.slice('public'.length)) + ' ' + meta.width + 'w');
        break;
      }
      const name = createHash('sha256').update(encoded).digest('hex').slice(0, 20) + '.webp';
      await fs.writeFile(output + '/' + name, encoded);
      sources.push(`/article-images/${name} ${width}w`);
    }
    if (sources.length) {
      index[file.slice('public'.length).normalize('NFC')] = {
        width: meta.width, height: meta.height, srcSet: sources.join(', '),
      };
    }
  }
  await fs.writeFile('src/lib/article-images.generated.json', JSON.stringify(index));
  console.log('Responsive article images:', Object.keys(index).length);
}
