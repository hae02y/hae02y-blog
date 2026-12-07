import type { Element, Root, RootContent } from 'hast';

export type ArticleSection = { id: string; label: string; parent?: string };

declare module 'hast' {
  interface ElementData {
    articleSections?: ArticleSection[];
  }
}

function plainText(node: RootContent): string {
  if (node.type === 'text') return node.value;
  if (node.type !== 'element') return '';
  if (node.tagName === 'img') return String(node.properties.alt || '');
  return node.children.map(plainText).join('');
}

// Assign fragments in document order and retain IDs already written by the author.
export function headingLinks(options: { articleLayout?: boolean } = {}) {
  return (tree: Root) => {
    const used = new Set<string>();
    const headings: Element[] = [];
    function collect(node: Root | RootContent) {
      if (node.type === 'element') {
        if (typeof node.properties.id === 'string') used.add(node.properties.id);
        if (/^h[23]$/.test(node.tagName)) headings.push(node);
      }
      if (node.type === 'root' || node.type === 'element') node.children.forEach(collect);
    }
    collect(tree);
    const sections: ArticleSection[] = [];
    let parent: string | undefined;
    for (const heading of headings) {
      const label = plainText(heading).trim();
      if (!label) continue;
      let id = heading.properties.id;
      if (typeof id !== 'string' || !id) {
        const slug = label.normalize('NFC').toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '-').replace(/^-|-$/g, '');
        const base = slug ? `section-${slug}` : 'section';
        let candidate = base;
        let suffix = 2;
        while (used.has(candidate)) candidate = `${base}-${suffix++}`;
        used.add(candidate);
        heading.properties.id = id = candidate;
      }
      heading.children.push({
        type: 'element', tagName: 'a',
        properties: { href: '#' + encodeURIComponent(id), className: ['section-permalink'], ariaLabel: label + ' · 이 절 링크' },
        children: [],
      });
      if (options.articleLayout) {
        const isSubsection = heading.tagName === 'h3';
        sections.push({ id, label, parent: isSubsection ? parent : undefined });
        if (!isSubsection) parent = id;
      }
    }
    if (options.articleLayout) {
      const body: Element = {
        type: 'element', tagName: 'div', properties: { className: ['brunch-content'] },
        children: tree.children.filter(node => node.type !== 'doctype'),
      };
      tree.children = [body];
      if (sections.length >= 2) {
        tree.children.unshift({
          type: 'element', tagName: 'nav', properties: {}, children: [],
          data: { articleSections: sections },
        });
      }
    }
  };
}
