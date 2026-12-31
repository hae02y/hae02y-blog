import 'server-only';
import { cache } from 'react';
import { and, count, eq, desc, inArray, sql } from 'drizzle-orm';
import readingTime from 'reading-time';
import { getDb, schema } from '@/db';
import type { PostRow } from '@/db/schema';
import type { InsightPostMeta, DocPage } from '@/lib/docs';

// ───────────────────────── Blog ─────────────────────────

export type BlogPost = {
  slug: string;
  title: string;
  date: string;
  updatedAt: string;
  description: string;
  authors: string[];
  tags: string[];
  content: string;
  readingTime: number;
  comments?: boolean;
  seriesSlug?: string | null;
  seriesOrder?: number | null;
  image?: string;
};
export type BlogPostMeta = Omit<BlogPost, 'content'>;
type PostLink = Pick<BlogPost, 'slug' | 'title' | 'tags'>;
export type RelatedPost = PostLink & Pick<BlogPost, 'readingTime'>;
export type BlogPostNavigation = { previous?: PostLink; next?: PostLink };

const POSTS_PER_PAGE = 10;

function rt(content: string): number {
  return Math.ceil(readingTime(content || '').minutes);
}

function rowToBlogPost(row: PostRow): BlogPost {
  return {
    slug: row.slug,
    title: row.title,
    date: row.date ?? '',
    updatedAt: row.updatedAt.toISOString(),
    description: row.description ?? '',
    authors: row.authors ?? [],
    tags: row.tags ?? [],
    content: row.content ?? '',
    readingTime: rt(row.content ?? ''),
    comments: row.comments,
    seriesSlug: row.seriesSlug,
    seriesOrder: row.seriesOrder,
    image: row.heroImage ?? undefined,
  };
}

function blogRows() {
  return getDb()
    .select()
    .from(schema.posts)
    .where(eq(schema.posts.type, 'blog'))
    .orderBy(desc(schema.posts.date), desc(schema.posts.id));
}

export async function getAllPosts(): Promise<BlogPost[]> {
  return (await blogRows()).map(rowToBlogPost);
}

export async function getAllPostsMeta(): Promise<BlogPostMeta[]> {
  return (await getAllPosts()).map(({ content, ...meta }) => meta);
}

export const getPostBySlug = cache(async (slug: string): Promise<BlogPost | undefined> => {
  const rows = await getDb()
    .select()
    .from(schema.posts)
    .where(and(eq(schema.posts.type, 'blog'), eq(schema.posts.slug, slug)))
    .limit(1);
  return rows[0] ? rowToBlogPost(rows[0]) : undefined;
});

export function getRecentPostCards() {
  const { slug, title, description, date, id, type } = schema.posts;
  return getDb().select({ slug, title, description, date }).from(schema.posts)
    .where(eq(type, 'blog')).orderBy(desc(date), desc(id)).limit(6);
}

export async function getPostLinks(current: BlogPost) {
  const { slug, title, tags, type, content, date, id } = schema.posts;
  const posts = await getDb().select({ slug, title, tags }).from(schema.posts)
    .where(eq(type, 'blog')).orderBy(desc(date), desc(id));
  const index = posts.findIndex(p => p.slug === current.slug);
  const navigation = index < 0 ? {} : { previous: posts[index + 1], next: posts[index - 1] };
  const currentTags = new Set(current.tags.map(t => t.toLowerCase()));
  const matches = posts
    .filter(p => p.slug !== current.slug)
    .map(p => ({ p, overlap: p.tags.filter(t => currentTags.has(t.toLowerCase())).length }))
    .filter(x => x.overlap > 0)
    .sort((a, b) => b.overlap - a.overlap)
    .slice(0, 3)
    .map(x => x.p);
  const bodies = matches.length ? await getDb().select({ slug, content }).from(schema.posts)
    .where(and(eq(type, 'blog'), inArray(slug, matches.map(p => p.slug)))) : [];
  const times = new Map(bodies.map(row => [row.slug, rt(row.content)]));
  return { navigation, relatedPosts: matches.map(p => ({ ...p, readingTime: times.get(p.slug) ?? 0 })) };
}

export async function getPostsByTag(tag: string): Promise<BlogPostMeta[]> {
  const { type, tags, date, id } = schema.posts;
  const rows = await getDb().select().from(schema.posts)
    .where(and(eq(type, 'blog'), sql`exists (select 1 from unnest(${tags}) as t(label) where lower(t.label) = lower(${tag}))`))
    .orderBy(desc(date), desc(id));
  return rows.map(rowToBlogPost).map(({ content, ...meta }) => meta);
}

