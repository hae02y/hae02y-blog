import { useEffect, useRef, useState } from 'react';

const fields = ['title', 'slug', 'description', 'tags', 'date', 'heroImage', 'authors', 'content', 'seriesSlug', 'seriesOrder'] as const;
type Values = Partial<Record<typeof fields[number], string>> & { comments: boolean };
type Draft = { values: Values; saved: number; base: string };

function snapshot(form: HTMLFormElement): Values {
  const data = new FormData(form);
  const values: Values = { comments: data.has('comments') };
  for (const field of fields) {
    const value = data.get(field);
    if (typeof value === 'string') values[field] = value;
  }
  return values;
}

export function usePostDraft(key: string, base: string) {
  const ref = useRef<HTMLFormElement>(null);
  const previous = useRef<string | null>(null);
  const [candidate, setCandidate] = useState<Draft>();
  const [restored, setRestored] = useState<Values>();
  const [status, setStatus] = useState('');
  const unavailable = '임시저장 공간을 사용할 수 없습니다. 나가기 전에 본문을 복사해 주세요.';

  useEffect(() => {
    try {
      const raw = localStorage.getItem(key);
      previous.current = raw;
      if (!raw) return;
      const draft: Draft = JSON.parse(raw);
      if (!Number.isFinite(draft.saved) || typeof draft.values?.comments !== 'boolean' ||
        fields.some(field => field in draft.values && typeof draft.values[field] !== 'string')) throw new Error();
      setCandidate(draft);
    } catch {
      setStatus(unavailable);
    }
  }, [key]);

  function write(next: string | null) {
    try {
      if (localStorage.getItem(key) !== previous.current) {
        setStatus('다른 탭에서 임시본이 변경되어 자동 저장을 멈췄습니다. 현재 본문을 복사해 주세요.');
        return false;
      }
      if (next) localStorage.setItem(key, next);
      else localStorage.removeItem(key);
      previous.current = next;
      return true;
    } catch {
      setStatus(unavailable);
      return false;
    }
  }

  function save() {
    if (!ref.current || candidate) return;
    const saved = Date.now();
    if (write(JSON.stringify({ saved, base, values: snapshot(ref.current) }))) {
      setStatus('이 브라우저에 임시저장됨 · ' + new Date(saved).toLocaleTimeString('ko-KR'));
      return true;
    }
  }

  function discard() {
    if (!window.confirm('이 브라우저에 저장된 임시본을 삭제할까요?')) return;
    if (write(null)) {
      setCandidate(undefined);
      setStatus('임시본을 삭제했습니다.');
    }
  }

  function restore() {
    if (!candidate) return;
    setRestored(candidate.values);
    setCandidate(undefined);
    setStatus('임시본을 불러왔습니다. 내용을 확인한 후 저장해 주세요.');
  }

  return { ref, candidate, restored, hasDraft: !!previous.current, status, save, discard, restore, clear: () => write(null) };
}
