import Link from 'next/link';
import { redirect } from 'next/navigation';
import { isAdmin } from '@/lib/books-admin';
import { getSeriesCatalog } from '@/lib/series';
import { saveSeriesAction } from '@/lib/series-actions';

export const dynamic = 'force-dynamic';
export const metadata = { title: '시리즈 관리', robots: { index: false } };
const input = 'mt-2 w-full rounded-lg border border-black/20 bg-transparent p-3 text-sm dark:border-white/20';

export default async function SeriesAdmin({ searchParams }: { searchParams: { error?: string; saved?: string } }) {
  if (!isAdmin()) redirect('/admin/login');
  const series = await getSeriesCatalog();
  return <main className="mx-auto min-h-screen max-w-[760px] px-5 py-10 text-black dark:text-white">
    <Link href="/admin/" className="text-sm underline">← 콘텐츠 관리</Link>
    <h1 className="mt-6 text-3xl font-bold">시리즈 관리</h1>
    <p className="mt-3 text-sm text-black/60 dark:text-white/60">시리즈를 만든 뒤 글 작성·수정 화면에서 소속과 순서를 지정하세요. 글이 없는 시리즈는 공개 목록에 표시되지 않습니다.</p>
    {searchParams.error && <p role="alert" className="mt-5 border border-red-500 p-4 text-sm">{searchParams.error === 'duplicate' ? '이미 사용 중인 주소입니다. 다른 주소를 입력해 주세요.' : '주소는 영문 소문자·숫자·하이픈으로, 제목은 120자 이내로 입력해 주세요. 소개는 600자까지입니다.'}</p>}
    {searchParams.saved && <p role="status" className="mt-5 text-sm">시리즈를 저장했습니다.</p>}
    <section className="my-8 rounded-xl border border-black/20 p-5 dark:border-white/20">
      <h2 className="text-xl font-bold">새 시리즈</h2>
      <form action={saveSeriesAction} className="mt-4 space-y-4">
        <label className="block text-sm">제목<input name="title" required maxLength={120} className={input} /></label>
        <label className="block text-sm">주소<input name="slug" required maxLength={100} pattern="[a-z0-9]+(-[a-z0-9]+)*" placeholder="my-series" className={input} /></label>
        <label className="block text-sm">소개<textarea name="description" maxLength={600} rows={3} className={input} /></label>
        <button className="rounded-lg bg-black px-5 py-3 text-sm text-white dark:bg-white dark:text-black">시리즈 만들기</button>
      </form>
    </section>
    {series.map(item => <section key={item.slug} className="mb-6 rounded-xl border border-black/20 p-5 dark:border-white/20">
      <h2 className="text-xl font-bold">{item.title}</h2><p className="mt-2 text-xs">/blog/series/{item.slug}/ · {item.posts.length}편</p>
      <form action={saveSeriesAction} className="mt-4 space-y-4">
        <input type="hidden" name="existing" value="true" /><input type="hidden" name="slug" value={item.slug} />
        <label className="block text-sm">제목<input name="title" required maxLength={120} defaultValue={item.title} className={input} /></label>
        <label className="block text-sm">소개<textarea name="description" maxLength={600} rows={3} defaultValue={item.description} className={input} /></label>
        <button className="rounded-lg border border-current px-5 py-2 text-sm">소개 수정</button>
      </form>
      <ol className="mt-5 space-y-3 text-sm">{item.posts.map(post => <li key={post.slug}><Link href={`/admin/posts/edit/blog/${post.slug}/`} className="underline underline-offset-4">순서 {post.order} · {post.title}</Link></li>)}</ol>
      {!!item.posts.length && <Link href={`/blog/series/${item.slug}/`} className="mt-5 inline-block text-sm font-semibold underline">공개 시리즈 보기 ↗</Link>}
    </section>)}
  </main>;
}
