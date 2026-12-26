import 'server-only';
import { cache } from 'react';
import { and, asc, eq, isNotNull } from 'drizzle-orm';
import { getDb, schema } from '@/db';
import type { SeriesRow } from '@/db/schema';

export type SeriesPost = { slug: string; title: string; description: string | null; date: string | null; order: number | null };
export type BlogSeries = SeriesRow & { posts: SeriesPost[] };

export const getSeriesCatalog = cache(async (): Promise<BlogSeries[]> => {
  const [collections, posts] = await Promise.all([
    getDb().select().from(schema.series).orderBy(asc(schema.series.title)),
    getDb().select({ slug: schema.posts.slug, title: schema.posts.title, description: schema.posts.description,
      date: schema.posts.date, order: schema.posts.seriesOrder, seriesSlug: schema.posts.seriesSlug })
      .from(schema.posts).where(and(eq(schema.posts.type, 'blog'), isNotNull(schema.posts.seriesSlug)))
      .orderBy(asc(schema.posts.seriesOrder), asc(schema.posts.date), asc(schema.posts.slug)),
  ]);
  return collections.map(series => ({ ...series, posts: posts.filter(post => post.seriesSlug === series.slug) }));
});

export async function getPublicSeries() {
  return (await getSeriesCatalog()).filter(series => series.posts.length > 0);
}

export async function getSeriesBySlug(slug: string) {
  return (await getPublicSeries()).find(series => series.slug === slug);
}
