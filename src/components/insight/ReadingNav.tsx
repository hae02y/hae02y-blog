import { ArrowLeft, ArrowRight } from 'lucide-react';
import Link from 'next/link';
import { getAllBooks } from '@/lib/books';
import { getEssayLinks } from '@/lib/posts';

export default async function ReadingNav({ kind, slug }: { kind: 'book' | 'essay'; slug: string }) {
  const books = kind === 'book';
  const items = books ? await getAllBooks() : await getEssayLinks();
  const index = items.findIndex(item => item.slug === slug);
  if (index < 0 || items.length < 2) return null;

  // Follow the archive from top to bottom, including across essay pages.
  const previous = items[index - 1];
  const next = items[index + 1];
  const label = books ? '책' : '글';
  return (
    <nav className="reading-nav" aria-label={books ? '서재 이어 읽기' : '에세이 이어 읽기'}>
      {previous && (
        <Link href={previous.href} rel="prev">
          <span><ArrowLeft size={17} aria-hidden />이전 {label}</span>
          <strong>{previous.title}</strong>
        </Link>
      )}
      {next && (
        <Link href={next.href} rel="next">
          <span>다음 {label}<ArrowRight size={17} aria-hidden /></span>
          <strong>{next.title}</strong>
        </Link>
      )}
    </nav>
  );
}
