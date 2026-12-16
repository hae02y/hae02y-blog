import 'server-only';
import { cache } from 'react';
import { and, count, eq, desc, inArray } from 'drizzle-orm';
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
export type BlogSearchDocument = Pick<BlogPost, 'slug' | 'title' | 'date' | 'description' | 'tags'> & {
  searchText: string;
};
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
  return (await getAllPostsMeta()).filter(p => p.tags.some(t => t.toLowerCase() === tag.toLowerCase()));
}

export async function getAllTags(): Promise<{ label: string; count: number; permalink: string }[]> {
  const posts = await getDb().select({ tags: schema.posts.tags }).from(schema.posts).where(eq(schema.posts.type, 'blog'));
  const map = new Map<string, number>();
  for (const post of posts) for (const tag of post.tags) map.set(tag, (map.get(tag) || 0) + 1);
  return Array.from(map.entries())
    .map(([label, count]) => ({ label, count, permalink: `/blog/tags/${encodeURIComponent(label)}` }))
    .sort((a, b) => b.count - a.count);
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

export async function getBlogSearchDocuments(): Promise<BlogSearchDocument[]> {
  return (await getAllPosts()).map(post => ({
    slug: post.slug,
    title: post.title,
    date: post.date,
    description: post.description,
    tags: post.tags,
    searchText: markdownToSearchText(post.content),
  }));
}

// ───────────────────────── Essay (Insight) ─────────────────────────

function rowToInsightMeta(row: PostRow): InsightPostMeta {
  const meta: InsightPostMeta = {
    slug: [row.slug],
    href: `/Insight/${row.slug.split('/').map(encodeURIComponent).join('/')}/`,
    title: row.title,
    description: row.description || '천천히 곱씹어 볼 생각의 기록입니다.',
    tags: row.tags ?? [],
    readingTime: rt(row.content ?? ''),
  };
  if (row.date) meta.date = row.date;
  if (row.heroImage) meta.heroImage = row.heroImage;
  return meta;
}

export async function getAllInsightPosts(): Promise<InsightPostMeta[]> {
  const rows = await getDb().select().from(schema.posts).where(eq(schema.posts.type, 'essay'));
  return rows.map(rowToInsightMeta).sort((a, b) => {
    if (a.date && b.date) return new Date(b.date).getTime() - new Date(a.date).getTime();
    if (a.date) return -1;
    if (b.date) return 1;
    return a.title.localeCompare(b.title, 'ko');
  });
}

export const getInsightPage = cache(async (key: string): Promise<DocPage | undefined> => {
  const rows = await getDb()
    .select()
    .from(schema.posts)
    .where(and(eq(schema.posts.type, 'essay'), eq(schema.posts.slug, key)))
    .limit(1);
  const row = rows[0];
  if (!row) return undefined;
  const page: DocPage = {
    slug: [row.slug],
    title: row.title,
    content: row.content ?? '',
    updatedAt: row.updatedAt.toISOString(),
    authors: row.authors,
    description: row.description || undefined,
    tags: row.tags ?? [],
    heroImage: row.heroImage || undefined,
  };
  if (row.date) page.date = row.date;
  return page;
});
