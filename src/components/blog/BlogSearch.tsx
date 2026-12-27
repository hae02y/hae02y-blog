import Link from 'next/link';
import { categories, normalize, search, type Category } from '@/lib/search';

function snippet(body: string, description: string | null, terms: string[]) {
  const text = (body || description || '').normalize('NFKC');
  const lower = normalize(text);
  const index = terms.map(term => lower.indexOf(term)).find(i => i >= 0);
  if (index === undefined) return (description || text).slice(0, 170);
  const start = Math.max(0, index - 55);
  const end = index + 115;
  return (start ? '…' : '') + text.slice(start, end).trim() + (end < text.length ? '…' : '');
}

export default async function BlogSearch({ query, filter }: { query: string; filter?: string }) {
  const category: Category = filter === 'blog' || filter === 'essay' || filter === 'book' ? filter : 'all';
  const terms = [...new Set(normalize(query).split(/\s+/).filter(Boolean))];
  const matches = await search(terms);
  const results = matches.filter(item => category === 'all' || item.kind === category);
  const escaped = terms.map(term => term.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
  const pattern = new RegExp('(' + escaped.sort((a, b) => b.length - a.length).join('|') + ')', 'iu');
  function highlight(value: string) {
    return value.normalize('NFKC').split(pattern).map((part, i) => i % 2 ? <mark key={i}>{part}</mark> : part);
  }

  return (
    <div className="not-prose">
      <form action="/search/" method="get" role="search" className="flex flex-col gap-3 sm:flex-row">
        <label htmlFor="blog-search" className="sr-only">블로그 글 검색</label>
        <input
          id="blog-search"
          name="q"
          type="search"
          maxLength={120}
          defaultValue={query}
          placeholder="제목, 태그, 저자, 본문 검색"
          autoComplete="off"
          autoFocus
          className="min-w-0 flex-1 border-2 border-black bg-white px-4 py-3 font-mono text-sm text-black outline-none placeholder:text-black/45 focus:ring-2 focus:ring-black focus:ring-offset-2 dark:border-white dark:bg-black dark:text-white dark:placeholder:text-white/45 dark:focus:ring-white"
        />
        {category !== 'all' && <input type="hidden" name="type" value={category} />}
        <button
          type="submit"
          className="border-2 border-black bg-black px-6 py-3 font-mono text-xs font-bold uppercase tracking-[0.2em] text-white transition-transform hover:-translate-y-0.5 dark:border-white dark:bg-white dark:text-black"
        >
          Search
        </button>
      </form>

      <nav aria-label="검색 범위" className="mt-4 grid grid-cols-2 gap-2 text-center text-sm min-[420px]:grid-cols-4">
        {Object.entries(categories).map(([key, label]) => {
          const active = category === key;
          const count = key === 'all' ? matches.length : matches.filter(item => item.kind === key).length;
          const params = new URLSearchParams();
          if (query) params.set('q', query);
          if (key !== 'all') params.set('type', key);
          return (
            <Link key={key} prefetch={false} aria-current={active ? 'page' : undefined}
              href={params.size ? '/search/?' + params : '/search/'}
              className={`border px-1 py-2 ${active ? 'bg-black text-white dark:bg-white dark:text-black' : 'border-current hover:underline'}`}>
              {label}{query && ` ${count}`}
            </Link>
          );
        })}
      </nav>

      <div className="mt-6 break-words" aria-live="polite">
        {query ? (
          <p className="font-mono text-xs uppercase tracking-[0.16em] text-black/60 dark:text-white/60">
            “{query}” 검색 결과 {results.length}개
          </p>
        ) : (
          <p className="font-mono text-xs uppercase tracking-[0.16em] text-black/60 dark:text-white/60">
            기술 글, 에세이, 책에서 검색할 수 있습니다.
          </p>
        )}
      </div>

      {query && results.length === 0 && (
        <div className="mt-6 border-2 border-dashed border-black/40 px-5 py-10 text-center dark:border-white/40">
          <p className="font-mono text-sm text-black dark:text-white">검색 결과가 없습니다.</p>
        </div>
      )}

      <div className="mt-6 flex flex-col gap-4">
        {results.map(document => (
          <article
            key={document.href}
            className="break-words border-2 border-black bg-white px-5 py-5 brutal-shadow transition-transform hover:-translate-y-1 dark:border-white dark:bg-black"
          >
            <div className="flex flex-wrap items-center gap-2 font-mono text-[10px] uppercase tracking-[0.14em] text-black/60 dark:text-white/60">
              <span>{categories[document.kind]}</span>
              {document.date && <time dateTime={document.date}>{document.date}</time>}
              {document.author && <span>{highlight(document.author)}</span>}
              {[...new Set(document.tags)].map(tag => <span key={tag}>#{highlight(tag)}</span>)}
            </div>
            <h2 className="mb-0 mt-3 text-xl font-bold">
              <Link href={document.href} prefetch={false} className="text-black hover:underline dark:text-white">
                {highlight(document.title)}
              </Link>
            </h2>
            <p className="mt-3 text-sm leading-relaxed text-black/70 dark:text-white/70">
              {highlight(snippet(document.text, document.description, terms))}
            </p>
          </article>
        ))}
      </div>
    </div>
  );
}
