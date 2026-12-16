import Link from 'next/link';
import { getPublicSeries } from '@/lib/series';
import SeriesShelf from '@/components/blog/SeriesShelf';
import { createPageMetadata } from '@/lib/seo';

export const dynamic = 'force-dynamic';
export const metadata = createPageMetadata({ title: '시리즈', description: '하나의 경험을 순서대로 읽는 기술 글 시리즈.', path: '/blog/series/' });

export default async function SeriesIndex() {
  const series = await getPublicSeries();
  return <main className="not-prose mx-auto min-h-screen max-w-[900px] px-5 py-10 text-black dark:text-white">
    <Link href="/blog/" className="text-sm underline underline-offset-4">← TECH</Link>
    <header className="mt-8 border-b-2 border-black pb-8 dark:border-white"><p className="font-mono text-xs tracking-[0.2em]">TECH / COLLECTIONS</p><h1 className="mt-3 text-4xl font-extrabold md:text-6xl">SERIES.</h1><p className="mt-5 text-base text-black/65 dark:text-white/70">하나의 질문에서 시작해, 구현과 검증까지.<br />연결된 경험을 순서대로 읽어 보세요.</p></header>
    <SeriesShelf series={series} />
  </main>;
}
