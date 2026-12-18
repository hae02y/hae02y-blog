import Link from 'next/link';
import { getAllTags } from '@/lib/posts';
import { createPageMetadata } from '@/lib/seo';
import ListHeader from '@/components/blog/ListHeader';
import SiteFooter from '@/components/SiteFooter';
import type { Metadata } from 'next';

export const metadata: Metadata = {
  ...createPageMetadata({
    title: 'TECH Tags',
    description: '정해영(hae02y)의 기술 글을 주제별로 탐색하는 태그 목록.',
    path: '/blog/tags/',
  }),
  robots: {
    index: false,
    follow: true,
  },
};

export const dynamic = 'force-dynamic';

export default async function BlogTagsListPage() {
  const tags = await getAllTags();
  const totalPosts = tags.reduce((sum, tag) => sum + tag.count, 0);
  const topTags = [...tags].sort((a, b) => b.count - a.count).slice(0, 3);

  return (
    <div className="mx-auto px-4 mt-6 md:mt-10">
      <main className="mx-auto max-w-[700px] px-4 w-full">
        <div className="not-prose">
          <ListHeader
            eyebrow="Tags Index"
            title="TAGS."
            meta={`태그 ${tags.length}개 · 글 ${totalPosts}편`}
            links={[
              { href: '/blog/', label: 'TECH' },
              { href: '/blog/series/', label: '시리즈' },
            ]}
          >
            {topTags.length > 0 && (
              <div className="mt-4 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
                <span className="font-mono text-[11px] uppercase tracking-[0.25em] text-black/50 dark:text-white/50">
                  많이 쓴 태그
                </span>
                {topTags.map(tag => (
                  <Link
                    key={tag.label}
                    href={tag.permalink}
                    className="font-semibold text-black underline-offset-4 hover:underline dark:text-white"
                  >
                    #{tag.label}
                  </Link>
                ))}
              </div>
            )}
          </ListHeader>

          <div className="mt-6 grid grid-cols-2 gap-2 sm:grid-cols-3">
            {tags.map(tag => (
              <Link
                key={tag.permalink}
                href={tag.permalink}
                className="flex items-baseline justify-between gap-2 border border-solid border-black/15 px-3 py-2.5 text-black transition-colors hover:border-black dark:border-white/20 dark:text-white dark:hover:border-white"
              >
                <span className="min-w-0 break-words text-sm font-semibold">{tag.label}</span>
                <span className="shrink-0 font-mono text-[11px] text-black/50 dark:text-white/50">{tag.count}</span>
              </Link>
            ))}
          </div>
        </div>
      </main>
      <SiteFooter />
    </div>
  );
}
