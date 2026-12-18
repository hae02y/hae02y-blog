import { Suspense } from 'react';
import type { Metadata } from 'next';
import BlogSearch from '@/components/blog/BlogSearch';
import { getBlogSearchDocuments } from '@/lib/posts';
import ListHeader from '@/components/blog/ListHeader';
import SiteFooter from '@/components/SiteFooter';

export const metadata: Metadata = {
  title: 'TECH 검색',
  description: 'Hae02y Devlog의 기술 글을 제목, 태그, 본문으로 검색합니다.',
  alternates: { canonical: '/search/' },
  robots: { index: false, follow: true },
};

export const dynamic = 'force-dynamic';

export default async function SearchPage() {
  const documents = await getBlogSearchDocuments();

  return (
    <div className="mx-auto mt-6 px-4 md:mt-10">
      <main className="mx-auto w-full max-w-[700px] px-4">
        <ListHeader
          eyebrow="Tech Search"
          title="SEARCH."
          links={[{ href: '/blog/', label: 'TECH' }]}
        />

        <section className="mt-6">
          <Suspense fallback={<p className="font-mono text-sm">검색을 준비하고 있습니다…</p>}>
            <BlogSearch documents={documents} />
          </Suspense>
        </section>
      </main>
      <SiteFooter />
    </div>
  );
}
