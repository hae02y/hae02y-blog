'use client';

import { useMemo, useState } from 'react';
import { BookOpen, Grid3x3, Rows3, Star } from 'lucide-react';
import Link from 'next/link';
import { cn } from '@/lib/utils';
import type { BookMeta } from '@/lib/books';

interface BooksViewProps {
  books: BookMeta[];
  booksByYear: { year: string; books: BookMeta[] }[];
  profile: {
    handle: string;
    image: string;
    bio: string;
  };
}

type ViewMode = 'grid' | 'feed';

const ALL = '전체';

function formatDate(date?: string): string | undefined {
  if (!date) return undefined;
  return date.replaceAll('-', '.');
}

function Stars({ rating, className }: { rating?: number; className?: string }) {
  if (!rating) return null;
  const rounded = Math.round(rating);
  return (
    <span className={cn('font-mono tracking-[0.08em]', className)} aria-label={`별점 ${rounded}점`}>
      {'★'.repeat(rounded)}
      <span className="opacity-25">{'★'.repeat(Math.max(0, 5 - rounded))}</span>
    </span>
  );
}

function Cover({ book, className }: { book: BookMeta; className?: string }) {
  return book.cover ? (
    <img src={book.cover} alt={`${book.title} 표지`} loading="lazy" className={cn('h-full w-full object-cover', className)} />
  ) : (
    <div className="flex h-full w-full items-center justify-center bg-gradient-to-br from-[#efe4d6] to-[#d9c6b0] p-3 text-center text-xs font-medium leading-snug text-black/60 break-keep dark:from-white/10 dark:to-white/[0.04] dark:text-white/60 md:text-sm">
      {book.title}
    </div>
  );
}

