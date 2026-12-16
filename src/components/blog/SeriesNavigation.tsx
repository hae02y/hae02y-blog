import Link from 'next/link';
import type { BlogSeries } from '@/lib/series';

export function SeriesContents({ series, currentSlug }: { series: BlogSeries; currentSlug: string }) {
  const current = series.posts.findIndex(post => post.slug === currentSlug);
  return <section className="series-panel not-prose" aria-label="이 글이 속한 시리즈">
    <div className="series-panel-top"><span className="series-kicker">SERIES</span><span>{current + 1} / {series.posts.length}편</span></div>
    <Link href={`/blog/series/${series.slug}/`} className="series-panel-title">{series.title} <span aria-hidden="true">↗</span></Link>
    <details className="series-details">
      <summary>시리즈 목차 <span>현재 읽는 글 확인하기</span></summary>
      <ol>{series.posts.map((post, index) => <li key={post.slug}>
        <Link href={`/blog/${post.slug}/`} aria-current={post.slug === currentSlug ? 'page' : undefined}>
          <span className="series-number">{String(index + 1).padStart(2, '0')}</span><span>{post.title}</span>
          {post.slug === currentSlug && <span className="series-current">읽는 중</span>}
        </Link>
      </li>)}</ol>
    </details>
  </section>;
}

export function SeriesNextPrevious({ series, currentSlug }: { series: BlogSeries; currentSlug: string }) {
  const index = series.posts.findIndex(post => post.slug === currentSlug);
  const previous = series.posts[index - 1];
  const next = series.posts[index + 1];
  return <section className="series-ending not-prose" aria-label="시리즈 이어 읽기">
    <p className="series-kicker">이 시리즈에서 이어 읽기</p>
    <Link href={`/blog/series/${series.slug}/`} className="series-panel-title">{series.title} ↗</Link>
    <nav className="brunch-post-nav" aria-label="시리즈 이전 다음 편">
      {previous ? <Link href={`/blog/${previous.slug}/`} className="brunch-post-nav-card"><span className="brunch-post-nav-label">← 이전 편 · {index}편</span><span className="brunch-post-nav-title">{previous.title}</span></Link> : <span />}
      {next ? <Link href={`/blog/${next.slug}/`} className="brunch-post-nav-card"><span className="brunch-post-nav-label">다음 편 · {index + 2}편 →</span><span className="brunch-post-nav-title">{next.title}</span></Link> : <p className="series-last">현재 공개된 마지막 편입니다.<br /><Link href={`/blog/series/${series.slug}/`}>시리즈 전체 보기 →</Link></p>}
    </nav>
  </section>;
}
