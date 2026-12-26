import type { Metadata } from 'next';
import BlogSearch from '@/components/blog/BlogSearch';
import ListHeader from '@/components/blog/ListHeader';
import SiteFooter from '@/components/SiteFooter';

export const metadata: Metadata = {
  title: 'TECH 검색',
  description: 'Hae02y Devlog의 기술 글을 제목, 태그, 본문으로 검색합니다.',
  alternates: { canonical: '/search/' },
  robots: { index: false, follow: true },
};

export const dynamic = 'force-dynamic';

export default function SearchPage({ searchParams }: { searchParams: { q?: string | string[] } }) {
  const { q } = searchParams;
  const query = (Array.isArray(q) ? q[0] : q)?.trim() ?? '';

  return (
    <div className="mx-auto mt-6 px-4 md:mt-10">
      <main className="mx-auto w-full max-w-[700px] px-4">
        <ListHeader
          eyebrow="Tech Search"
          title="SEARCH."
          links={[{ href: '/blog/', label: 'TECH' }]}
        />

        <section className="mt-6">
          <BlogSearch query={query} />
        </section>
      </main>
      <SiteFooter />
    </div>
  );
}
