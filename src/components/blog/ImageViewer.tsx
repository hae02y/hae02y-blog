'use client';

import { useRef, useState } from 'react';

// Created before next dev/build. Type checking also runs on a clean checkout.
const images: Record<string, { width: number; height: number; srcSet: string }> =
  require('@/lib/article-images.generated.json');

function lookup(src: string) {
  if (!/^\/(blog|Insight)\//.test(src)) return;
  try {
    return images[decodeURI(src).normalize('NFC')];
  } catch {
    return undefined;
  }
}

interface ImageViewerProps {
  src: string;
  alt: string;
}

export default function ImageViewer({ src, alt }: ImageViewerProps) {
  const dialog = useRef<HTMLDialogElement>(null);

  const [failed, setFailed] = useState('');
  const [open, setOpen] = useState(false);
  const optimized = failed === src ? undefined : lookup(src);

  return (
    <>
      <figure className="brunch-figure">
        <button
          type="button"
          aria-label={alt ? `${alt} 확대` : '이미지 확대'}
          aria-haspopup="dialog"
          className="block w-full cursor-zoom-in bg-transparent p-0"
          onClick={() => { setOpen(true); dialog.current?.showModal(); }}
        >
          <img
            width={optimized?.width}
            height={optimized?.height}
            sizes={optimized ? '(max-width: 768px) 100vw, 768px' : undefined}
            srcSet={optimized?.srcSet}
            src={src}
            onError={optimized ? () => setFailed(src) : undefined}
            alt={alt}
            loading="lazy"
            decoding="async"
            className="brunch-img"
          />
        </button>
        {alt && !alt.startsWith('image') && (
          <figcaption className="brunch-figcaption">{alt}</figcaption>
        )}
      </figure>

      <dialog
        ref={dialog}
        onClose={() => setOpen(false)}
        className="lightbox-overlay"
        aria-label={alt || '이미지 확대'}
        onClick={event => {
          if (event.target === event.currentTarget) event.currentTarget.close();
        }}
      >
        <button type="button" className="lightbox-close" aria-label="이미지 닫기" onClick={() => dialog.current?.close()}>✕</button>
        {open && <img src={src} alt={alt} className="lightbox-img" />}
      </dialog>
    </>
  );
}
