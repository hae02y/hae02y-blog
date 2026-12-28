'use client';

import { useState } from 'react';
import { BookOpen, Star } from 'lucide-react';
import Link from 'next/link';
import { cn } from '@/lib/utils';
import type { BookMeta } from '@/lib/books';

interface BooksViewProps {
  books: BookMeta[];
}


function Cover({ book }: { book: BookMeta }) {
  const [failed, setFailed] = useState(false);
  return book.cover && !failed ? (
    <img onError={() => setFailed(true)} src={book.cover} alt={`${book.title} 표지`} loading="lazy" className="h-full w-full object-cover" />
  ) : (
    <div className="flex h-full w-full items-center justify-center bg-gradient-to-br from-[#efe4d6] to-[#d9c6b0] p-3 text-center text-xs font-medium leading-snug text-black/60 break-keep dark:from-white/10 dark:to-white/[0.04] dark:text-white/60 md:text-sm">
      {book.title}
    </div>
  );
}

function GridTile({ book }: { book: BookMeta }) {
  return (
    <Link href={book.href} className="group relative block aspect-[3/4] overflow-hidden bg-black/5 dark:bg-white/5">
      <Cover book={book} />
      {book.status === 'reading' && (
        <span className="absolute right-1.5 top-1.5 rounded-full bg-black/55 p-1 text-white backdrop-blur" title="읽는 중">
          <BookOpen className="h-3 w-3 md:h-3.5 md:w-3.5" aria-hidden />
          <span className="sr-only">읽는 중</span>
        </span>
      )}
      <span className="absolute inset-0 flex flex-col items-center justify-center gap-1.5 bg-black/55 p-3 text-center text-white opacity-0 transition duration-200 group-hover:opacity-100 group-focus-visible:opacity-100">
        <span className="line-clamp-2 text-xs font-semibold leading-snug break-keep md:text-sm">{book.title}</span>
        {book.rating ? (
          <span className="inline-flex items-center gap-1 text-xs font-semibold md:text-sm">
            <Star className="h-3.5 w-3.5 fill-current" aria-hidden />
            {Math.round(book.rating)}
          </span>
        ) : null}
      </span>
    </Link>
  );
}

function Grid({ books }: { books: BookMeta[] }) {
  return (
    <div className="-mx-4 grid grid-cols-3 gap-[2px] md:mx-0 md:gap-1">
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
      <h1 className="sr-only">서재</h1>

      {books.length === 0 ? (
        <p className="py-20 text-center text-sm text-black/45 dark:text-white/45">아직 기록한 책이 없습니다.</p>
      ) : (
        <>
          <div
            role="tablist"
            aria-label="서재 보기"
            className="flex justify-center gap-4 border-t border-black/10 dark:border-white/15 md:gap-16"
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
                  className={cn(
                    '-mt-px border-t py-3 text-xs font-semibold tracking-[0.12em] transition',
                    active
                      ? 'border-black text-black dark:border-white dark:text-white'
                      : 'border-transparent text-black/40 hover:text-black/70 dark:text-white/40 dark:hover:text-white/70',
                  )}
                >
                  {item.label}
                  {item.count != null && <span className="ml-1.5 font-normal opacity-60">{item.count}</span>}
                </button>
              );
            })}
          </div>

          <div id="shelf-panel" role="tabpanel" aria-labelledby={`shelf-${tab}`} tabIndex={0}>
            {tab === 'stats' && (
              <section className="mx-auto max-w-xl py-8" aria-label="독서 통계">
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
                    <div aria-hidden className="h-2 bg-black/10 dark:bg-white/10">
                      <div className="h-full bg-current" style={{ width: `${100 * group.books.length / maximum}%` }} />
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
                <p className="py-16 text-center text-sm text-black/45 dark:text-white/45">지금 읽는 책이 없습니다.</p>
              ))}

            {tab === 'year' && (
              <div className="space-y-10 pt-4 md:space-y-14 md:pt-6">
                {years.map(group => {
                  const finished = group.books;
                  return (
                    <section key={group.year} aria-labelledby={`books-${group.year}`}>
                      <div className="mb-3 flex items-baseline gap-3 md:mb-4">
                        <h2
                          id={`books-${group.year}`}
                          className="m-0 text-2xl font-semibold tracking-[-0.04em] text-black dark:text-white md:text-3xl"
                        >
                          {group.year}
                        </h2>
                        <span className="font-mono text-xs text-black/40 dark:text-white/40">{finished.length}권</span>
                        <span className="h-px flex-1 bg-black/10 dark:bg-white/15" />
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
