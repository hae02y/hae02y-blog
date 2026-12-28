'use client';

import { useEffect, useRef, useState } from 'react';
import { useFormState } from 'react-dom';
import Link from 'next/link';
import type { PostRow, SeriesRow } from '@/db/schema';
import { usePostDraft } from './usePostDraft';
import MarkdownEditor from './MarkdownEditor';
import ImageUploadField from './ImageUploadField';

interface PostFormProps {
  action: (formData: FormData) => Promise<{ error: string } | { saved: true }>;
  type: 'blog' | 'essay';
  defaults?: Partial<PostRow>;
  submitLabel: string;
  isNew?: boolean;
  series?: SeriesRow[];
  error?: string;
}

const labelCls = 'block text-xs font-medium uppercase tracking-[0.15em] text-black/50 dark:text-white/50';
const inputCls =
  'mt-1.5 w-full rounded-xl border border-black/15 bg-white/70 px-3.5 py-2.5 text-sm text-black outline-none transition focus:border-black/40 dark:border-white/15 dark:bg-white/[0.05] dark:text-white dark:focus:border-white/40';

export default function PostForm(props: PostFormProps) {
  const storageKey = `post-draft-v1:${props.type}:${props.defaults?.id ?? 'new'}`;
  return <Editor key={storageKey} {...props} storageKey={storageKey} />;
}

