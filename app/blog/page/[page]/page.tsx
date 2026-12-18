import { notFound } from 'next/navigation';
import type { Metadata } from 'next';
import ListHeader from '@/components/blog/ListHeader';
import PostListItem from '@/components/blog/PostListItem';
import { getPaginatedPosts } from '@/lib/posts';
import BlogPaginator from '@/components/blog/BlogPaginator';
import { createPageMetadata } from '@/lib/seo';
import SiteFooter from '@/components/SiteFooter';
export const dynamic = 'force-dynamic';

export function generateMetadata({ params }: { params: { page: string } }): Metadata {
  const pageNum = Number(params.page);
  const path = pageNum === 1 ? '/blog/' : `/blog/page/${params.page}/`;

  return {
    ...createPageMetadata({
      title: `TECH - 페이지 ${params.page}`,
      description: `정해영(hae02y)의 기술 글 아카이브 ${params.page}페이지.`,
      path,
    }),
    robots: {
      index: false,
      follow: true,
    },
  };
}

export default async function BlogPageN({ params }: { params: { page: string } }) {
  const pageNum = Number(params.page);
  if (!Number.isSafeInteger(pageNum) || pageNum < 1) notFound();

  const { posts, totalPages, currentPage } = await getPaginatedPosts(pageNum);
  if (posts.length === 0) notFound();

  return (
    <div className="mx-auto px-4 mt-6 md:mt-10">
      <main className="mx-auto max-w-[700px] px-4 w-full">
        <div className="not-prose">
          <ListHeader
            eyebrow="Hae02y Tech Index"
            title="TECH."
            meta={`${currentPage} / ${totalPages} 페이지`}
            links={[
              { href: '/blog/series/', label: '시리즈' },
              { href: '/blog/tags/', label: '태그' },
            ]}
          />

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
