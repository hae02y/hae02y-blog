import Link from 'next/link';
import { cn } from '@/lib/utils';

const PAGE_BLOCK_SIZE = 5;

interface BlogPaginatorProps {
  totalPages: number;
  currentPage: number;
}

export default function BlogPaginator({ totalPages, currentPage }: BlogPaginatorProps) {
  const currentBlock = Math.floor((currentPage - 1) / PAGE_BLOCK_SIZE);
  const startPage = currentBlock * PAGE_BLOCK_SIZE + 1;
  const endPage = Math.min(startPage + PAGE_BLOCK_SIZE - 1, totalPages);

  const pagesToShow = Array.from(
    { length: endPage - startPage + 1 },
    (_, i) => startPage + i,
  );

  const toPageLink = (page: number) => (page === 1 ? '/blog/' : `/blog/page/${page}/`);

  return (
    <nav aria-label="페이지 이동" className="flex justify-center gap-2 flex-wrap">
      {pagesToShow.map(page => {
        const isActive = page === currentPage;
        return (
          <Link
            key={page}
            href={toPageLink(page)}
            aria-current={isActive ? 'page' : undefined}
            className={cn(
              'min-w-9 border border-solid px-3 py-1.5 text-center font-mono text-xs transition-colors',
              isActive
                ? 'border-black bg-black text-white dark:border-white dark:bg-white dark:text-black'
                : 'border-black/20 text-black hover:border-black dark:border-white/25 dark:text-white dark:hover:border-white',
            )}
          >
            {page}
          </Link>
        );
      })}
    </nav>
  );
}
