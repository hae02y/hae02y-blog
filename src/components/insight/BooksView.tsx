'use client';

import { useState } from 'react';
import { Star } from 'lucide-react';
import Link from 'next/link';
import BookCover from './BookCover';
import type { BookMeta } from '@/lib/books';

interface BooksViewProps {
  books: BookMeta[];
}

function GridTile({ book }: { book: BookMeta }) {
  return (
    <Link href={book.href} className="shelf-tile">
      <div className="shelf-mat">
        <BookCover cover={book.cover} title={book.title} />
      </div>
      <span className="shelf-title">{book.title}</span>
      <div className="shelf-caption">
        {book.status === 'reading' ? (
          <span className="shelf-reading">읽는 중</span>
        ) : book.date ? (
          <time dateTime={book.date}>{book.date.replaceAll('-', '. ')}</time>
        ) : <span>완독</span>}
        {book.rating ? (
          <span className="shelf-score">
            <Star size={13} fill="currentColor" aria-hidden />
            <span className="sr-only">별점 </span>{Math.round(book.rating)}
          </span>
        ) : null}
      </div>
    </Link>
  );
}

function Grid({ books }: { books: BookMeta[] }) {
  return (
    <div className="shelf-grid">
      {books.map(book => (
        <GridTile key={book.slug} book={book} />
      ))}
    </div>
  );
}

function average(books: BookMeta[]) {
  const rated = books.flatMap(book => book.rating ? [book.rating] : []);
  return rated.length ? (rated.reduce((sum, rating) => sum + rating, 0) / rated.length).toFixed(1) : '—';
}

type Tab = 'all' | 'reading' | 'year' | 'stats';

export default function BooksView({ books }: BooksViewProps) {
  const [tab, setTab] = useState<Tab>('all');

  const reading = books.filter(book => book.status === 'reading');
  // The server orders finished books by read date, with undated titles last.
  const finished = books.filter(book => book.status === 'finished');
  const groups = new Map<string, BookMeta[]>();
  for (const book of finished) {
    const group = groups.get(book.year) ?? [];
    group.push(book);
    groups.set(book.year, group);
  }
  const years = Array.from(groups, ([year, books]) => ({ year, books }));
  const maximum = Math.max(1, ...years.map(group => group.books.length));

  const tabs: { key: Tab; label: string; count?: number }[] = [
    { key: 'all', label: '전체', count: books.length },
    { key: 'reading', label: '읽는 중', count: reading.length },
    { key: 'year', label: '연도별' },
    { key: 'stats', label: '통계' },
  ];

  return (
    <div>
      {books.length === 0 ? (
        <p className="py-20 text-center text-sm text-[var(--sub)]">아직 기록한 책이 없습니다.</p>
      ) : (
        <>
          <div
            role="tablist"
            aria-label="서재 보기"
            className="shelf-tabs"
          >
            {tabs.map((item, index) => {
              const active = item.key === tab;
              return (
                <button
                  key={item.key}
                  type="button"
                  role="tab"
                  id={`shelf-${item.key}`}
                  aria-controls="shelf-panel"
                  tabIndex={active ? 0 : -1}
                  onKeyDown={event => {
                    const move = { ArrowRight: index + 1, ArrowLeft: index - 1, Home: 0, End: tabs.length - 1 };
                    if (!Object.hasOwn(move, event.key)) return;
                    event.preventDefault();
                    const next = tabs[(move[event.key as keyof typeof move] + tabs.length) % tabs.length];
                    setTab(next.key);
                    document.getElementById(`shelf-${next.key}`)?.focus();
                  }}
                  aria-selected={active}
                  onClick={() => setTab(item.key)}
                >
                  {item.label}
                  {item.count != null && <span className="ml-1 font-normal">{item.count}</span>}
                </button>
              );
            })}
          </div>

          <div id="shelf-panel" role="tabpanel" aria-labelledby={`shelf-${tab}`} tabIndex={0}>
            {tab === 'stats' && (
              <section className="shelf-stats mx-auto max-w-xl py-8" aria-label="독서 통계">
                <dl className="grid grid-cols-3 divide-x divide-current/20 text-center">
                  {[['완독', finished.length + '권'], ['읽는 중', reading.length + '권'], ['평균 별점', average(finished)]].map(([label, value]) => (
                    <div key={label}>
                      <dt className="text-xs opacity-70">{label}</dt>
                      <dd className="mt-2 text-2xl font-semibold tabular-nums">{value}</dd>
                    </div>
                  ))}
                </dl>
                <p className="mt-5 text-center text-xs opacity-70">평균은 별점을 남긴 완독 도서만 포함합니다.</p>
                <h2 className="mt-10 text-base font-semibold">연도별 완독</h2>
                {years.map(group => (
                  <div key={group.year} className="mt-5 grid grid-cols-[4rem_1fr_3rem_3rem] items-center gap-2 text-sm tabular-nums">
                    <span>{group.year === '미분류' ? '날짜 없음' : group.year}</span>
                    <div aria-hidden className="h-2 bg-[var(--rule)]">
                      <div className="h-full bg-[var(--mark)]" style={{ width: `${100 * group.books.length / maximum}%` }} />
                    </div>
                    <span className="text-right">{group.books.length}권</span>
                    <span className="text-right"><span className="sr-only">평균 별점 </span>★ {average(group.books)}</span>
                  </div>
                ))}
              </section>
            )}
            {(tab === 'year' || tab === 'stats') && !finished.length && (
              <p className="py-12 text-center text-sm opacity-70">아직 완독한 책이 없습니다.</p>
            )}
            {tab === 'all' && <Grid books={books} />}

            {tab === 'reading' &&
              (reading.length > 0 ? (
                <Grid books={reading} />
              ) : (
                <p className="py-16 text-center text-sm text-[var(--sub)]">지금 읽는 책이 없습니다.</p>
              ))}

            {tab === 'year' && (
              <div className="space-y-10 md:space-y-14">
                {years.map(group => {
                  const finished = group.books;
                  return (
                    <section key={group.year} aria-labelledby={`books-${group.year}`}>
                      <div className="mb-3 flex items-baseline gap-3 md:mb-4">
                        <h2
                          id={`books-${group.year}`}
                          className="shelf-year"
                        >
                          {group.year}
                        </h2>
                        <span className="text-sm text-[var(--sub)]">{finished.length}권</span>
                        <span className="h-px flex-1 bg-[var(--rule)]" />
                      </div>
                      <Grid books={finished} />
                    </section>
                  );
                })}
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}
