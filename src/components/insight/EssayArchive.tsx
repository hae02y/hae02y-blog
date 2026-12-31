import { ArrowRight, ArrowUpRight, BookOpen } from 'lucide-react';
import Link from 'next/link';
import SiteFooter from '@/components/SiteFooter';
import type { InsightPostMeta } from '@/lib/docs';
import type { getEssayPage } from '@/lib/posts';
import './essay.css';

interface ArchiveProps {
  archive: Awaited<ReturnType<typeof getEssayPage>>;
  current: number;
}

function Dateline({ post }: { post: InsightPostMeta }) {
  return (
    <div className="essay-date">
      {post.date && <time dateTime={post.date}>{post.date.replaceAll('-', '. ')}</time>}
      <span>{post.readingTime}분 분량</span>
    </div>
  );
}

export default function EssayArchive({ archive, current }: ArchiveProps) {
  const { featuredPost: lead, posts, totalPages } = archive;
  return (
    <div className="essay-paper">
      <main className="essay-edition">
        <header className="essay-mast">
          <h1>Essays<span>.</span></h1>
          <p>생각과 책, 여행을 오래 기억하기 위한 기록.</p>
          <nav aria-label="에세이와 서재">
            <Link href="/Insight/" aria-current="page">에세이</Link>
            <Link href="/Insight/books/"><BookOpen size={16} aria-hidden />서재</Link>
          </nav>
        </header>

        {lead && (
          <article>
            <Link className="essay-lead" href={lead.href}>
              {lead.heroImage && <img src={lead.heroImage} alt="" fetchPriority="high" />}
              <div className="essay-lead-copy">
                <div className="essay-kicker">Latest essay</div>
                <h2>{lead.title}</h2>
                <p>{lead.description}</p>
                <Dateline post={lead} />
              </div>
              <span className="essay-go"><ArrowUpRight size={26} strokeWidth={1.4} aria-hidden /></span>
            </Link>
          </article>
        )}

        {posts.length > 0 && (
          <section aria-labelledby="essay-archive">
            <div className="essay-rule">
              <h2 id="essay-archive">지난 글</h2>
              <span aria-hidden="true">Archive</span>
            </div>
            <div className="essay-grid">
              {posts.map(post => (
                <article key={post.href}>
                  <Link href={post.href}>
                    <div className="essay-photo">
                      {post.heroImage
                        ? <img src={post.heroImage} alt="" loading="lazy" decoding="async" />
                        : <span aria-hidden="true">Essays.</span>}
                    </div>
                    <Dateline post={post} />
                    <h3>{post.title}</h3>
                    <p>{post.description}</p>
                  </Link>
                </article>
              ))}
            </div>
          </section>
        )}
        {!lead && !posts.length && <p className="py-24 text-center">아직 공개된 에세이가 없습니다.</p>}
        {totalPages > 1 && (
          <nav className="essay-pages" aria-label="에세이 페이지 이동">
            {Array.from({ length: totalPages }, (_, i) => i + 1).map(page => (
              <Link key={page} aria-label={`${page}페이지`} aria-current={page === current ? 'page' : undefined}
                href={page === 1 ? '/Insight/' : `/Insight/page/${page}/`}>{page}</Link>
            ))}
            {current < totalPages && (
              <Link href={`/Insight/page/${current + 1}/`} rel="next" aria-label="다음 페이지">
                <ArrowRight size={17} aria-hidden />
              </Link>
            )}
          </nav>
        )}
      </main>
      <SiteFooter />
    </div>
  );
}
