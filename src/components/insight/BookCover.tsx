'use client';

import { useState } from 'react';
import type { BookMeta } from '@/lib/books';

export default function BookCover({ cover, title, detail = false }: Pick<BookMeta, 'cover' | 'title'> & { detail?: boolean }) {
  const [failed, setFailed] = useState<string>();
  if (!cover || cover === failed) {
    return <span className="shelf-placeholder" aria-hidden="true">{title}</span>;
  }
  return (
    <img
      src={cover}
      alt={detail ? `${title} 표지` : ''}
      loading={detail ? 'eager' : 'lazy'}
      onError={() => setFailed(cover)}
    />
  );
}
