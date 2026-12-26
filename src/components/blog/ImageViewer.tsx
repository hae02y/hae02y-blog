'use client';

import { useRef } from 'react';

interface ImageViewerProps {
  src: string;
  alt: string;
}

export default function ImageViewer({ src, alt }: ImageViewerProps) {
  const dialog = useRef<HTMLDialogElement>(null);

  return (
    <>
      <figure className="brunch-figure">
        <button
          type="button"
          aria-label={alt ? `${alt} 확대` : '이미지 확대'}
          aria-haspopup="dialog"
          className="block w-full cursor-zoom-in bg-transparent p-0"
          onClick={() => dialog.current?.showModal()}
        >
          <img src={src} alt={alt} loading="lazy" decoding="async" className="brunch-img" />
        </button>
        {alt && !alt.startsWith('image') && (
          <figcaption className="brunch-figcaption">{alt}</figcaption>
        )}
      </figure>

      <dialog
        ref={dialog}
        className="lightbox-overlay"
        aria-label={alt || '이미지 확대'}
        onClick={event => {
          if (event.target === event.currentTarget) event.currentTarget.close();
        }}
      >
        <button type="button" className="lightbox-close" aria-label="이미지 닫기" onClick={() => dialog.current?.close()}>✕</button>
        <img src={src} alt={alt} loading="lazy" className="lightbox-img" />
      </dialog>
    </>
  );
}
