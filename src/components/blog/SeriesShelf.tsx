import Link from 'next/link';
import type { BlogSeries } from '@/lib/series';

export default function SeriesShelf({ series, compact = false }: { series: BlogSeries[]; compact?: boolean }) {
  return <section aria-labelledby="series-heading" className="my-8 text-black dark:text-white">
    <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
      <div><p className="font-mono text-[10px] tracking-[0.2em] text-black/60 dark:text-white/60">READ IN ORDER</p>
        <h2 id="series-heading" className="mt-1 text-2xl font-bold">시리즈로 이어 읽기</h2></div>
      {compact && <Link href="/blog/series/" className="text-sm font-semibold underline underline-offset-4">모든 시리즈 ↗</Link>}
    </div>
    <div className="grid gap-4 sm:grid-cols-2">
      {series.map((item, index) => <Link key={item.slug} href={`/blog/series/${item.slug}/`} className="group relative flex flex-col border-2 border-black bg-[#f0f0df] p-5 transition-transform hover:-translate-y-1 focus-visible:outline-offset-4 dark:border-white dark:bg-[#25291c]">
        <div className="flex items-center justify-between font-mono text-xs"><span>SERIES {String(index + 1).padStart(2, '0')}</span><span className="border border-current px-2 py-1">{item.posts.length}편 공개</span></div>
        <h3 className="mt-5 text-xl font-bold leading-snug group-hover:underline">{item.title}</h3>
        <p className="mt-3 flex-1 text-sm leading-relaxed text-black/70 dark:text-white/75">{item.description}</p>
        <span className="mt-6 border-t border-black/25 pt-3 text-sm font-semibold dark:border-white/25">목차와 읽는 순서 <span aria-hidden="true">→</span></span>
      </Link>)}
    </div>
    {series.length === 0 && <p className="border border-black/20 p-6 dark:border-white/20">공개된 시리즈가 아직 없습니다. <Link href="/blog/" className="underline">기술 글 둘러보기</Link></p>}
  </section>;
}
