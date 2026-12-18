import { getAllBooks, getBooksByYear } from '@/lib/books';
import BooksView from '@/components/insight/BooksView';
import EssayTabs from '@/components/insight/EssayTabs';
import { createPageMetadata } from '@/lib/seo';
import SiteFooter from '@/components/SiteFooter';
import type { Metadata } from 'next';

export const metadata: Metadata = createPageMetadata({
  title: '서재',
  socialTitle: '서재 | Hae02y Devlog',
  description: '읽은 책과 그때의 생각을 모아 둔 기록.',
  path: '/Insight/books/',
});

// Reads from the database at request time.
export const dynamic = 'force-dynamic';

export default async function BooksPage() {
  const [books, booksByYear] = await Promise.all([getAllBooks(), getBooksByYear()]);

  return (
    <div className="relative mx-auto min-h-screen px-4 pt-7 md:pt-14">
      <main className="mx-auto w-full max-w-[935px]">
        <EssayTabs active="books" />

        <BooksView
          books={books}
          booksByYear={booksByYear}
        />

        <div className="mt-12 text-center">
          <a href="/Insight/books/admin" className="font-mono text-[11px] uppercase tracking-[0.2em] text-black/30 transition hover:text-black/60 dark:text-white/30 dark:hover:text-white/60">
            ✎ 기록 추가 · 관리
          </a>
        </div>
      </main>
      <SiteFooter />
    </div>
  );
}
