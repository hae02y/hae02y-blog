import { BookOpen } from 'lucide-react';
import Link from 'next/link';
import './essay.css';

export default function EssayTabs({ active }: { active: 'essay' | 'books' }) {
  const books = active === 'books';
  return (
    <header className="essay-mast">
      <h1>{books ? 'Books' : 'Essays'}<span>.</span></h1>
      <p>{books ? '읽은 책과 그때의 생각을 모아 둔 기록.' : '생각과 책, 여행을 오래 기억하기 위한 기록.'}</p>
      <nav aria-label="에세이와 서재">
        <Link href="/Insight/" aria-current={books ? undefined : 'page'}>에세이</Link>
        <Link href="/Insight/books/" aria-current={books ? 'page' : undefined}>
          <BookOpen size={16} aria-hidden />서재
        </Link>
      </nav>
    </header>
  );
}
