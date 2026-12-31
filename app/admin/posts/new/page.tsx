import { redirect } from 'next/navigation';
import { getSeriesCatalog } from '@/lib/series';
import { isAdmin } from '@/lib/books-admin';
import { createPostAction } from '@/lib/posts-actions';
import PostForm from '@/components/admin/PostForm';
export const dynamic = 'force-dynamic';
export const metadata = { title: '새 글', robots: { index: false } };

export default async function NewPostPage({ searchParams }: { searchParams: { type?: string; error?: string } }) {
  if (!isAdmin()) redirect('/admin/login');
  const type = searchParams?.type === 'essay' ? 'essay' : 'blog';
  const series = type === 'blog' ? await getSeriesCatalog() : [];

  return <PostForm action={createPostAction} type={type} submitLabel="출간하기" series={series} error={searchParams.error} isNew />;
}
