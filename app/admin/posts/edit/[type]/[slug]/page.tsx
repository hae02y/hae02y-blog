import { notFound, redirect } from 'next/navigation';
import { getSeriesCatalog } from '@/lib/series';
import { isAdmin } from '@/lib/books-admin';
import { updatePostAction, getPostRowForEdit } from '@/lib/posts-actions';
import PostForm from '@/components/admin/PostForm';
export const dynamic = 'force-dynamic';
export const metadata = { title: '글 수정', robots: { index: false } };

export default async function EditPostPage({ params, searchParams }: { params: { type: string; slug: string }; searchParams: { error?: string } }) {
  if (!isAdmin()) redirect('/admin/login');
  const type = params.type === 'essay' ? 'essay' : 'blog';
  const slug = decodeURIComponent(params.slug);

  const post = await getPostRowForEdit(type, slug);
  if (!post) notFound();

  const series = type === 'blog' ? await getSeriesCatalog() : [];
  const action = updatePostAction.bind(null, type, slug);

  return <PostForm action={action} type={type} defaults={post} submitLabel="수정 저장" series={series} error={searchParams.error} />;
}
