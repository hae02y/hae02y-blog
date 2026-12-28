'use client';

import { useFormStatus } from 'react-dom';

export default function DeleteButton({ title }: { title: string }) {
  const { pending } = useFormStatus();
  return (
    <button
      type="submit"
      disabled={pending}
      className="text-xs text-red-500 transition hover:text-red-600 disabled:opacity-50"
      onClick={event => {
        if (!window.confirm(`‘${title}’을(를) 삭제할까요? 삭제하면 되돌릴 수 없습니다.`)) event.preventDefault();
      }}
    >
      {pending ? '삭제 중…' : '삭제'}
    </button>
  );
}
