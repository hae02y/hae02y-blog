import { inArray } from 'drizzle-orm';
import type { MetadataRoute } from 'next';
import { getPublicSeries } from '@/lib/series';
import { siteConfig } from '@/config/site';
import { getDb, schema } from '@/db';
import { getAllPortfolioProjects } from '@/lib/portfolio';
export const dynamic = 'force-dynamic';

export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  const [posts, books, series] = await Promise.all([
    getDb().select({ type: schema.posts.type, slug: schema.posts.slug, updatedAt: schema.posts.updatedAt })
      .from(schema.posts).where(inArray(schema.posts.type, ['blog', 'essay'])),
    getDb().select({ slug: schema.books.slug, updatedAt: schema.books.updatedAt }).from(schema.books),
    getPublicSeries(),
  ]);
  const portfolios = (['ko', 'en'] as const).flatMap(locale =>
    getAllPortfolioProjects(locale).map(({ slug }) => ({
      url: `${siteConfig.url}${locale === 'en' ? '/en' : ''}/about/${encodeURIComponent(slug)}/`,
    })),
  );

  return [
    { url: `${siteConfig.url}/` },
    { url: `${siteConfig.url}/blog/` },
    { url: `${siteConfig.url}/apps/` },
    { url: `${siteConfig.url}/about/` },
    { url: `${siteConfig.url}/en/about/` },
    { url: `${siteConfig.url}/Insight/` },
    { url: `${siteConfig.url}/Insight/books/` },
    { url: `${siteConfig.url}/blog/series/` },
    ...series.map(item => ({ url: `${siteConfig.url}/blog/series/${item.slug}/` })),
    ...portfolios,
    ...books.map(book => ({
      url: `${siteConfig.url}/Insight/books/${encodeURIComponent(book.slug)}/`,
      lastModified: book.updatedAt,
    })),
    ...posts.map(post => ({
      url: post.type === 'blog'
        ? `${siteConfig.url}/blog/${encodeURIComponent(post.slug)}/`
        : `${siteConfig.url}/Insight/${post.slug.split('/').map(encodeURIComponent).join('/')}/`,
      lastModified: post.updatedAt,
    })),
  ];
}
