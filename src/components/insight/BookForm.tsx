'use client';

import { useState } from 'react';
import type { BookRow } from '@/db/schema';
import { prepareCover, readCover } from '@/lib/book-cover';
import MarkdownEditor from '@/components/admin/MarkdownEditor';
import ImageUploadField from '@/components/admin/ImageUploadField';

interface BookFormProps {
  action: (formData: FormData) => Promise<void>;
  defaults?: Partial<BookRow>;
  submitLabel: string;
}

const labelCls = 'block text-xs font-medium uppercase tracking-[0.15em] text-black/50 dark:text-white/50';
const inputCls =
  'mt-1.5 w-full rounded-xl border border-black/15 bg-white/70 px-3.5 py-2.5 text-sm text-black outline-none transition focus:border-black/40 dark:border-white/15 dark:bg-white/[0.05] dark:text-white dark:focus:border-white/40';

export default function BookForm({ action, defaults, submitLabel }: BookFormProps) {
  const d = defaults ?? {};
  const [title, setTitle] = useState(d.title ?? '');
  const [author, setAuthor] = useState(d.author ?? '');
  const [date, setDate] = useState(d.readDate ?? '');
  const [status, setStatus] = useState(d.status ?? 'finished');
  const [bodyBusy, setBodyBusy] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [lines, setLines] = useState<string[]>([]);

  async function scanCover(file: File) {
    setMessage('표지에서 제목과 저자를 읽고 있어요…');
    let timeout: ReturnType<typeof setTimeout> | undefined;
    try {
      const result = await Promise.race([
        readCover(file),
        new Promise<never>((_, reject) => { timeout = setTimeout(reject, 45000); }),
      ]);
      setTitle(current => current.trim() ? current : result.title);
      setAuthor(current => current.trim() ? current : result.author);
      setLines(result.lines);
      if (!result.lines.length) {
        setMessage('글자를 찾지 못했어요. 제목과 저자를 직접 입력해 주세요.');
      } else if (!result.title) {
        setMessage('제목을 구분하기 어려워요. 아래에서 문구를 선택하거나 직접 입력해 주세요.');
      } else {
        setMessage('표지를 읽었어요. 제목 일부가 빠질 수 있으니 저장 전에 확인해 주세요.');
      }
    } catch {
      setMessage('표지는 업로드했지만 글자를 읽지 못했어요. 직접 입력하거나 다시 올려 주세요.');
    } finally {
      clearTimeout(timeout);
    }
  }

  return (
    <form action={action} onSubmit={event => { if (busy || bodyBusy) event.preventDefault(); }} className="space-y-5">
      <div>
        <ImageUploadField
          name="cover" label="표지 이미지" defaultValue={d.cover ?? ''} placeholder="이미지 URL 또는 사진 업로드"
          prepareFile={prepareCover} onUploaded={scanCover}
          onBusyChange={pending => {
            setBusy(pending);
            if (pending) {
              setLines([]);
              setMessage('');
            }
          }}
        />
        <p role="status" className="mt-2 text-xs leading-relaxed text-black/60 dark:text-white/60">
          {message || (busy ? '표지 업로드 중…' : '사진을 올리면 빈칸에 제목과 저자를 채워요. 업로드한 표지는 공개됩니다.')}
        </p>
        {lines.length > 0 && (
          <details className="mt-2 text-sm">
            <summary className="cursor-pointer">인식한 글자에서 직접 선택</summary>
            {lines.map((line, index) => (
              <div key={index} className="flex items-center gap-3 border-b py-2">
                <span className="min-w-0 flex-1 break-words">{line}</span>
                <button type="button" onClick={() => setTitle(line)}>제목으로</button>
                <button type="button" onClick={() => setAuthor(line)}>저자로</button>
              </div>
            ))}
          </details>
        )}
      </div>
      <div className="grid gap-5 sm:grid-cols-2">
        <div>
          <label htmlFor="title" className={labelCls}>제목 *</label>
          <input id="title" name="title" required value={title} onChange={e => setTitle(e.target.value)} className={inputCls} placeholder="클린 코드" />
        </div>
        <div>
          <label htmlFor="author" className={labelCls}>저자</label>
          <input id="author" name="author" value={author} onChange={e => setAuthor(e.target.value)} className={inputCls} placeholder="로버트 C. 마틴" />
        </div>
      </div>

      <div>
        <label htmlFor="link" className={labelCls}>출처/인증 링크</label>
        <input id="link" name="link" type="url" defaultValue={d.link ?? ''} className={inputCls} placeholder="https://brunch.co.kr/book/…" />
      </div>

      <div className="grid gap-5 sm:grid-cols-3">
        <div>
          <label htmlFor="status" className={labelCls}>상태</label>
          <select id="status" name="status" value={date ? 'finished' : status} onChange={e => setStatus(e.target.value)} className={inputCls}>
            <option value="finished">완독</option>
            <option value="reading" disabled={!!date}>읽는 중</option>
          </select>
        </div>
        <div>
          <label htmlFor="readDate" className={labelCls}>읽은 날짜</label>
          <input id="readDate" name="readDate" type="date" value={date} onChange={e => setDate(e.target.value)} className={inputCls} />
          <p className="mt-1.5 text-xs text-black/60 dark:text-white/60">날짜를 입력하면 완독으로 표시돼요.</p>
        </div>
        <div>
          <label htmlFor="rating" className={labelCls}>별점</label>
          <select id="rating" name="rating" defaultValue={d.rating != null ? String(d.rating) : ''} className={inputCls}>
            <option value="">없음</option>
            <option value="1">★</option>
            <option value="2">★★</option>
            <option value="3">★★★</option>
            <option value="4">★★★★</option>
            <option value="5">★★★★★</option>
          </select>
        </div>
      </div>

      <div>
        <label htmlFor="description" className={labelCls}>한 줄 소개</label>
        <input id="description" name="description" defaultValue={d.description ?? ''} className={inputCls} placeholder="목록/미리보기에 보일 한 줄" />
      </div>

      <div>
        <label className={labelCls}>내 생각 (마크다운)</label>
        <div className="mt-1.5">
          <MarkdownEditor onBusyChange={setBodyBusy} name="content" defaultValue={d.content ?? ''} rows={12} placeholder="이 책을 읽고 느낀 점을 자유롭게… (🖼 이미지 업로드 가능)" />
        </div>
      </div>

      <div className="flex items-center gap-3 pt-2">
        <button type="submit" disabled={busy || bodyBusy} className="rounded-full bg-black px-6 py-2.5 text-sm font-medium text-white transition hover:opacity-85 disabled:opacity-50 dark:bg-white dark:text-black">
          {submitLabel}
        </button>
        <a href="/Insight/books/admin" className="text-sm text-black/50 transition hover:text-black dark:text-white/50 dark:hover:text-white">
          취소
        </a>
      </div>
    </form>
  );
}
