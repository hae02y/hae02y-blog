'use client';

import { useEffect, useRef, useState } from 'react';
import type { ArticleSection } from '@/lib/heading-links';

export default function ArticleToc({ sections }: { sections: ArticleSection[] }) {
  const [current, setCurrent] = useState<string>();
  const desktopList = useRef<HTMLDivElement>(null);
  const disclosure = useRef<HTMLDetailsElement>(null);

  useEffect(() => {
    const headings = sections.map(({ id }) => document.getElementById(id))
      .filter((el): el is HTMLElement => el !== null);
    if (!headings.length) return;

    let frame = 0;
    const update = () => {
      frame = 0;
      // Match the native fragment landing position, including the fixed navbar.
      const offset = parseFloat(getComputedStyle(headings[0]).scrollMarginTop) + 2;
      let low = 0;
      let high = headings.length;
      while (low < high) {
        const mid = Math.floor((low + high) / 2);
        if (headings[mid].getBoundingClientRect().top <= offset) low = mid + 1;
        else high = mid;
      }
      setCurrent(headings[Math.max(0, low - 1)].id);
    };
    const schedule = () => {
      if (!frame) frame = requestAnimationFrame(update);
    };
    const observer = new ResizeObserver(schedule);
    const body = headings[0].closest('.brunch-content');
    if (body) observer.observe(body);
    update();
    window.addEventListener('scroll', schedule, { passive: true });
    window.addEventListener('resize', schedule);
    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
      window.removeEventListener('scroll', schedule);
      window.removeEventListener('resize', schedule);
    };
  }, [sections]);

  useEffect(() => {
    const list = desktopList.current;
    const item = list?.querySelector('[aria-current="location"]');
    if (!list?.clientHeight || !item) return;
    const bounds = list.getBoundingClientRect();
    const rect = item.getBoundingClientRect();
    if (rect.top < bounds.top) list.scrollTop += rect.top - bounds.top;
    else if (rect.bottom > bounds.bottom) list.scrollTop += rect.bottom - bounds.bottom;
  }, [current]);

  const activeSection = sections.find(section => section.id === current);
  const activeParent = activeSection?.parent ?? current;
  function links(compact: boolean) {
    return <ul>{sections.map(({ id, label, parent }) => (
      <li key={id} className={parent ? 'toc-subsection' : undefined}
        hidden={Boolean(compact && current && parent && parent !== activeParent)}>
        <a href={'#' + encodeURIComponent(id)} aria-current={current === id ? 'location' : undefined}
          onClick={event => {
            if (!compact && disclosure.current && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey) {
              disclosure.current.open = false;
            }
          }}>{label}</a>
      </li>
    ))}</ul>;
  }

  return <nav className="article-toc" aria-label="본문 목차">
    <div className="toc-desktop">
      <p>목차</p>
      <div className="toc-scroll" ref={desktopList}>{links(true)}</div>
    </div>
    <details ref={disclosure} className="toc-mobile">
      <summary>목차</summary>
      {links(false)}
    </details>
  </nav>;
}
