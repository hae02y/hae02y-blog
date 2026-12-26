// One-time migration. Match only the three inspected EXIF-6 JPEGs, never arbitrary URLs.
import { createHash } from 'node:crypto';
import { put } from '@vercel/blob';
import pg from 'pg';
import codec from 'next/dist/server/lib/squoosh/impl.js';

const digest = data => createHash('sha256').update(data).digest('hex');
const sources = new Map([
  // URL digest, original content digest
  ['b1dd6de8669dcb25', 'd98b50287ec9fc30'],
  ['035727138d3e58ee', '567e5f31d223e2a9'],
  ['177340fbb9bb6652', 'd1572cfcd2dc8ea0'],
]);

async function download(url) {
  const response = await fetch(url, { redirect: 'error', signal: AbortSignal.timeout(25000) });
  if (!response.ok) throw new Error('Cover download failed');
  return Buffer.from(await response.arrayBuffer());
}

async function migrate(db) {
  const { rows } = await db.query('SELECT id, cover FROM books WHERE cover IS NOT NULL');
  const updates = [];
  for (const { id, cover } of rows) {
    const expected = sources.get(digest(cover).slice(0, 16));
    if (!expected) continue;
    const original = await download(cover);
    if (!digest(original).startsWith(expected)) throw new Error('Cover changed');
    const image = await codec.decodeBuffer(original);
    const resized = await codec.resize({ image, width: 1280, height: 0 });
    const rotated = await codec.rotate(resized, 1);
    const bytes = Buffer.from(await codec.encodeWebp(rotated, { quality: 82 }));
    if (rotated.width !== 960 || rotated.height !== 1280 || bytes.length >= original.length ||
        bytes.includes('EXIF')) throw new Error('Invalid cover output');
    const blob = await put('uploads/cover.webp', bytes, {
      access: 'public', addRandomSuffix: true, contentType: 'image/webp',
    });
    if (!(await download(blob.url)).equals(bytes)) throw new Error('Cover verification failed');
    updates.push([blob.url, id, cover]);
  }
  await db.query('BEGIN');
  try {
    for (const params of updates) {
      const result = await db.query('UPDATE books SET cover = $1 WHERE id = $2 AND cover = $3', params);
      if (result.rowCount !== 1) throw new Error('Concurrent cover edit');
    }
    await db.query('COMMIT');
    console.log('Compact book covers:', updates.length);
  } catch (err) {
    await db.query('ROLLBACK');
    throw err;
  }
}

if (process.env.VERCEL_ENV === 'production' && process.env.VERCEL_GIT_COMMIT_REF === 'main') {
  const db = new pg.Client({ connectionString: process.env.DATABASE_URL });
  try {
    await db.connect();
    await migrate(db);
  } catch {
    console.error('Book cover migration failed. Verify the active covers before retrying.');
    process.exitCode = 1;
  } finally {
    await db.end();
  }
}
