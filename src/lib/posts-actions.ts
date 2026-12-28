'use server';

import { redirect } from 'next/navigation';
import { revalidatePath } from 'next/cache';
import { and, eq, ne, sql } from 'drizzle-orm';
import { getDb, schema } from '@/db';
import type { PostRow } from '@/db/schema';
import { isAdmin, startAdminSession, endAdminSession, verifyPassword } from '@/lib/books-admin';

const ADMIN = '/admin';

function slugify(title: string): string {
  const base = title
    .trim()
    .toLowerCase()
    .replace(/\s+/g, '-')
    .replace(/[^\p{L}\p{N}-]/gu, '')
    .replace(/-+/g, '-')
    .replace(/^-|-$/g, '');
  return base || 'post';
}

function parseList(value: FormDataEntryValue | null): string[] {
  return String(value ?? '')
    .split(',')
    .map(s => s.trim())
    .filter(Boolean);
}

function normalizeType(value: FormDataEntryValue | null): 'blog' | 'essay' {
  return String(value ?? '') === 'essay' ? 'essay' : 'blog';
}

async function uniqueSlug(type: string, title: string, providedSlug: string): Promise<string> {
  const base = providedSlug ? slugify(providedSlug) : slugify(title);
  const db = getDb();
  let candidate = base;
  let n = 2;
  while (true) {
    const rows = await db
      .select({ id: schema.posts.id })
      .from(schema.posts)
      .where(and(eq(schema.posts.type, type), eq(schema.posts.slug, candidate)))
      .limit(1);
    if (rows.length === 0) return candidate;
    candidate = `${base}-${n++}`;
  }
}

function deriveDescription(content: string): string | null {
  const text = content
    .replace(/```[\s\S]*?```/g, '')
    .replace(/`([^`]+)`/g, '$1')
    .replace(/!\[[^\]]*\]\([^)]*\)/g, '')
    .replace(/\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replace(/^#{1,6}\s+/gm, '')
    .replace(/\*{1,3}([^*]+)\*{1,3}/g, '$1')
    .replace(/<[^>]+>/g, '')
    .replace(/\s+/g, ' ')
    .trim();
  return text ? `${text.slice(0, 100)}…` : null;
}

function parseForm(formData: FormData) {
  const content = String(formData.get('content') ?? '');
  const type = normalizeType(formData.get('type'));
  const seriesSlug = type === 'blog' ? String(formData.get('seriesSlug') ?? '').trim() || null : null;
  const description = String(formData.get('description') ?? '').trim() || deriveDescription(content);
  return {
    type,
    seriesSlug,
    seriesOrder: seriesSlug ? Number(formData.get('seriesOrder')) : null,
    title: String(formData.get('title') ?? '').trim(),
    description,
    tags: parseList(formData.get('tags')),
    authors: parseList(formData.get('authors')),
    heroImage: String(formData.get('heroImage') ?? '').trim() || null,
    date: String(formData.get('date') ?? '').trim() || null,
    comments: formData.get('comments') != null,
    content: String(formData.get('content') ?? ''),
  };
}

async function validSeries(data: ReturnType<typeof parseForm>, slug?: string) {
  if (!data.seriesSlug) return true;
  if (!Number.isSafeInteger(data.seriesOrder) || !data.seriesOrder || data.seriesOrder < 1 || data.seriesOrder > 1000000) return false;
  const [series, occupied] = await Promise.all([
    getDb().select({ slug: schema.series.slug }).from(schema.series).where(eq(schema.series.slug, data.seriesSlug)).limit(1),
    getDb().select({ slug: schema.posts.slug }).from(schema.posts).where(and(
      eq(schema.posts.seriesSlug, data.seriesSlug), eq(schema.posts.seriesOrder, data.seriesOrder),
      slug ? ne(schema.posts.slug, slug) : undefined,
    )).limit(1),
  ]);
  return series.length > 0 && occupied.length === 0;
}

function isSeriesConstraint(error: unknown): boolean {
  if (!error || typeof error !== 'object') return false;
  const e = error as { code?: string; constraint?: string; cause?: unknown };
  return (e.code === '23505' && e.constraint === 'posts_series_order_idx') ||
    (e.code === '23503' && e.constraint === 'posts_series_slug_fkey') || Boolean(e.cause && isSeriesConstraint(e.cause));
}

function requireAdmin() {
  if (!isAdmin()) redirect(`${ADMIN}/login`);
}

export async function adminLoginAction(formData: FormData): Promise<void> {
  if (!verifyPassword(String(formData.get('password') ?? ''))) {
    redirect(`${ADMIN}/login?error=1`);
  }
  startAdminSession();
  redirect(ADMIN);
}

export async function adminLogoutAction(): Promise<void> {
  endAdminSession();
  redirect('/');
}

export async function createPostAction(formData: FormData): Promise<{ error: string } | { saved: true }> {
  requireAdmin();
  const data = parseForm(formData);
  if (!data.title) return { error: 'title' };
  if (!await validSeries(data)) return { error: 'series' };

  const slug = await uniqueSlug(data.type, data.title, String(formData.get('slug') ?? ''));
  try {
    await getDb().insert(schema.posts).values({ ...data, slug });
  } catch (error) {
    if (isSeriesConstraint(error)) return { error: 'series' };
    throw error;
  }
  revalidatePath('/blog', 'layout');
  revalidatePath('/sitemap.xml');

  revalidatePath(data.type === 'blog' ? '/blog' : '/Insight');
  return { saved: true };
}

export async function updatePostAction(type: string, slug: string, formData: FormData): Promise<{ error: string } | { saved: true }> {
  requireAdmin();
  const data = parseForm(formData);
  if (!data.title) return { error: 'title' };
  const version = String(formData.get('version') ?? '');
  if (!Number.isFinite(Date.parse(version))) return { error: 'conflict' };
  if (!await validSeries(data, slug)) return { error: 'series' };

  try {
    const [saved] = await getDb()
      .update(schema.posts)
      .set({ ...data, type, updatedAt: new Date() })
      .where(and(eq(schema.posts.type, type), eq(schema.posts.slug, slug),
        sql`date_trunc('milliseconds', ${schema.posts.updatedAt}) = ${new Date(version).toISOString()}::timestamptz`))
      .returning({ id: schema.posts.id });
    if (!saved) return { error: 'conflict' };
  } catch (error) {
    if (isSeriesConstraint(error)) return { error: 'series' };
    throw error;
  }
  revalidatePath('/blog', 'layout');
  revalidatePath('/sitemap.xml');

  revalidatePath(type === 'blog' ? '/blog' : '/Insight');
  revalidatePath(type === 'blog' ? `/blog/${encodeURIComponent(slug)}` : `/Insight/${encodeURIComponent(slug)}`);
  return { saved: true };
}

export async function deletePostAction(type: string, slug: string): Promise<void> {
  requireAdmin();
  await getDb().delete(schema.posts).where(and(eq(schema.posts.type, type), eq(schema.posts.slug, slug)));
  revalidatePath('/blog', 'layout');
  revalidatePath('/sitemap.xml');
  revalidatePath(type === 'blog' ? '/blog' : '/Insight');
  redirect(`${ADMIN}/posts?type=${type}`);
}

export async function getPostRowForEdit(type: string, slug: string): Promise<PostRow | undefined> {
  const rows = await getDb()
    .select()
    .from(schema.posts)
    .where(and(eq(schema.posts.type, type), eq(schema.posts.slug, slug)))
    .limit(1);
  return rows[0];
}
