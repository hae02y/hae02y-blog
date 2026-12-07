import Link from 'next/link';
import { articleAuthors } from '@/lib/seo';

export default function ArticleByline({ names }: { names?: string[] }) {
  return <span>{articleAuthors(names).map((author, index) => (
    <span key={author.name}>{index > 0 && ', '}{'url' in author
      ? <Link href="/about/" rel="author">{author.name}</Link>
      : author.name}</span>
  ))}</span>;
}
