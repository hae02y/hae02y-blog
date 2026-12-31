'use client';

import { useDeferredValue, useEffect, useRef, useState } from 'react';
import { useFormState } from 'react-dom';
import { ArrowLeft, Check, Eye, Feather, Minimize2, PanelRight, Pencil, Sparkles, Trash2 } from 'lucide-react';
import Link from 'next/link';
import type { PostRow, SeriesRow } from '@/db/schema';
import { usePostDraft } from './usePostDraft';
import { MarkdownRenderer } from '@/lib/markdown-renderer';
import ImageUploadField from './ImageUploadField';
import StudioEditor from './StudioEditor';
import '../../../app/blog/[slug]/brunch.css';
import './studio.css';

interface PostFormProps {
  action: (formData: FormData) => Promise<{ error: string } | { saved: true }>;
  type: 'blog' | 'essay';
  defaults?: Partial<PostRow>;
  submitLabel: string;
  isNew?: boolean;
  series?: SeriesRow[];
  error?: string;
}

export default function PostForm(props: PostFormProps) {
  const storageKey = `post-draft-v1:${props.type}:${props.defaults?.id ?? 'new'}`;
  return <Editor key={storageKey} {...props} storageKey={storageKey} />;
}

function Editor({ action, type, defaults, submitLabel, isNew, series = [], error, storageKey }: PostFormProps & { storageKey: string }) {
  const d = defaults ?? {};
  const version = d.updatedAt?.toISOString() ?? '';
  const draft = usePostDraft(storageKey, version);
  return <Workspace key={draft.restored ? 'draft' : 'initial'} {...{ action, type, d, submitLabel, isNew, series, error, draft, version }} />;
}

