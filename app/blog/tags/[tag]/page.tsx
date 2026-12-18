import { notFound } from 'next/navigation';
import type { Metadata } from 'next';
import ListHeader from '@/components/blog/ListHeader';
import PostListItem from '@/components/blog/PostListItem';
import { getPostsByTag } from '@/lib/posts';
import { createPageMetadata } from '@/lib/seo';
import SiteFooter from '@/components/SiteFooter';
export const dynamic = 'force-dynamic';

export function generateMetadata({ params }: { params: { tag: string } }): Metadata {
  const tag = decodeURIComponent(params.tag);
  return {
    ...createPageMetadata({
      title: `${tag} TECH 포스트`,
      description: `${tag} 주제를 다룬 정해영(hae02y)의 기술 글 모음.`,
      path: `/blog/tags/${encodeURIComponent(tag)}/`,
    }),
    robots: {
      index: false,
      follow: true,
    },
  };
}

export default async function BlogTagPostsPage({ params }: { params: { tag: string } }) {
  const tagLabel = decodeURIComponent(params.tag);
  const posts = await getPostsByTag(tagLabel);
  if (posts.length === 0) notFound();

  return (
    <div className="mx-auto px-4 mt-6 md:mt-10">
      <main className="mx-auto max-w-[700px] px-4 w-full">
        <div className="not-prose">
          <ListHeader
            eyebrow="Tag Archive"
            title={`#${tagLabel}`}
            meta={`${posts.length}편`}
            links={[
              { href: '/blog/', label: 'TECH' },
              { href: '/blog/series/', label: '시리즈' },
              { href: '/blog/tags/', label: '태그' },
            ]}
          />

          <div className="mt-2">
            {posts.map(post => (
              <PostListItem key={post.slug} post={post} />
            ))}
          </div>
        </div>
      </main>
      <SiteFooter />
    </div>
  );
}
