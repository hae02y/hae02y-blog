import { getAllBooks } from '@/lib/books';
import BooksView from '@/components/insight/BooksView';
import EssayTabs from '@/components/insight/EssayTabs';
import { createPageMetadata } from '@/lib/seo';
import SiteFooter from '@/components/SiteFooter';
import type { Metadata } from 'next';
import '@/components/insight/shelf.css';

export const metadata: Metadata = createPageMetadata({
  title: '서재',
  socialTitle: '서재 | Hae02y Devlog',
  description: '읽은 책과 그때의 생각을 모아 둔 기록.',
  path: '/Insight/books/',
});

// Reads from the database at request time.
export const dynamic = 'force-dynamic';

export default async function BooksPage() {
  const books = await getAllBooks();

  return (
    <div className="essay-paper shelf">
      <main className="essay-edition">
        <EssayTabs active="books" />

        <BooksView books={books} />

        <div className="mt-12 text-center">
          <a href="/Insight/books/admin" className="shelf-admin">
            ✎ 기록 추가 · 관리
          </a>
        </div>
      </main>
      <SiteFooter />
    </div>
  );
}
