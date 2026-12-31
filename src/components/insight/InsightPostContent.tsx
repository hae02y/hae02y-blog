import Link from 'next/link';
import ArticleByline from '@/components/blog/ArticleByline';
import type { DocPage } from '@/lib/docs';
import { MarkdownRenderer } from '@/lib/markdown-renderer';
import ReadingProgress from '@/components/blog/ReadingProgress';
import { siteConfig } from '@/config/site';
import SiteFooter from '@/components/SiteFooter';
import ReadingNav from './ReadingNav';
import './essay.css';

interface InsightPostContentProps {
  page: DocPage;
  readingTime: number;
}

export default function InsightPostContent({ page, readingTime }: InsightPostContentProps) {
  const dateFormatter = new Intl.DateTimeFormat('ko-KR', {
    year: 'numeric',
    month: 'long',
    day: 'numeric',
  });

  return (
    <div className="essay-paper essay-reader">
      <ReadingProgress />
      <article>
        <header className="essay-opening">
          <Link className="essay-home" href="/Insight/" aria-label="에세이 목록">Essays<span>.</span></Link>
          <h1>{page.title}</h1>
          {page.description && <p>{page.description}</p>}
          <div className="essay-date">
            <ArticleByline names={page.authors} />
            {page.date && <time dateTime={page.date}>{dateFormatter.format(new Date(page.date))}</time>}
            <span>{readingTime}분 분량</span>
          </div>
        </header>
        {page.heroImage && (
          <img src={page.heroImage} alt="" className="essay-frontispiece" fetchPriority="high" />
        )}

        <div className="brunch-reading-layout">
          <MarkdownRenderer articleLayout content={page.content} assetBasePath={page.assetBasePath} />
        </div>

        <footer className="brunch-footer">
          <div className="essay-end" aria-hidden="true">❦</div>
          {Boolean(page.tags?.length) && (
            <div className="essay-topics">
              {page.tags?.map(tag => <span key={tag}>#{tag}</span>)}
            </div>
          )}
          <ReadingNav kind="essay" slug={page.slug.join('/')} />
          <div className="brunch-author">
            <img src={siteConfig.author.image} alt={siteConfig.author.name} className="brunch-author-img" />
            <div>
              <p className="brunch-author-name">{siteConfig.author.name}</p>
              <p className="brunch-author-desc">{siteConfig.author.bio}</p>
              <a
                href={siteConfig.links.wikidocs}
                target="_blank"
                rel="noopener noreferrer"
                className="brunch-author-link"
              >
                위키독스 저자 페이지 ↗
              </a>
            </div>
          </div>
          <Link href="/Insight/" className="brunch-back">
            ← 에세이 목록으로 돌아가기
          </Link>
        </footer>
      </article>
      <SiteFooter />
    </div>
  );
}
