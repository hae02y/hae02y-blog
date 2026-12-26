import Link from 'next/link';
import { cn } from '@/lib/utils';

const PAGE_BLOCK_SIZE = 5;

interface BlogPaginatorProps {
  totalPages: number;
  currentPage: number;
}

export default function BlogPaginator({ totalPages, currentPage }: BlogPaginatorProps) {
  const startPage = Math.max(1, Math.min(currentPage - Math.floor(PAGE_BLOCK_SIZE / 2), totalPages - PAGE_BLOCK_SIZE + 1));
  const endPage = Math.min(startPage + PAGE_BLOCK_SIZE - 1, totalPages);

  const pagesToShow = Array.from(
    { length: endPage - startPage + 1 },
    (_, i) => startPage + i,
  );

  if (totalPages < 2) return null;

  const toPageLink = (page: number) => (page === 1 ? '/blog/' : `/blog/page/${page}/`);

  return (
    <nav aria-label="페이지 이동" className="flex items-center justify-center gap-1 sm:gap-2 flex-wrap">
      {currentPage > 1 && (
        <Link href={toPageLink(currentPage - 1)} rel="prev" aria-label="이전 페이지" className="px-1 sm:px-2 py-1.5">←</Link>
      )}
      {pagesToShow.map(page => {
        const isActive = page === currentPage;
        return (
          <Link
            key={page}
            href={toPageLink(page)}
            aria-current={isActive ? 'page' : undefined}
            className={cn(
              'min-w-8 sm:min-w-9 border border-solid px-2 sm:px-3 py-1.5 text-center font-mono text-xs transition-colors',
              isActive
                ? 'border-black bg-black text-white dark:border-white dark:bg-white dark:text-black'
                : 'border-black/20 text-black hover:border-black dark:border-white/25 dark:text-white dark:hover:border-white',
            )}
          >
            {page}
          </Link>
        );
      })}
      {currentPage < totalPages && (
        <Link href={toPageLink(currentPage + 1)} rel="next" aria-label="다음 페이지" className="px-1 sm:px-2 py-1.5">→</Link>
      )}
    </nav>
  );
}
