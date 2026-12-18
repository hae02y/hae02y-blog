import Link from 'next/link';
import type { BlogPostMeta } from '@/lib/posts';
import { getSeriesBySlug } from '@/lib/series';

const MAX_TAGS = 3;

function formatDate(date: string) {
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(date);
  return match ? `${match[1]}. ${match[2]}. ${match[3]}.` : date;
}

async function SeriesLabel({ seriesSlug, postSlug }: { seriesSlug?: string | null; postSlug: string }) {
  if (!seriesSlug) return null;
  const series = await getSeriesBySlug(seriesSlug);
  if (!series) return null;
  const position = series.posts.findIndex(post => post.slug === postSlug) + 1;

  return (
    <Link
      href={`/blog/series/${series.slug}/`}
      className="border-l-2 border-solid border-black bg-[#f0f0df] px-2 py-0.5 text-[11px] font-semibold text-black hover:underline dark:border-[#e4ed9c] dark:bg-[#25291c] dark:text-[#e4ed9c]"
    >
      {series.title} {position}/{series.posts.length}
    </Link>
  );
}

export default function PostListItem({ post }: { post: BlogPostMeta }) {
  const tags = post.tags.slice(0, MAX_TAGS);
  const hiddenTags = post.tags.length - tags.length;

  return (
    <article className="border-b border-solid border-black/10 py-6 dark:border-white/15">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 font-mono text-[11px] text-black/50 dark:text-white/50">
        {post.date && <time dateTime={post.date}>{formatDate(post.date)}</time>}
        <span aria-hidden="true">·</span>
        <span>{post.readingTime}분</span>
        <SeriesLabel seriesSlug={post.seriesSlug} postSlug={post.slug} />
      </div>
      <h2 className="m-0 mt-2 text-xl font-bold leading-snug md:text-[22px]">
        <Link
          href={`/blog/${post.slug}/`}
          className="text-black underline-offset-4 hover:underline dark:text-white"
        >
          {post.title}
        </Link>
      </h2>
      {post.description && (
        <p className="m-0 mt-2 line-clamp-2 text-sm leading-relaxed text-black/65 dark:text-white/65 md:text-[15px]">
          {post.description}
        </p>
      )}
      {tags.length > 0 && (
        <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
          {tags.map(tag => (
            <Link
              key={tag}
              href={`/blog/tags/${encodeURIComponent(tag)}/`}
              className="text-black/50 hover:text-black hover:underline dark:text-white/50 dark:hover:text-white"
            >
              #{tag}
            </Link>
          ))}
          {hiddenTags > 0 && (
            <span className="text-black/35 dark:text-white/35">+{hiddenTags}</span>
          )}
        </div>
      )}
    </article>
  );
}
