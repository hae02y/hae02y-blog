import type { Metadata } from 'next';
import ListHeader from '@/components/blog/ListHeader';
import PostListItem from '@/components/blog/PostListItem';
import SeriesStrip from '@/components/blog/SeriesStrip';
import { getPublicSeries } from '@/lib/series';
import { getPaginatedPosts } from '@/lib/posts';
import BlogPaginator from '@/components/blog/BlogPaginator';
import { createPageMetadata } from '@/lib/seo';
import SiteFooter from '@/components/SiteFooter';
export const metadata: Metadata = createPageMetadata({
  title: 'TECH',
  socialTitle: 'TECH | Hae02y Devlog',
  description: 'Java, Spring Boot, AWS, Kubernetes, DevOps, AI를 다루는 정해영(hae02y)의 기술 글 아카이브.',
  path: '/blog/',
});

export const dynamic = 'force-dynamic';

export default async function BlogListPage() {
  const [{ posts, totalPages, currentPage }, series] = await Promise.all([getPaginatedPosts(1), getPublicSeries()]);

  return (
    <div className="mx-auto px-4 mt-6 md:mt-10">
      <main className="mx-auto max-w-[700px] px-4 w-full">
        <div className="not-prose">
          <ListHeader
            eyebrow="Hae02y Tech Index"
            title="TECH."
            links={[
              { href: '/blog/series/', label: '시리즈' },
              { href: '/blog/tags/', label: '태그' },
            ]}
          />

          <SeriesStrip series={series} />

          <div className="mt-2">
            {posts.map(post => (
              <PostListItem key={post.slug} post={post} />
            ))}
          </div>

          <div className="mt-10">
            <BlogPaginator totalPages={totalPages} currentPage={currentPage} />
          </div>
        </div>
      </main>
      <SiteFooter />
    </div>
  );
}
