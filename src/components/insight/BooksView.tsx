'use client';

import { useState } from 'react';
import { BookOpen, Star } from 'lucide-react';
import Link from 'next/link';
import { cn } from '@/lib/utils';
import type { BookMeta } from '@/lib/books';

interface BooksViewProps {
  books: BookMeta[];
  booksByYear: { year: string; books: BookMeta[] }[];
}


function Cover({ book }: { book: BookMeta }) {
  return book.cover ? (
    <img src={book.cover} alt={`${book.title} 표지`} loading="lazy" className="h-full w-full object-cover" />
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

type Tab = 'all' | 'reading' | 'year';

export default function BooksView({ books, booksByYear }: BooksViewProps) {
  const [tab, setTab] = useState<Tab>('all');

  const reading = books.filter(book => book.status === 'reading');
  // Year view lists finished books only; the reading group has its own tab.
  const years = booksByYear.filter(group => group.books.some(book => book.status === 'finished'));

  const tabs: { key: Tab; label: string; count: number }[] = [
    { key: 'all', label: '전체', count: books.length },
    { key: 'reading', label: '읽는 중', count: reading.length },
    { key: 'year', label: '연도별', count: years.length },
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
            className="flex justify-center gap-10 border-t border-black/10 dark:border-white/15 md:gap-16"
          >
            {tabs.map(item => {
              const active = item.key === tab;
              return (
                <button
                  key={item.key}
                  type="button"
                  role="tab"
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
                  {item.key !== 'year' && <span className="ml-1.5 font-normal opacity-60">{item.count}</span>}
                </button>
              );
            })}
          </div>

          <div role="tabpanel" aria-label={tabs.find(item => item.key === tab)?.label}>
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
                  const finished = group.books.filter(book => book.status === 'finished');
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
