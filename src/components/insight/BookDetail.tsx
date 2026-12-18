import Link from 'next/link';
import { siteConfig } from '@/config/site';
import type { BookDetail as BookDetailType } from '@/lib/books';
import { MarkdownRenderer } from '@/lib/markdown-renderer';
import SiteFooter from '@/components/SiteFooter';

interface BookDetailProps {
  book: BookDetailType;
}

function ProfileLine() {
  return (
    <>
      <span className="h-8 w-8 shrink-0 overflow-hidden rounded-full border border-black/10 dark:border-white/15">
        <img src={siteConfig.profile.image} alt="" className="h-full w-full object-cover" />
      </span>
      <Link href="/Insight/books/" className="text-sm font-semibold text-black dark:text-white">
        hae02y
      </Link>
      <span className="text-sm text-black/40 dark:text-white/40">· 서재</span>
    </>
  );
}

function formatDate(date?: string): string | undefined {
  if (!date) return undefined;
  return date.replaceAll('-', '.');
}

export default function BookDetail({ book }: BookDetailProps) {
  const rounded = book.rating ? Math.round(book.rating) : 0;

  return (
    <div className="relative mx-auto min-h-screen px-4 pt-7 md:pt-14">
      <main className="mx-auto w-full max-w-[935px]">
        <header className="-mx-4 overflow-hidden border-y border-black/10 bg-white dark:border-white/15 dark:bg-white/[0.02] md:mx-0 md:grid md:grid-cols-[minmax(0,1fr)_minmax(0,400px)] md:rounded-lg md:border">
          <div className="flex items-center gap-3 border-b border-black/10 px-4 py-3 dark:border-white/15 md:hidden">
            <ProfileLine />
          </div>
          <div className="relative aspect-[4/5] bg-black/[0.04] dark:bg-white/[0.04] md:aspect-auto md:min-h-[520px]">
            {book.cover ? (
              <img src={book.cover} alt={`${book.title} 표지`} className="absolute inset-0 h-full w-full object-contain md:p-8" />
            ) : (
              <div className="absolute inset-0 flex items-center justify-center p-6 text-center text-lg font-medium text-black/45 break-keep dark:text-white/45">
                {book.title}
              </div>
            )}
          </div>

          <div className="flex flex-col md:border-l md:border-black/10 md:dark:border-white/15">
            <div className="hidden items-center gap-3 border-b border-black/10 px-4 py-3 dark:border-white/15 md:flex">
              <ProfileLine />
            </div>

            <div className="flex flex-1 flex-col px-4 py-4">
              <div className="flex items-center gap-2">
                {book.status === 'reading' ? (
                  <span className="rounded-full bg-emerald-600/90 px-2 py-0.5 text-[10px] font-medium text-white">읽는 중</span>
                ) : book.date ? (
                  <span className="font-mono text-xs text-black/45 dark:text-white/45">{formatDate(book.date)}</span>
                ) : null}
              </div>
              <h1 className="mt-2 text-2xl font-semibold leading-tight tracking-[-0.04em] text-black break-keep dark:text-white">
                {book.title}
              </h1>
              {book.author && <p className="mt-1.5 text-sm text-black/55 dark:text-white/55">{book.author}</p>}
              {rounded > 0 && (
                <p className="mt-3 font-mono text-lg tracking-[0.1em] text-amber-500 dark:text-amber-300" aria-label={`별점 ${rounded}점`}>
                  {'★'.repeat(rounded)}
                  <span className="opacity-25">{'★'.repeat(Math.max(0, 5 - rounded))}</span>
                </p>
              )}
              {book.description && (
                <p className="mt-4 text-sm leading-6 text-black/80 break-keep dark:text-white/80">
                  <span className="mr-1.5 font-semibold text-black dark:text-white">hae02y</span>
                  {book.description}
                </p>
              )}

              <div className="mt-auto flex items-center gap-3 pt-6">
                {book.link && (
                  <a
                    href={book.link}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center rounded-lg bg-black px-4 py-2 text-sm font-semibold text-white transition hover:opacity-85 dark:bg-white dark:text-black"
                  >
                    원문 보기 ↗
                  </a>
                )}
                <Link
                  href="/Insight/books/"
                  className="inline-flex items-center rounded-lg bg-black/[0.06] px-4 py-2 text-sm font-semibold text-black transition hover:bg-black/10 dark:bg-white/10 dark:text-white dark:hover:bg-white/15"
                >
                  서재로
                </Link>
              </div>
            </div>
          </div>
        </header>

        {book.content.trim() && (
          <article className="brunch-article mx-auto mt-10 max-w-[760px]">
            <div className="brunch-content">
              <MarkdownRenderer content={book.content} assetBasePath={book.assetBasePath} />
            </div>
          </article>
        )}

        <footer className="mx-auto mt-10 max-w-[760px]">
          <Link
            href="/Insight/books/"
            className="font-mono text-xs uppercase tracking-[0.2em] text-black/45 transition hover:text-black dark:text-white/45 dark:hover:text-white"
          >
            ← 서재로 돌아가기
          </Link>
        </footer>
      </main>
      <SiteFooter />
    </div>
  );
}