export async function getTagIndex() {
  const posts = await getDb().select({ tags: schema.posts.tags }).from(schema.posts).where(eq(schema.posts.type, 'blog'));
  const map = new Map<string, { label: string; count: number }>();
  for (const post of posts) {
    const seen = new Set<string>();
    for (const tag of post.tags) {
      const key = tag.toLowerCase();
      if (seen.has(key)) continue;
      seen.add(key);
      const entry = map.get(key) ?? { label: tag, count: 0 };
      entry.count++;
      map.set(key, entry);
    }
  }
  const tags = Array.from(map.values())
    .map(({ label, count }) => ({ label, count, permalink: `/blog/tags/${encodeURIComponent(label)}/` }))
    .sort((a, b) => b.count - a.count);
  return { tags, totalPosts: posts.length };
}

export async function getPaginatedPosts(page: number): Promise<{ posts: BlogPostMeta[]; totalPages: number; currentPage: number }> {
  const start = (page - 1) * POSTS_PER_PAGE;
  const [rows, [total]] = await Promise.all([
    blogRows().limit(POSTS_PER_PAGE).offset(start),
    getDb().select({ value: count() }).from(schema.posts).where(eq(schema.posts.type, 'blog')),
  ]);
  return { posts: rows.map(rowToBlogPost).map(({ content, ...meta }) => meta),
    totalPages: Math.ceil(total.value / POSTS_PER_PAGE), currentPage: page };
}

// ───────────────────────── Essay (Insight) ─────────────────────────

// Replace only the original placeholder artwork. Custom covers always win.
const editorialCovers = new Set([
  '2026-06-04-want-to-do-well',
  '2026-06-05-recording-less-lonely',
  '2026-06-06-commute-thoughts',
  '2026-06-07-slow-growth',
  '2026-06-09-code-on-anxious-days',
]);

function essayCover({ slug, heroImage }: PostRow) {
  return editorialCovers.has(slug) && heroImage === `/Insight/${slug}/cover.svg`
    ? `/Insight/${slug}/editorial.webp`
    : heroImage || undefined;
}

function essayHref(slug: string) {
  return `/Insight/${slug.split('/').map(encodeURIComponent).join('/')}/`;
}

function rowToInsightMeta(row: PostRow): InsightPostMeta {
  const meta: InsightPostMeta = {
    slug: [row.slug],
    href: essayHref(row.slug),
    title: row.title,
    description: row.description || '천천히 곱씹어 볼 생각의 기록입니다.',
    tags: row.tags ?? [],
    readingTime: rt(row.content ?? ''),
  };
  if (row.date) meta.date = row.date;
  meta.heroImage = essayCover(row);
  return meta;
}

const ESSAYS_PER_PAGE = 6;

function essayOrder() {
  const { date, title, id } = schema.posts;
  return [sql`nullif(${date}, '') desc nulls last`, title, id] as const;
}

export async function getEssayLinks() {
  const { slug, title, type } = schema.posts;
  const rows = await getDb().select({ slug, title }).from(schema.posts)
    .where(eq(type, 'essay')).orderBy(...essayOrder());
  return rows.map(row => ({ ...row, href: essayHref(row.slug) }));
}

export async function getEssayPage(page: number) {
  // Only the first page includes the featured essay, ahead of the six regular cards.
  const start = (page - 1) * ESSAYS_PER_PAGE;
  const where = eq(schema.posts.type, 'essay');
  const [rows, [total]] = await Promise.all([
    getDb().select().from(schema.posts).where(where)
      .orderBy(...essayOrder())
      .offset(page === 1 ? 0 : start + 1).limit(page === 1 ? ESSAYS_PER_PAGE + 1 : ESSAYS_PER_PAGE),
    getDb().select({ value: count() }).from(schema.posts).where(where),
  ]);
  const items = rows.map(rowToInsightMeta);
  return {
    featuredPost: page === 1 ? items.shift() : undefined,
    posts: items,
    start,
    totalPages: Math.ceil(Math.max(total.value - 1, 0) / ESSAYS_PER_PAGE),
  };
}

export const getInsightPage = cache(async (key: string): Promise<DocPage | undefined> => {
  const rows = await getDb()
    .select()
    .from(schema.posts)
    .where(and(eq(schema.posts.type, 'essay'), eq(schema.posts.slug, key)))
    .limit(1);
  const row = rows[0];
  if (!row) return undefined;
  // A few early essays used a leading Markdown image as their cover.
  const content = row.content ?? '';
  const coverLine = `![cover](${row.heroImage})`;
  const hasLeadCover = row.heroImage && content.trimStart().split(/\r?\n/, 1)[0] === coverLine;
  const page: DocPage = {
    slug: [row.slug],
    title: row.title,
    content: hasLeadCover ? content.trimStart().slice(coverLine.length) : content,
    updatedAt: row.updatedAt.toISOString(),
    authors: row.authors,
    description: row.description || undefined,
    tags: row.tags ?? [],
    heroImage: essayCover(row),
  };
  if (row.date) page.date = row.date;
  return page;
});
