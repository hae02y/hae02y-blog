import type { Metadata } from 'next';
import BlogSearch from '@/components/blog/BlogSearch';
import ListHeader from '@/components/blog/ListHeader';
import SiteFooter from '@/components/SiteFooter';

export const metadata: Metadata = {
  title: '통합 검색',
  description: 'Hae02y Devlog의 기술 글, 에세이, 책을 제목, 태그, 저자, 본문으로 검색합니다.',
  alternates: { canonical: '/search/' },
  robots: { index: false, follow: true },
};

export const dynamic = 'force-dynamic';

export default function SearchPage({ searchParams }: { searchParams: { q?: string | string[]; type?: string } }) {
  const { q } = searchParams;
  const query = (Array.isArray(q) ? q[0] : q)?.trim().slice(0, 120) ?? '';

  return (
    <div className="mx-auto mt-6 px-4 md:mt-10">
      <main className="mx-auto w-full max-w-[700px] px-4">
        <ListHeader
          eyebrow="Site Search"
          title="SEARCH."
          links={[{ href: '/blog/', label: 'TECH' }, { href: '/Insight/', label: '에세이' }, { href: '/Insight/books/', label: '책' }]}
        />

        <section className="mt-6">
          <BlogSearch query={query} filter={searchParams.type} />
        </section>
      </main>
      <SiteFooter />
    </div>
  );
}