function Workspace({ action, type, d, submitLabel, isNew, series = [], error, draft, version }: PostFormProps & {
  d: Partial<PostRow>; draft: ReturnType<typeof usePostDraft>; version: string;
}) {
  const values = draft.restored;
  const dialog = useRef<HTMLDialogElement>(null);
  const preview = useRef<HTMLElement>(null);
  const titleField = useRef<HTMLTextAreaElement>(null);
  const tagsField = useRef<HTMLInputElement>(null);
  const [title, setTitle] = useState(values?.title ?? d.title ?? '');
  const [content, setContent] = useState(values?.content ?? d.content ?? '');
  const rendered = useDeferredValue(content);
  const [tags, setTags] = useState(() => (values?.tags ?? d.tags?.join(',') ?? '').split(',').map(t => t.trim()).filter(Boolean));
  const [pending, setPending] = useState('');
  const [mode, setMode] = useState<'split' | 'focus' | 'preview'>('split');
  const [notice, setNotice] = useState('');
  const [description, setDescription] = useState(values?.description ?? d.description ?? '');
  const [saved, setSaved] = useState(false);
  const [celebration, setCelebration] = useState(0);
  const highWater = useRef(Math.floor(content.length / 500));
  useEffect(() => {
    const viewport = window.visualViewport;
    if (!viewport) return;
    const resize = () => {
      if (viewport.scale === 1) draft.ref.current?.parentElement?.style.setProperty('--writing-height', viewport.height + 'px');
    };
    resize();
    viewport.addEventListener('resize', resize);
    return () => viewport.removeEventListener('resize', resize);
  }, [draft.ref]);

  const chars = content.length;
  const milestone = Math.floor(chars / 500);

  useEffect(() => {
    if (milestone <= highWater.current) return;
    highWater.current = milestone;
    setCelebration(milestone * 500);
  }, [milestone]);

  useEffect(() => {
    if (!saved && !celebration) return;
    const timer = setTimeout(() => { setSaved(false); setCelebration(0); }, 2000);
    return () => clearTimeout(timer);
  }, [saved, celebration]);

  function saveNow() {
    if (draft.save()) setSaved(true);
  }

  function updateTags(list: string[], next = '') {
    const unique = [...new Set(list.map(t => t.trim()).filter(Boolean))];
    setTags(unique);
    setPending(next);
    if (tagsField.current) tagsField.current.value = [...new Set([...unique, next.trim()].filter(Boolean))].join(',');
    draft.save();
  }

  useEffect(() => {
    const el = titleField.current;
    if (!el) return;
    function resize() {
      if (!el) return;
      el.style.height = 'auto';
      el.style.height = el.scrollHeight + 'px';
    }
    resize();
    const observer = new ResizeObserver(() => {
      if (el.clientWidth) resize();
    });
    observer.observe(el.parentElement!);
    return () => observer.disconnect();
  }, [title, mode]);

  useEffect(() => {
    const keyboard = (e: KeyboardEvent) => {
      if (e.isComposing || draft.candidate) return;
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 's') {
        e.preventDefault();
        if (!saving) saveNow();
      }
      if (e.key === 'Escape' && !draft.ref.current?.querySelector('dialog[open]')) setMode('split');
    };
    window.addEventListener('keydown', keyboard);
    return () => window.removeEventListener('keydown', keyboard);
  });

  function openSettings() {
    if (!title.trim()) {
      setMode('split');
      setNotice('제목을 입력해 주세요.');
      requestAnimationFrame(() => titleField.current?.focus());
      return;
    }
    if (pending.trim()) updateTags([...tags, pending]);
    dialog.current?.showModal();
  }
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
    const result = await action(data).catch(() => ({ error: 'network' }));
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
    network: '저장 결과를 확인할 수 없습니다. 연결과 로그인 상태, 글 목록을 확인해 주세요.',
    conflict: '다른 곳에서 이미 수정하거나 삭제한 글입니다. 현재 내용을 복사한 뒤 최신 글을 다시 열어 주세요.',
    series: '시리즈를 선택했다면 사용하지 않은 순서(1~1000000)를 입력해 주세요. 시리즈 관리에서 기존 순서를 확인할 수 있습니다.',
    title: '제목을 입력해 주세요.',
  };
  const exit = '/admin/posts/?type=' + type;
  const warning = draft.status.includes('복사');
  return (
    <main className="ink-studio" data-mode={mode}>
      {draft.candidate && (
        <section className="ink-restore">
          <h1>이어서 쓸까요?</h1>
          <p>{draft.candidate.values.title || '제목 없음'}</p>
          <small>이 브라우저에 저장된 임시본 · {new Date(draft.candidate.saved).toLocaleString('ko-KR')}</small>
          {version !== draft.candidate.base && <p>저장된 글이 변경됐습니다. 복구하면 편집창에 임시본이 표시됩니다.</p>}
          <div className="ink-actions">
            <a href={exit}>나가기</a>
            <button type="button" onClick={draft.discard}>임시본 삭제</button>
            <button type="button" className="ink-primary" onClick={draft.restore}>임시본 복구</button>
          </div>
          {warning && <p role="alert">{draft.status}</p>}
        </section>
      )}
      <form ref={draft.ref} action={submit} onChange={event => { if ((event.target as HTMLInputElement).name) draft.save(); }} hidden={!!draft.candidate}
        onSubmit={e => {
          if (!dialog.current?.open || busy || saving || draft.candidate) e.preventDefault();
        }}>
        <input type="hidden" name="type" value={type} />
        <input type="hidden" name="version" value={version} />
        <div className="ink-sheet">
          <div className="ink-head">
            <textarea ref={titleField} rows={1} name="title" aria-label="제목" placeholder="제목을 입력하세요"
              value={title} onChange={e => { setTitle(e.target.value); setNotice(''); }}
              onKeyDown={e => {
                if (e.key !== 'Enter' || e.nativeEvent.isComposing) return;
                e.preventDefault();
                e.currentTarget.form?.querySelector<HTMLInputElement>('.ink-tags input')?.focus();
              }} />
            <div className="ink-rule" />
            <input name="tags" type="hidden" ref={tagsField} value={[...new Set([...tags, pending.trim()].filter(Boolean))].join(',')} />
            <div className="ink-tags">
              {tags.map((tag, i) => <button type="button" key={tag + i} aria-label={tag + ' 태그 삭제'}
                onClick={() => updateTags(tags.filter((_, index) => index !== i), pending)}>{tag}</button>)}
              <input aria-label="태그" placeholder="태그를 입력하세요" value={pending}
                onChange={e => {
                  const parts = e.target.value.split(',');
                  const last = parts.pop() || '';
                  updateTags([...tags, ...parts], last);
                }}
                onBlur={() => { if (pending.trim()) updateTags([...tags, pending]); }}
                onKeyDown={e => {
                  if (e.nativeEvent.isComposing) return;
                  if (e.key === 'Enter' || e.key === ',') {
                    e.preventDefault();
                    if (pending.trim()) updateTags([...tags, pending]);
                    else e.currentTarget.form?.querySelector<HTMLElement>('.cm-content')?.focus();
                  } else if (e.key === 'Backspace' && !pending) updateTags(tags.slice(0, -1));
                }} />
            </div>
          </div>
          <StudioEditor initial={values?.content ?? d.content ?? ''} onBusy={setBodyBusy}
            onEdit={text => { setContent(text); draft.save(); }}
            onScroll={fraction => {
              const pane = preview.current;
              if (pane) pane.scrollTop = fraction * (pane.scrollHeight - pane.clientHeight);
            }} />
          {notice && <div role="alert">{notice}</div>}
          {warning && <div role="alert">{draft.status}</div>}
          <div className="ink-info">
            <span title="본문 글자 수 · 예상 읽기 시간">
              {celebration ? <><Sparkles size={16} />{celebration.toLocaleString('ko-KR')}자 돌파!</> :
                <><Feather size={15} />{chars.toLocaleString('ko-KR')}자{chars > 0 && ' · 약 ' + Math.ceil(chars / 500) + '분'}</>}
            </span>
            <span role="status">{warning ? '' : draft.status || '이 브라우저에 자동 저장'}</span>
            {draft.hasDraft && <button type="button" title="임시본 삭제" aria-label="임시본 삭제" onClick={draft.discard}><Trash2 size={15} /></button>}
            <button type="button" className="ink-focus" title={mode === 'focus' ? '미리보기 열기' : '집중 모드'}
              aria-label={mode === 'focus' ? '미리보기 열기' : '집중 모드'} onClick={() => setMode(mode === 'focus' ? 'split' : 'focus')}>
              {mode === 'focus' ? <PanelRight size={18} /> : <Minimize2 size={18} />}
            </button>
          </div>
        </div>
        <div className="ink-actions ink-bottom">
          <a href={exit}><ArrowLeft size={20} />나가기</a>
          <button className="ink-mobile" type="button" aria-label={mode === 'preview' ? '편집' : '미리보기'}
            onClick={() => setMode(mode === 'preview' ? 'split' : 'preview')}>
            {mode === 'preview' ? <Pencil size={19} /> : <Eye size={20} />}
          </button>
          <button type="button" onClick={saveNow} disabled={saving} title="이 브라우저에 저장 (⌘/Ctrl-S)">{saved ? <><Check size={17} /> 저장됨</> : '임시저장'}</button>
          <button type="button" className="ink-primary" disabled={busy || saving} onClick={openSettings}>{busy ? '업로드 중…' : submitLabel}</button>
        </div>
        <dialog ref={dialog} aria-label="출간 설정" onCancel={e => { if (saving) e.preventDefault(); }}>
          <fieldset disabled={saving}>
            <section>
              <h2>포스트 미리보기</h2>
              <ImageUploadField thumbnail onBusyChange={setHeroBusy} name="heroImage" label="대표 이미지"
                defaultValue={values?.heroImage ?? d.heroImage ?? ''} placeholder="또는 이미지 URL 입력" />
              <h3>{title}</h3>
              <textarea aria-label="한 줄 소개" name="description" rows={4} value={description}
                onChange={e => setDescription(e.target.value)} placeholder="당신의 포스트를 짧게 소개해보세요. 비우면 본문에서 자동으로 채워집니다." />
              <small>{description.length}자</small>
            </section>
            <section>
              <h2>{type === 'blog' ? '기술 글' : '에세이'} 출간 설정</h2>
              <label>URL 설정
                <span className="ink-url"><span>/{type === 'blog' ? 'blog' : 'Insight'}/</span>
                  {isNew ? <input name="slug" defaultValue={values?.slug} placeholder="제목에서 자동 생성" /> : d.slug}
                </span>
              </label>
              <label>날짜<input name="date" type="date" defaultValue={values?.date ?? d.date ?? ''} /></label>
              {type === 'blog' && <>
                <label>저자<input name="authors" placeholder="쉼표로 구분" defaultValue={values?.authors ?? d.authors?.join(', ')} /></label>
                <div className="ink-series">
                  <label>시리즈<select name="seriesSlug" defaultValue={values?.seriesSlug ?? d.seriesSlug ?? ''}>
                    <option value="">시리즈 없음</option>
                    {series.map(item => <option key={item.slug} value={item.slug}>{item.title}</option>)}
                  </select></label>
                  <label>순서<input name="seriesOrder" type="number" min={1} max={1000000} defaultValue={values?.seriesOrder ?? d.seriesOrder ?? ''} /></label>
                </div>
                <Link href="/admin/series/" target="_blank" rel="noopener noreferrer">시리즈 만들기 · 순서 확인 ↗</Link>
                <label><input name="comments" type="checkbox" defaultChecked={values?.comments ?? d.comments ?? true} /> 댓글 사용</label>
              </>}
            </section>
          </fieldset>
          {formError && <div role="alert">{messages[formError] ?? '저장할 수 없습니다. 입력 내용을 확인해 주세요.'}</div>}
          {warning && <div role="alert">{draft.status}</div>}
          <div className="ink-actions">
            <button type="button" disabled={saving} onClick={() => dialog.current?.close()}>취소</button>
            <button type="submit" className="ink-primary" disabled={busy || saving}>{busy ? '이미지 처리 중…' : saving ? '저장 중…' : submitLabel}</button>
          </div>
        </dialog>
      </form>
      <aside ref={preview} aria-label="미리보기">
        <h1>{title}</h1>
        <div className="brunch-content"><MarkdownRenderer content={rendered} /></div>
      </aside>
    </main>
  );
}
