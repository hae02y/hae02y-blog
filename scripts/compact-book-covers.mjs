// One-time removal of the three replaced photos. Pin both URLs and both file contents.
import { createHash } from 'node:crypto';
import { list, head, del } from '@vercel/blob';
import pg from 'pg';

const matches = [
  [
    "b1dd6de8669dcb257f0a4f66fcf200426be64b13e974c3415b7bd66e428d1d51",
    "d98b50287ec9fc3026f6965d30e22ffa06243c989e8dbaf488a786b653660914",
    "a1dd65173eee342b8385301e68d7d41bf9e952f5d8f4328ef212a6f27e9bd348",
    "f12bde17503521010a2f06611dcc0c5515d61da3a0dfbf4d2caa05060ed4a837"
  ],
  [
    "035727138d3e58ee34b0ecfda3db3661694384e0f370c0cca4ee2e8e183c6e5e",
    "567e5f31d223e2a923628e756fe72fa4dffd16e5ea3b0192cab1a4a61ef1996f",
    "30c6263afdba83ca2b8da36534e195e88380835ab9835e23447c65299d9ed0ce",
    "f0c6097e1e731cfa3478d0d74a54bd34ce8be9f4387233c147d5b659f824b773"
  ],
  [
    "177340fbb9bb66520073b72e9ba3578e944a894cd50c3f58a1a80de1ec91e052",
    "d1572cfcd2dc8ea0711ece505ad58622835bdacc352763304bd71abdb9262ec0",
    "70d2be460b898fa047c7144749b33ff7459182a60a33accc33b252370da9176f",
    "8a178362bb86b83b5f585c87dd1870586c03f4fe5ec22d7c21cc001a7ad6ebc5"
  ]
];
const digest = data => createHash('sha256').update(data).digest('hex');

async function verify(url, expected) {
  const response = await fetch(url, { redirect: 'error', signal: AbortSignal.timeout(20000) });
  if (!response.ok || digest(Buffer.from(await response.arrayBuffer())) !== expected) {
    throw new Error('Content mismatch');
  }
}

async function cleanup(db) {
  const { rows } = await db.query('SELECT cover FROM books WHERE cover IS NOT NULL');
  const pending = [];
  let cursor;
  do {
    const page = await list({ prefix: 'uploads/', cursor });
    for (const { url } of page.blobs) {
      const match = matches.find(item => item[0] === digest(url));
      if (!match) continue;
      const current = rows.find(row => digest(row.cover) === match[2]);
      if (!current) throw new Error('Replacement missing');
      const old = await head(url);
      if (!old.etag || old.url !== url) throw new Error('Missing precondition');
      await verify(current.cover, match[3]);
      await verify(url, match[1]);
      const refs = await db.query(`
        SELECT 1 FROM books b WHERE strpos(to_jsonb(b)::text, $1) > 0
        UNION ALL SELECT 1 FROM posts p WHERE strpos(to_jsonb(p)::text, $1) > 0
        UNION ALL SELECT 1 FROM apps a WHERE strpos(to_jsonb(a)::text, $1) > 0
      `, [old.pathname]);
      if (refs.rowCount) throw new Error('Original still referenced');
      pending.push(old);
    }
    cursor = page.cursor;
  } while (cursor);
  for (const old of pending) {
    await del(old.url, { ifMatch: old.etag });
  }
  console.log('Replaced photos removed:', pending.length);
}

if (process.env.VERCEL_ENV === 'production' && process.env.VERCEL_GIT_COMMIT_REF === 'main') {
  const db = new pg.Client({ connectionString: process.env.DATABASE_URL });
  try {
    await db.connect();
    await cleanup(db);
  } catch (error) {
    console.error('Cover cleanup failed:', error.name, error.code);
    process.exitCode = 1;
  } finally {
    await db.end();
  }
}
