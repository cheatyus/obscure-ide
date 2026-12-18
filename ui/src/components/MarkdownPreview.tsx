import { memo, useDeferredValue, useId, useRef, useState } from 'react';
import type { KeyboardEvent, PointerEvent } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { BookOpen, X } from 'lucide-react';
import './markdown-preview.css';

const MIN_WIDTH = 20, MAX_WIDTH = 80, LIMIT = 512_000;
const GFM = [remarkGfm];
const clamp = (n: number) => Math.max(MIN_WIDTH, Math.min(MAX_WIDTH, n));
let sessionWidth = 49;

// Links and images are represented but never load remote content or navigate the host.
const MarkdownBody = memo(function MarkdownBody({ source }: { source: string }) {
  return <ReactMarkdown skipHtml remarkPlugins={GFM} components={{
    a: ({ children, href }) => <span className="md-link" title={href}>{children}</span>,
    img: ({ alt }) => <span className="md-image" title="Imagens externas não são carregadas">▧ {alt || 'Imagem'}</span>
  }}>{source}</ReactMarkdown>;
});

export function MarkdownPreview({ text, close }: { text: string; close: () => void }) {
  const id = useId();
  const container = useRef<HTMLElement>(null);
  const pointer = useRef<number | null>(null);
  const [ratio, setRatio] = useState(sessionWidth);
  const [dragging, setDragging] = useState(false);
  const source = useDeferredValue(text.slice(0, LIMIT));
  const update = (value: number) => { sessionWidth = clamp(value); setRatio(sessionWidth); };
  function drag(e: PointerEvent<HTMLDivElement>) {
    if (pointer.current !== e.pointerId) return;
    const bounds = container.current?.parentElement?.getBoundingClientRect();
    if (bounds && bounds.width) update((bounds.right - e.clientX) * 100 / bounds.width);
  }
  function end(e: PointerEvent<HTMLDivElement>) {
    if (e.pointerId !== pointer.current) return;
    pointer.current = null;
    if (e.currentTarget.hasPointerCapture(e.pointerId)) e.currentTarget.releasePointerCapture(e.pointerId);
    setDragging(false);
  }
  function key(e: KeyboardEvent<HTMLDivElement>) {
    const step = e.shiftKey ? 10 : 3;
    const next = e.key === 'ArrowLeft' ? ratio + step : e.key === 'ArrowRight' ? ratio - step
      : e.key === 'Home' ? MIN_WIDTH : e.key === 'End' ? MAX_WIDTH : null;
    if (next !== null) { e.preventDefault(); update(next); }
  }
  return <>
    <div className={'markdown-divider' + (dragging ? ' is-dragging' : '')} role="separator"
      aria-label="Largura da prévia Markdown" aria-orientation="vertical" aria-controls={id}
      aria-valuemin={MIN_WIDTH} aria-valuemax={MAX_WIDTH} aria-valuenow={Math.round(ratio)}
      aria-valuetext={Math.round(ratio) + '% da área do editor'} tabIndex={0}
      title="Arraste para redimensionar • Setas para ajustar • Clique duplo para restaurar"
      onPointerDown={e => { if (e.button !== 0) return; e.preventDefault(); e.currentTarget.focus();
        pointer.current = e.pointerId; e.currentTarget.setPointerCapture(e.pointerId); setDragging(true); }}
      onPointerMove={drag} onPointerUp={end} onPointerCancel={end}
      onLostPointerCapture={() => { pointer.current = null; setDragging(false); }}
      onDoubleClick={() => update(49)} onKeyDown={key} />
    <aside ref={container} id={id} className="md-preview md-reader" style={{ flex: '0 0 ' + ratio + '%', width: ratio + '%', minWidth: 0 }}
      aria-label="Prévia Markdown">
      <div className="preview-head"><BookOpen size={14}/><span>PRÉVIA MARKDOWN</span>
        <button title="Fechar prévia" aria-label="Fechar prévia" onClick={close}><X size={15}/></button>
      </div>
      <article aria-label="Conteúdo Markdown"><MarkdownBody source={source}/>
        {text.length > LIMIT && <p className="md-limit">Prévia limitada aos primeiros {LIMIT.toLocaleString('pt-BR')} caracteres; o editor mantém o arquivo inteiro.</p>}
      </article>
    </aside>
  </>;
}
