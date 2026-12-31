import Link from 'next/link';
import SiteFooter from '@/components/SiteFooter';
import { siteConfig } from '@/config/site';
import type { BookDetail as BookDetailType } from '@/lib/books';
import { MarkdownRenderer } from '@/lib/markdown-renderer';
import BookCover from './BookCover';
import ReadingNav from './ReadingNav';
import './essay.css';
import './shelf.css';

export default function BookDetail({ book }: { book: BookDetailType }) {
  const content = book.content.trim();
  const rounded = book.rating ? Math.round(book.rating) : 0;

  return (
    <div className="essay-paper shelf">
      <main className="essay-edition">
        <header className="shelf-heading">
          <Link className="essay-home" href="/Insight/books/" aria-label="서재 목록">Books<span>.</span></Link>
        </header>
        <article className="shelf-entry">
          <div className="shelf-mat">
            <BookCover cover={book.cover} title={book.title} detail />
          </div>
          <div className="shelf-note">
            <div className="shelf-byline">
              <Link href="/Insight/books/">
                <img src={siteConfig.profile.image} alt="" width={30} height={30} />
                hae02y
              </Link>
              {book.status === 'reading' ? (
                <span className="shelf-reading">읽는 중</span>
              ) : book.date ? (
                <time dateTime={book.date}>{book.date.replaceAll('-', '. ')}</time>
              ) : <span>완독</span>}
            </div>
            <h1>{book.title}</h1>
            {book.author && <p className="shelf-author">{book.author}</p>}
            {rounded > 0 && (
              <p className="shelf-stars" aria-label={`별점 ${rounded}점`}>
                {'★'.repeat(rounded)}
                <span className="opacity-25">{'★'.repeat(Math.max(0, 5 - rounded))}</span>
              </p>
            )}
            {book.description && book.description.trim() !== content && (
              <p className="shelf-intro">{book.description}</p>
            )}
            {content && (
              <div className="brunch-content">
                <MarkdownRenderer content={book.content} assetBasePath={book.assetBasePath} />
              </div>
            )}
            <footer>
              <Link href="/Insight/books/">서재로</Link>
              {book.link && <a href={book.link} target="_blank" rel="noopener noreferrer">원문 보기 ↗</a>}
            </footer>
          </div>
        </article>
        <ReadingNav kind="book" slug={book.slug} />
      </main>
      <SiteFooter />
    </div>
  );
}
