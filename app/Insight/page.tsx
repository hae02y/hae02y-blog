import EssayArchive from '@/components/insight/EssayArchive';
import { getEssayPage } from '@/lib/posts';
import { createPageMetadata } from '@/lib/seo';
import type { Metadata } from 'next';

export const metadata: Metadata = createPageMetadata({
  title: 'ESSAY',
  socialTitle: 'ESSAY | Hae02y Devlog',
  description: '생각과 책, 여행을 오래 기억하기 위한 기록.',
  path: '/Insight/',
});

export const dynamic = 'force-dynamic';

export default async function InsightPage() {
  return <EssayArchive archive={await getEssayPage(1)} current={1} />;
}
