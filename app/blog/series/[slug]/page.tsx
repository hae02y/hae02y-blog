import Link from 'next/link';
import { notFound } from 'next/navigation';
import { getSeriesBySlug } from '@/lib/series';
import { createPageMetadata } from '@/lib/seo';

export const dynamic = 'force-dynamic';
export async function generateMetadata({ params }: { params: { slug: string } }) {
  const series = await getSeriesBySlug(params.slug);
  return series ? createPageMetadata({ title: series.title, description: series.description, path: `/blog/series/${series.slug}/` }) : {};
}
export default async function SeriesDetail({ params }: { params: { slug: string } }) {
  const series = await getSeriesBySlug(params.slug);
  if (!series) notFound();
  return <main className="not-prose mx-auto min-h-screen max-w-[780px] px-5 py-10 text-black dark:text-white">
    <Link href="/blog/series/" className="text-sm underline underline-offset-4">← 모든 시리즈</Link>
    <header className="mt-8 border-2 border-black bg-[#f0f0df] p-6 dark:border-white dark:bg-[#25291c] md:p-9">
      <p className="font-mono text-xs tracking-widest">SERIES · {series.posts.length}편 공개</p>
      <h1 className="mt-5 text-3xl font-extrabold leading-tight md:text-4xl">{series.title}</h1>
      <p className="mt-5 leading-relaxed text-black/70 dark:text-white/75">{series.description}</p>
      <Link href={`/blog/${series.posts[0].slug}/`} className="mt-7 inline-block bg-black px-5 py-3 text-sm font-semibold text-white dark:bg-white dark:text-black">첫 편부터 읽기 →</Link>
    </header>
    <h2 className="mb-5 mt-10 text-xl font-bold">읽는 순서</h2>
    <ol className="space-y-4">{series.posts.map((post, index) => <li key={post.slug}>
      <Link href={`/blog/${post.slug}/`} className="group flex gap-4 border-b border-black/20 py-5 dark:border-white/20 md:gap-6">
        <span className="font-mono text-2xl text-black/45 dark:text-white/50">{String(index + 1).padStart(2, '0')}</span>
        <div className="min-w-0"><h3 className="text-lg font-bold group-hover:underline">{post.title}</h3><p className="mt-2 text-sm leading-relaxed text-black/65 dark:text-white/70">{post.description}</p><p className="mt-3 font-mono text-xs text-black/50 dark:text-white/50">{post.date} · 읽기 →</p></div>
      </Link>
    </li>)}</ol>
  </main>;
}
