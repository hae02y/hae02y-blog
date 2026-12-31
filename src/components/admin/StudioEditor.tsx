'use client';

import { useEffect, useRef, useState } from 'react';
import { defaultKeymap, history, historyKeymap } from '@codemirror/commands';
import { markdown, markdownKeymap, markdownLanguage } from '@codemirror/lang-markdown';
import { HighlightStyle, syntaxHighlighting } from '@codemirror/language';
import { EditorState } from '@codemirror/state';
import { EditorView, keymap, placeholder } from '@codemirror/view';
import { tags } from '@lezer/highlight';
import { Bold, Code, CodeXml, ImagePlus, Italic, Link2, List, Quote, Strikethrough } from 'lucide-react';
import { prepareArticleImage } from '@/lib/article-image';

const styles = HighlightStyle.define([
  { tag: tags.heading, color: 'var(--accent)', fontWeight: '700' },
  { tag: tags.strong, fontWeight: 'bold' },
  { tag: tags.emphasis, fontStyle: 'italic' },
  { tag: tags.strikethrough, textDecoration: 'line-through' },
  { tag: [tags.monospace, tags.processingInstruction], color: 'var(--syntax)' },
  { tag: [tags.url, tags.link, tags.quote], color: 'var(--accent)' },
]);

function replace(view: EditorView, from: number, to: number, insert: string, start = insert.length, length = 0) {
  view.dispatch({
    changes: { from, to, insert },
    selection: { anchor: from + start, head: from + start + length },
    scrollIntoView: true, userEvent: 'input',
  });
  view.focus();
  return true;
}

