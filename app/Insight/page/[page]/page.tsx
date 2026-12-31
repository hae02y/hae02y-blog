import EssayArchive from '@/components/insight/EssayArchive';
import { notFound, redirect } from 'next/navigation';
import { getEssayPage } from '@/lib/posts';
import { createPageMetadata } from '@/lib/seo';
import type { Metadata } from 'next';

export const dynamic = 'force-dynamic';

export function generateMetadata({ params }: { params: { page: string } }): Metadata {
  const pageNum = Number(params.page);
  const path = pageNum === 1 ? '/Insight/' : `/Insight/page/${params.page}/`;

  return {
    ...createPageMetadata({
      title: `ESSAY - 페이지 ${params.page}`,
      description: `생각과 책, 여행을 오래 기억하기 위한 에세이 ${params.page}페이지.`,
      path,
    }),
    robots: {
      index: false,
      follow: true,
    },
  };
}

export default async function InsightPageN({ params }: { params: { page: string } }) {
  const pageNum = Number(params.page);
  if (!Number.isSafeInteger(pageNum) || pageNum < 1) notFound();
  if (pageNum === 1) redirect('/Insight/');

  const archive = await getEssayPage(pageNum);
  if (!archive.posts.length) notFound();
  return <EssayArchive archive={archive} current={pageNum} />;
}
