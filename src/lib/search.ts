import 'server-only';
import { sql } from 'drizzle-orm';
import { getDb, schema } from '@/db';

export const categories = { all: '전체', blog: 'TECH', essay: '에세이', book: '책' };
export type Category = keyof typeof categories;

export function normalize(value: string) {
  return value.normalize('NFKC').toLocaleLowerCase('ko-KR');
}

function markdownToSearchText(content: string): string {
  return content
    .replace(/^```[^\n]*$/gm, ' ')
    .replace(/`([^`]+)`/g, '$1')
    .replace(/!\[[^\]]*\]\([^)]*\)/g, ' ')
    .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
    .replace(/<[^>]+>/g, ' ')
    .replace(/^#{1,6}\s+/gm, '')
    .replace(/[>*_~|]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

async function buildIndex() {
  const { slug, title, date, description, tags, content, type } = schema.posts;
  const books = schema.books;
  const [posts, library] = await Promise.all([
    getDb().select({ slug, title, date, description, tags, content, type }).from(schema.posts),
    getDb().select({
      slug: books.slug, title: books.title, date: books.readDate, description: books.description,
      author: books.author, content: books.content,
    }).from(books),
  ]);
  return [
    ...posts.flatMap(post => {
      if (post.type !== 'blog' && post.type !== 'essay') return [];
      const kind = post.type;
      const path = post.slug.split('/').map(encodeURIComponent).join('/');
      return [{ ...post, kind, author: '', href: `/${kind === 'blog' ? 'blog' : 'Insight'}/${path}/` } as const];
    }),
    ...library.map(book => ({
      ...book, kind: 'book' as const, tags: [] as string[], href: `/Insight/books/${encodeURIComponent(book.slug)}/`,
    })),
  ].map(({ content, ...item }) => {
    const text = markdownToSearchText(content);
    const fields = [item.title, item.author, ...item.tags, item.description, text];
    return { ...item, text, searchable: normalize(fields.join(' ')) };
  }).sort((a, b) => (b.date ?? '').localeCompare(a.date ?? '') || a.href.localeCompare(b.href));
}

// One snapshot per warm process. PostgreSQL row versions change even on direct
// edits that leave updated_at untouched. Never cache individual search queries.
let snapshot: { revision: string; index: ReturnType<typeof buildIndex> } | undefined;

export async function search(terms: string[]) {
  if (!terms.length) return [];
  const { rows } = await getDb().execute<{ revision: string }>(sql`
    select concat(
      (select string_agg(id || ':' || xmin::text, ',' order by id) from posts),
      '/',
      (select string_agg(id || ':' || xmin::text, ',' order by id) from books)
    ) as revision
  `);
  const revision = rows[0].revision;
  if (snapshot?.revision !== revision) {
    const index = buildIndex();
    snapshot = { revision, index };
    index.catch(() => {
      if (snapshot?.index === index) snapshot = undefined;
    });
  }
  return (await snapshot.index).filter(item => terms.every(term => item.searchable.includes(term)));
}
