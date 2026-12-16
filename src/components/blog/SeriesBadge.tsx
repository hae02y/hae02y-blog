import Link from 'next/link';
import { getSeriesBySlug } from '@/lib/series';

export default async function SeriesBadge({ seriesSlug, postSlug }: { seriesSlug?: string | null; postSlug: string }) {
  if (!seriesSlug) return null;
  const series = await getSeriesBySlug(seriesSlug);
  if (!series) return null;
  const position = series.posts.findIndex(post => post.slug === postSlug) + 1;
  return <Link href={`/blog/series/${series.slug}/`} className="mb-3 inline-flex max-w-full flex-wrap items-center gap-x-2 gap-y-1 border-l-4 border-black bg-[#f0f0df] px-3 py-2 text-xs font-semibold text-black hover:underline dark:border-[#e4ed9c] dark:bg-[#25291c] dark:text-[#e4ed9c]">
    <span className="font-mono text-[10px] tracking-widest">SERIES</span>
    <span>{series.title}</span><span className="whitespace-nowrap">{position} / {series.posts.length}편 →</span>
  </Link>;
}