function Avatar({ src, ring, size }: { src: string; ring: boolean; size: 'sm' | 'lg' }) {
  return (
    <span
      className={cn(
        'inline-flex shrink-0 rounded-full',
        ring ? 'bg-gradient-to-tr from-amber-400 via-rose-500 to-fuchsia-600 p-[2px]' : 'bg-black/10 p-px dark:bg-white/15',
        size === 'lg' ? 'h-[84px] w-[84px] md:h-[150px] md:w-[150px] md:p-[3px]' : 'h-8 w-8',
      )}
    >
      <span className="block h-full w-full rounded-full bg-white p-[2px] dark:bg-black">
        <img src={src} alt="" className="h-full w-full rounded-full object-cover" />
      </span>
    </span>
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

function FeedPost({ book, profile }: { book: BookMeta; profile: BooksViewProps['profile'] }) {
  return (
    <article className="border-b border-black/10 pb-6 dark:border-white/10 md:rounded-lg md:border md:pb-0">
      <header className="flex items-center gap-3 px-1 py-3 md:px-4">
        <Avatar src={profile.image} ring={book.status === 'reading'} size="sm" />
        <div className="min-w-0 flex-1 text-sm leading-tight">
          <span className="font-semibold text-black dark:text-white">{profile.handle}</span>
          <span className="text-black/40 dark:text-white/40">
            {' · '}
            {book.status === 'reading' ? '읽는 중' : formatDate(book.date) ?? '미분류'}
          </span>
          {book.author && <p className="mt-0.5 truncate text-xs text-black/50 dark:text-white/50">{book.author}</p>}
        </div>
      </header>

      <Link href={book.href} className="block aspect-[4/5] overflow-hidden bg-black/5 dark:bg-white/5">
        <Cover book={book} />
      </Link>

      <div className="px-1 pt-3 md:px-4 md:pb-4">
        <div className="flex items-center justify-between gap-3">
          <Stars rating={book.rating} className="text-base text-amber-500 dark:text-amber-300" />
          {book.link && (
            <a
              href={book.link}
              target="_blank"
              rel="noopener noreferrer"
              className="text-xs font-medium text-black/50 transition hover:text-black dark:text-white/50 dark:hover:text-white"
            >
              원문 ↗
            </a>
          )}
        </div>
        <p className="mt-2 text-sm leading-6 text-black break-keep dark:text-white">
          <span className="mr-1.5 font-semibold">{profile.handle}</span>
          <span className="font-medium">{book.title}</span>
          {book.description && <span className="text-black/75 dark:text-white/75"> — {book.description}</span>}
        </p>
        <Link
          href={book.href}
          className="mt-1.5 inline-block text-sm text-black/45 transition hover:text-black dark:text-white/45 dark:hover:text-white"
        >
          기록 전체 보기
        </Link>
      </div>
    </article>
  );
}

export default function BooksView({ books, booksByYear, profile }: BooksViewProps) {
  const [view, setView] = useState<ViewMode>('grid');
  const [group, setGroup] = useState<string>(ALL);

  const highlights = useMemo(
    () => [{ year: ALL, books }, ...booksByYear].filter(item => item.books.length > 0),
    [books, booksByYear],
  );
  const visible = highlights.find(item => item.year === group)?.books ?? books;

  const readingCount = books.filter(book => book.status === 'reading').length;
  const thisYear = String(new Date().getFullYear());
  const thisYearCount = books.filter(book => book.status === 'finished' && book.year === thisYear).length;

  const stats = [
    { label: '기록', value: books.length },
    { label: '읽는 중', value: readingCount },
    { label: `${thisYear}년`, value: thisYearCount },
  ];

  return (
    <div>
      {/* Profile header */}
      <section className="flex items-center gap-6 px-1 md:gap-20 md:px-8">
        <Avatar src={profile.image} ring={readingCount > 0} size="lg" />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <h1 className="text-xl font-normal tracking-[-0.01em] text-black dark:text-white md:text-xl">{profile.handle}</h1>
            <span className="rounded-md bg-black/[0.06] px-2.5 py-1 text-xs font-semibold text-black/70 dark:bg-white/10 dark:text-white/70">
              서재
            </span>
          </div>
          <ul className="m-0 mt-3 flex list-none gap-6 p-0 text-sm text-black dark:text-white md:mt-5 md:gap-10 md:text-base">
            {stats.map(stat => (
              <li key={stat.label} className="m-0 flex p-0 before:hidden flex-col items-start md:flex-row md:gap-1.5">
                <span className="font-semibold">{stat.value}</span>
                <span className="text-black/60 dark:text-white/60">{stat.label}</span>
              </li>
            ))}
          </ul>
          <p className="mt-4 hidden text-sm leading-6 text-black/75 break-keep dark:text-white/75 md:block">{profile.bio}</p>
        </div>
      </section>
      <p className="mt-4 px-1 text-sm leading-6 text-black/75 break-keep dark:text-white/75 md:hidden">{profile.bio}</p>

      {books.length === 0 ? (
        <p className="py-20 text-center text-sm text-black/45 dark:text-white/45">아직 기록한 책이 없습니다.</p>
      ) : (
        <>
          {/* Story-style highlights: filter by year */}
          <nav aria-label="연도별 보기" className="-mx-4 mt-7 overflow-x-auto px-4 md:mx-0 md:mt-10 md:px-8">
            <ul className="m-0 flex list-none gap-4 p-0 md:gap-10">
              {highlights.map(item => {
                const active = item.year === group;
                const thumb = item.books.find(book => book.cover) ?? item.books[0];
                return (
                  <li key={item.year} className="m-0 shrink-0 p-0 before:hidden">
                    <button
                      type="button"
                      onClick={() => setGroup(item.year)}
                      aria-pressed={active}
                      className="flex w-[64px] flex-col items-center gap-1.5 md:w-[84px]"
                    >
                      <span
                        className={cn(
                          'block h-[64px] w-[64px] rounded-full p-[2px] transition md:h-[84px] md:w-[84px] md:p-[3px]',
                          active
                            ? 'bg-gradient-to-tr from-amber-400 via-rose-500 to-fuchsia-600'
                            : 'bg-black/10 dark:bg-white/15',
                        )}
                      >
                        <span className="block h-full w-full overflow-hidden rounded-full border-2 border-white bg-white dark:border-black dark:bg-black">
                          <Cover book={thumb} />
                        </span>
                      </span>
                      <span
                        className={cn(
                          'max-w-full truncate text-xs',
                          active ? 'font-semibold text-black dark:text-white' : 'text-black/65 dark:text-white/65',
                        )}
                      >
                        {item.year}
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          </nav>

          {/* Tab bar */}
          <div role="tablist" aria-label="보기 방식" className="mt-6 flex justify-center gap-14 border-t border-black/10 dark:border-white/15 md:mt-10">
            {(
              [
                { mode: 'grid', label: '그리드', Icon: Grid3x3 },
                { mode: 'feed', label: '피드', Icon: Rows3 },
              ] as const
            ).map(({ mode, label, Icon }) => {
              const active = view === mode;
              return (
                <button
                  key={mode}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  onClick={() => setView(mode)}
                  className={cn(
                    '-mt-px flex items-center gap-1.5 border-t py-3 text-xs font-semibold uppercase tracking-[0.12em] transition',
                    active
                      ? 'border-black text-black dark:border-white dark:text-white'
                      : 'border-transparent text-black/40 hover:text-black/70 dark:text-white/40 dark:hover:text-white/70',
                  )}
                >
                  <Icon className="h-4 w-4 md:h-3.5 md:w-3.5" aria-hidden />
                  <span className="hidden md:inline">{label}</span>
                  <span className="sr-only md:hidden">{label}</span>
                </button>
              );
            })}
          </div>

          {view === 'grid' ? (
            <div className="-mx-4 grid grid-cols-3 gap-[2px] md:mx-0 md:gap-1">
              {visible.map(book => (
                <GridTile key={book.slug} book={book} />
              ))}
            </div>
          ) : (
            <div className="mx-auto mt-2 flex max-w-[470px] flex-col gap-4 md:mt-4 md:gap-6">
              {visible.map(book => (
                <FeedPost key={book.slug} book={book} profile={profile} />
              ))}
            </div>
          )}
        </>
      )}
    </div>
  );
}