function format(view: EditorView, mark: string) {
  const { doc, selection } = view.state;
  const { from, to } = selection.main;
  const text = doc.sliceString(from, to);
  if (mark.endsWith(' ')) {
    const start = doc.lineAt(from).from;
    const end = doc.lineAt(to > from && doc.lineAt(to).from === to ? to - 1 : to).to;
    const lines = doc.sliceString(start, end).split('\n');
    const remove = lines.every(line => line.startsWith(mark));
    const result = lines.map(line => remove ? line.slice(mark.length) :
      mark.startsWith('#') ? mark + line.replace(/^#{1,6} +/, '') : mark + line).join('\n');
    return replace(view, start, end, result, from === to ? Math.max(0, from - start + result.length - (end - start)) : 0,
      from === to ? 0 : result.length);
  }
  if (mark === '~~~') {
    const prefix = (doc.lineAt(from).from === from ? '' : '\n') + '```\n';
    return replace(view, from, to, prefix + text + '\n```\n', prefix.length, text.length);
  }
  if (from >= mark.length && doc.sliceString(from - mark.length, from) === mark && doc.sliceString(to, to + mark.length) === mark) {
    return replace(view, from - mark.length, to + mark.length, text, 0, text.length);
  }
  return replace(view, from, to, mark + text + mark, mark.length, text.length);
}

const tools = [
  ['**', '굵게', Bold, 'Mod-b'], ['*', '기울임', Italic, 'Mod-i'], ['~~', '취소선', Strikethrough, 'Mod-Shift-x'],
  ['> ', '인용', Quote, ''], ['link', '링크', Link2, 'Mod-k'], ['image', '이미지', ImagePlus, ''],
  ['~~~', '코드 블록', Code, 'Mod-Alt-c'], ['- ', '목록', List, ''], ['`', '인라인 코드', CodeXml, 'Mod-e'],
] as const;

interface Props {
  initial: string;
  onEdit: (value: string) => void;
  onBusy: (busy: boolean) => void;
  onScroll: (fraction: number) => void;
}

export default function StudioEditor(props: Props) {
  const host = useRef<HTMLDivElement>(null);
  const view = useRef<EditorView>();
  const file = useRef<HTMLInputElement>(null);
  const field = useRef<HTMLTextAreaElement>(null);
  const [error, setError] = useState('');
  const latest = useRef(props);
  latest.current = props;
  const uploadPos = useRef<number | null>(null);
  const linkDialog = useRef<HTMLDialogElement>(null);
  const address = useRef<HTMLInputElement>(null);

  function command(editor: EditorView, mark: string) {
    if (mark === 'image') file.current?.click();
    else if (mark === 'link') linkDialog.current?.showModal();
    else return format(editor, mark);
    return true;
  }

  function addLink() {
    const editor = view.current;
    const url = address.current?.value.trim();
    if (!editor || !url) return;
    const { from, to } = editor.state.selection.main;
    const label = editor.state.sliceDoc(from, to) || '링크 텍스트';
    linkDialog.current?.close();
    replace(editor, from, to, '[' + label + '](<' + url.replace(/>/g, '%3E') + '>)', 1, label.length);
  }

  async function upload(files: FileList | null) {
    const editor = view.current;
    if (!files?.length || !editor || uploadPos.current !== null) return;
    uploadPos.current = editor.state.selection.main.head;
    latest.current.onBusy(true);
    setError('');
    try {
      for (const item of Array.from(files)) {
        const body = new FormData();
        body.append('file', await prepareArticleImage(item));
        const res = await fetch('/api/admin/upload', { method: 'POST', body });
        const result = await res.json().catch(() => null);
        if (!res.ok || !result?.url) throw new Error(result?.error || '이미지 업로드에 실패했습니다.');
        const pos: number = uploadPos.current;
        const insert = '\n![' + item.name.replace(/[\[\]]/g, '') + '](' + result.url + ')\n';
        editor.dispatch({ changes: { from: pos, insert }, userEvent: 'input' });
        uploadPos.current = pos + insert.length;
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : '이미지 업로드에 실패했습니다.');
    } finally {
      uploadPos.current = null;
      latest.current.onBusy(false);
      if (file.current) file.current.value = '';
    }
  }

  useEffect(() => {
    const editor = new EditorView({
      parent: host.current!,
      doc: latest.current.initial,
      extensions: [
        history(), EditorState.tabSize.of(2), EditorView.lineWrapping, markdown({ base: markdownLanguage, addKeymap: false }),
        syntaxHighlighting(styles), placeholder('당신의 이야기를 적어보세요...'),
        EditorView.contentAttributes.of({ 'aria-label': '본문 (마크다운)', spellcheck: 'false' }),
        keymap.of([
          ...tools.flatMap(([mark, , , key]) => key ? [{ key, run: (v: EditorView) => command(v, mark) }] : []),
          ...markdownKeymap, ...historyKeymap, ...defaultKeymap,
        ]),
        EditorView.updateListener.of(update => {
          if (!update.docChanged || !field.current) return;
          // Keep the upload anchored even when the author continues typing.
          if (uploadPos.current !== null) uploadPos.current = update.changes.mapPos(uploadPos.current, -1);
          field.current.value = update.state.doc.toString();
          latest.current.onEdit(field.current.value);
        }),
        EditorView.domEventHandlers({
          paste(event) {
            if (!event.clipboardData?.files.length) return false;
            void upload(event.clipboardData.files);
            return true;
          },
          drop(event, v) {
            if (!event.dataTransfer?.files.length) return false;
            const pos = v.posAtCoords({ x: event.clientX, y: event.clientY });
            if (pos != null) v.dispatch({ selection: { anchor: pos } });
            void upload(event.dataTransfer.files);
            return true;
          },
          scroll(_, v) {
            const el = v.scrollDOM;
            latest.current.onScroll(el.scrollTop / Math.max(1, el.scrollHeight - el.clientHeight));
          },
        }),
      ],
    });
    view.current = editor;
    return () => editor.destroy();
  }, []);

  return <>
    <div className="ink-tools" role="group" aria-label="마크다운 서식">
      {[1, 2, 3, 4].map(level => (
        <button key={level} type="button" title={'제목 ' + level} aria-label={'제목 ' + level}
          onClick={() => view.current && format(view.current, '#'.repeat(level) + ' ')}>H<small>{level}</small></button>
      ))}
      {tools.map(([mark, label, Icon, key]) => (
        <button key={mark} type="button" title={label + (key ? ' (' + key.replace('Mod', '⌘/Ctrl') + ')' : '')} aria-label={label}
          onClick={() => view.current && command(view.current, mark)}>
          <Icon size={20} strokeWidth={2.4} />
        </button>
      ))}
    </div>
    <dialog ref={linkDialog} className="ink-link" aria-label="링크 삽입"
      onClose={() => { if (address.current) address.current.value = ''; view.current?.focus(); }}>
      <label>링크 주소
        <input ref={address} inputMode="url" placeholder="https://" onKeyDown={event => {
          if (event.key === 'Enter' && !event.nativeEvent.isComposing) {
            event.preventDefault();
            addLink();
          }
        }} />
      </label>
      <div className="ink-actions">
        <button type="button" onClick={() => linkDialog.current?.close()}>취소</button>
        <button type="button" className="ink-primary" onClick={addLink}>삽입</button>
      </div>
    </dialog>
    <input hidden type="file" ref={file} multiple accept="image/*" onChange={e => upload(e.target.files)} />
    <textarea hidden ref={field} name="content" defaultValue={props.initial} />
    {error && <div role="alert">{error}</div>}
    <div className="ink-body" ref={host} />
  </>;
}
