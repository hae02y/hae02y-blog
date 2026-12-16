'use server';

import { redirect } from 'next/navigation';
import { revalidatePath } from 'next/cache';
import { eq } from 'drizzle-orm';
import { getDb, schema } from '@/db';
import { isAdmin } from '@/lib/books-admin';

export async function saveSeriesAction(formData: FormData): Promise<void> {
  if (!isAdmin()) redirect('/admin/login');
  const slug = String(formData.get('slug') ?? '').trim();
  const title = String(formData.get('title') ?? '').trim();
  const description = String(formData.get('description') ?? '').trim();
  if (!/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(slug) || slug.length > 100 || !title || title.length > 120 || description.length > 600) {
    redirect('/admin/series?error=invalid');
  }
  if (formData.get('existing') === 'true') {
    await getDb().update(schema.series).set({ title, description }).where(eq(schema.series.slug, slug));
  } else {
    const inserted = await getDb().insert(schema.series).values({ slug, title, description }).onConflictDoNothing().returning();
    if (!inserted.length) redirect('/admin/series?error=duplicate');
  }
  revalidatePath('/blog', 'layout');
  revalidatePath('/sitemap.xml');
  redirect('/admin/series?saved=1');
}
