import Link from 'next/link';
import type { BlogSeries } from '@/lib/series';

export default function SeriesStrip({ series }: { series: BlogSeries[] }) {
  if (series.length === 0) return null;

  return (
    <section aria-labelledby="series-strip-heading" className="mt-5">
      <div className="flex items-baseline justify-between gap-3">
        <h2
          id="series-strip-heading"
          className="m-0 font-mono text-[11px] font-normal uppercase tracking-[0.25em] text-black/50 dark:text-white/50"
        >
          시리즈로 이어 읽기
        </h2>
        <Link
          href="/blog/series/"
          className="shrink-0 text-xs font-semibold text-black/60 underline-offset-4 hover:underline dark:text-white/60"
        >
          모든 시리즈 <span aria-hidden="true">→</span>
        </Link>
      </div>
      <ul className="m-0 mt-2 flex list-none gap-2 overflow-x-auto p-0 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
        {series.map(item => (
          <li key={item.slug} className="m-0 shrink-0 p-0 before:hidden">
            <Link
              href={`/blog/series/${item.slug}/`}
              className="flex items-center gap-2 border border-solid border-black/20 bg-[#f0f0df] px-3 py-2 text-sm font-semibold text-black transition-colors hover:border-black dark:border-white/20 dark:bg-[#25291c] dark:text-white dark:hover:border-white"
            >
              <span className="whitespace-nowrap">{item.title}</span>
              <span className="whitespace-nowrap font-mono text-[11px] font-normal text-black/55 dark:text-white/55">
                {item.posts.length}편
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