function Editor({ action, type, defaults, submitLabel, isNew, series = [], error, storageKey }: PostFormProps & { storageKey: string }) {
  const d = defaults ?? {};
  const version = d.updatedAt?.toISOString() ?? '';
  const draft = usePostDraft(storageKey, version);
  const values = draft.restored;
  const [saving, setSaving] = useState(false);
  const [heroBusy, setHeroBusy] = useState(false);
  const [bodyBusy, setBodyBusy] = useState(false);
  const wasBusy = useRef(false);
  const busy = heroBusy || bodyBusy;
  useEffect(() => {
    if (wasBusy.current && !heroBusy) draft.save();
    wasBusy.current = heroBusy;
  }, [heroBusy, draft.save]);

  const [state, submit] = useFormState<{ error?: string }, FormData>(async (_, data) => {
    setSaving(true);
    const result = await action(data);
    if ('error' in result) {
      setSaving(false);
      return result;
    }
    draft.clear();
    window.location.replace(`/admin/posts/?type=${type}`);
    return {};
  }, {});
  const formError = state.error ?? error;
  const messages: Record<string, string> = {
    conflict: '다른 곳에서 이미 수정하거나 삭제한 글입니다. 현재 내용을 복사한 뒤 최신 글을 다시 열어 주세요.',
    series: '시리즈를 선택했다면 사용하지 않은 순서(1~1000000)를 입력해 주세요. 시리즈 관리에서 기존 순서를 확인할 수 있습니다.',
    title: '제목을 입력해 주세요.',
  };
  return (
    <form ref={draft.ref} action={submit} onChange={draft.save}
      onSubmit={event => {
        if (busy || saving || draft.candidate) event.preventDefault();
      }} className="space-y-5">
      {draft.candidate ? (
        <div className="space-y-3 rounded-xl border border-current p-4 text-sm">
          <p>이 브라우저에 임시본이 있습니다. {new Date(draft.candidate.saved).toLocaleString('ko-KR')}</p>
          <p className="break-words font-semibold">{draft.candidate.values.title || '제목 없음'}</p>
          {version !== draft.candidate.base && <p>저장된 글이 변경됐습니다. 임시본을 복구하면 편집창에 최신 글 대신 임시본이 표시됩니다.</p>}
          <button type="button" className="mr-5 font-semibold underline" onClick={draft.restore}>임시본 복구</button>
          <button type="button" className="underline" disabled={saving} onClick={draft.discard}>임시본 삭제</button>
        </div>
      ) : null}
      <div role="status" className="text-xs leading-relaxed">
        {draft.status || '작성 중인 내용은 이 브라우저에만 자동 저장됩니다.'}
        {!draft.candidate && draft.hasDraft && <button type="button" disabled={saving} onClick={draft.discard} className="ml-3 underline">임시본 삭제</button>}
      </div>
      {formError && <p role="alert" className="rounded-lg border border-red-500 p-4 text-sm">{messages[formError]}</p>}
      <fieldset key={values ? 'draft' : 'initial'} disabled={!!draft.candidate || saving} className="min-w-0 space-y-5">
        <input type="hidden" name="type" value={type} />
        <input type="hidden" name="version" value={version} />
        {type === 'blog' && <fieldset className="rounded-xl border border-black/20 bg-[#f5f6ed] p-4 dark:border-white/20 dark:bg-[#20241a]">
          <legend className="px-2 text-sm font-semibold">시리즈</legend>
          <div className="grid gap-4 sm:grid-cols-[1fr_140px]">
            <div><label htmlFor="seriesSlug" className={labelCls}>소속 시리즈</label><select id="seriesSlug" name="seriesSlug" defaultValue={values?.seriesSlug ?? d.seriesSlug ?? ''} className={inputCls}><option value="">시리즈 없음</option>{series.map(item => <option key={item.slug} value={item.slug}>{item.title}</option>)}</select></div>
            <div><label htmlFor="seriesOrder" className={labelCls}>정렬 순서</label><input id="seriesOrder" name="seriesOrder" type="number" min={1} max={1000000} step={1} defaultValue={values?.seriesOrder ?? d.seriesOrder ?? ''} className={inputCls} /></div>
          </div>
          <p className="mt-3 text-xs leading-relaxed text-black/60 dark:text-white/65">작은 순서부터 표시합니다. 중간 삽입을 위해 10, 20처럼 간격을 둘 수 있습니다. 독자에게는 공개된 글 기준으로 1편부터 표시됩니다.</p>
          <Link href="/admin/series/" target="_blank" rel="noopener noreferrer" className="mt-3 inline-block text-xs underline">시리즈 만들기·순서 확인 ↗</Link>
        </fieldset>}

        <div>
          <label htmlFor="title" className={labelCls}>제목 *</label>
          <input id="title" name="title" required defaultValue={values?.title ?? d.title ?? ''} className={inputCls} />
        </div>

        {isNew && (
          <div>
            <label htmlFor="slug" className={labelCls}>슬러그 (URL, 비우면 제목에서 자동)</label>
            <input id="slug" name="slug" defaultValue={values?.slug} className={inputCls} placeholder="my-post" />
          </div>
        )}

        <div>
          <label htmlFor="description" className={labelCls}>한 줄 소개 (비우면 본문에서 자동)</label>
          <input id="description" name="description" defaultValue={values?.description ?? d.description ?? ''} className={inputCls} />
        </div>

        <div className="grid gap-5 sm:grid-cols-2">
          <div>
            <label htmlFor="tags" className={labelCls}>태그 (쉼표로 구분)</label>
            <input id="tags" name="tags" defaultValue={values?.tags ?? (d.tags ?? []).join(', ')} className={inputCls} placeholder="Spring, AWS" />
          </div>
          <div>
            <label htmlFor="date" className={labelCls}>날짜</label>
            <input id="date" name="date" type="date" defaultValue={values?.date ?? d.date ?? ''} className={inputCls} />
          </div>
        </div>

        <div className="grid gap-5 sm:grid-cols-2">
          <ImageUploadField onBusyChange={setHeroBusy} name="heroImage" label="대표 이미지" defaultValue={values?.heroImage ?? d.heroImage ?? ''} placeholder="https://… 또는 파일 업로드" />
          {type === 'blog' && (
            <div>
              <label htmlFor="authors" className={labelCls}>저자 (쉼표로 구분)</label>
              <input id="authors" name="authors" defaultValue={values?.authors ?? (d.authors ?? []).join(', ')} className={inputCls} placeholder="haeyoung" />
            </div>
          )}
        </div>

        {type === 'blog' && (
          <label className="flex items-center gap-2 text-sm text-black/70 dark:text-white/70">
            <input type="checkbox" name="comments" defaultChecked={values?.comments ?? d.comments ?? true} className="h-4 w-4" />
            댓글 사용
          </label>
        )}

        <div>
          <label className={labelCls}>본문 (마크다운)</label>
          <div className="mt-1.5">
            <MarkdownEditor onBusyChange={setBodyBusy} onEdit={draft.save} name="content" defaultValue={values?.content ?? d.content ?? ''} placeholder="내용을 마크다운으로… (🖼 이미지 버튼이나 드래그로 업로드)" />
          </div>
        </div>

        <div className="flex items-center gap-3 pt-2">
          <button type="submit" disabled={busy || saving} className="rounded-full bg-black px-6 py-2.5 text-sm font-medium text-white transition hover:opacity-85 disabled:opacity-50 dark:bg-white dark:text-black">
            {busy ? '이미지 처리 중…' : saving ? '저장 중…' : submitLabel}
          </button>
          <a href={`/admin/posts?type=${type}`} className="text-sm text-black/50 transition hover:text-black dark:text-white/50 dark:hover:text-white">
            취소
          </a>
        </div>
      </fieldset>
    </form>
  );
}
