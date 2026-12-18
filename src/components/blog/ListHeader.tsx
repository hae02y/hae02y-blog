import type { ReactNode } from 'react';
import Link from 'next/link';

interface ListHeaderLink {
  href: string;
  label: string;
}

interface ListHeaderProps {
  eyebrow: string;
  title: string;
  meta?: string;
  links?: ListHeaderLink[];
  children?: ReactNode;
}

export default function ListHeader({ eyebrow, title, meta, links = [], children }: ListHeaderProps) {
  return (
    <header className="border-b-2 border-solid border-black pb-4 dark:border-white">
      <p className="m-0 font-mono text-[11px] uppercase tracking-[0.25em] text-black/50 dark:text-white/50">
        {eyebrow}
      </p>
      <div className="mt-2 flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
        <div className="flex min-w-0 flex-wrap items-baseline gap-x-3 gap-y-1">
          <h1 className="m-0 break-words text-3xl font-extrabold tracking-tight text-black dark:text-white md:text-4xl">
            {title}
          </h1>
          {meta && (
            <span className="font-mono text-xs text-black/50 dark:text-white/50">{meta}</span>
          )}
        </div>
        {links.length > 0 && (
          <nav aria-label="목록 이동" className="flex flex-wrap gap-x-4 gap-y-1 text-sm font-semibold">
            {links.map(link => (
              <Link
                key={link.href}
                href={link.href}
                className="text-black underline-offset-4 hover:underline dark:text-white"
              >
                {link.label} <span aria-hidden="true">→</span>
              </Link>
            ))}
          </nav>
        )}
      </div>
      {children}
    </header>
  );
}
