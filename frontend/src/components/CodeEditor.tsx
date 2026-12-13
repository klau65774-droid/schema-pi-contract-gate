import { useMemo, useRef } from 'react';
import type { RedactionSpan } from '../types/api';

interface CodeEditorProps {
  value: string;
  onChange: (next: string) => void;
  ariaLabel: string;
  mode: 'json' | 'forensic';
  highlightSpans?: RedactionSpan[];
  minLines?: number;
}

function tokenizeJson(text: string): Array<{ type: string; text: string }> {
  const tokens: Array<{ type: string; text: string }> = [];
  const regex =
    /("(?:\\u[a-fA-F0-9]{4}|\\[^u]|[^\\"])*"(\s*:)?|\b(?:true|false|null)\b|-?\d+(?:\.\d*)?(?:[eE][+-]?\d+)?)/g;
  let lastIndex = 0;
  let match: RegExpExecArray | null;
  while ((match = regex.exec(text)) !== null) {
    if (match.index > lastIndex) {
      tokens.push({ type: 'plain', text: text.slice(lastIndex, match.index) });
    }
    const raw = match[0];
    let type = 'num';
    if (raw.startsWith('"')) {
      type = raw.endsWith(':') ? 'key' : 'str';
    } else if (raw === 'true' || raw === 'false' || raw === 'null') {
      type = 'lit';
    }
    tokens.push({ type, text: raw });
    lastIndex = regex.lastIndex;
  }
  if (lastIndex < text.length) {
    tokens.push({ type: 'plain', text: text.slice(lastIndex) });
  }
  return tokens;
}

function segmentForensic(
  text: string,
  spans: RedactionSpan[],
): Array<{ hit: boolean; text: string }> {
  if (!spans.length) return [{ hit: false, text }];
  const sorted = [...spans].sort((a, b) => a.start - b.start);
  const parts: Array<{ hit: boolean; text: string }> = [];
  let cursor = 0;
  for (const sp of sorted) {
    const s = Math.max(cursor, Math.min(sp.start, text.length));
    const e = Math.max(s, Math.min(sp.end, text.length));
    if (s > cursor) parts.push({ hit: false, text: text.slice(cursor, s) });
    if (e > s) parts.push({ hit: true, text: text.slice(s, e) });
    cursor = e;
  }
  if (cursor < text.length) parts.push({ hit: false, text: text.slice(cursor) });
  return parts;
}

export function CodeEditor({
  value,
  onChange,
  ariaLabel,
  mode,
  highlightSpans = [],
  minLines = 12,
}: CodeEditorProps) {
  const preRef = useRef<HTMLPreElement | null>(null);
  const gutterRef = useRef<HTMLDivElement | null>(null);

  const lineCount = useMemo(() => {
    const actual = value ? value.split('\n').length : 1;
    return Math.max(actual, minLines);
  }, [value, minLines]);

  const jsonTokens = useMemo(
    () => (mode === 'json' ? tokenizeJson(value) : []),
    [mode, value],
  );

  const forensicParts = useMemo(
    () => (mode === 'forensic' ? segmentForensic(value, highlightSpans) : []),
    [mode, value, highlightSpans],
  );

  const syncScroll = (e: React.UIEvent<HTMLTextAreaElement>) => {
    const top = e.currentTarget.scrollTop;
    const left = e.currentTarget.scrollLeft;
    if (preRef.current) {
      preRef.current.scrollTop = top;
      preRef.current.scrollLeft = left;
    }
    if (gutterRef.current) {
      gutterRef.current.scrollTop = top;
    }
  };

  return (
    <div className="editorial-editor">
      <div className="editor-gutter" ref={gutterRef} aria-hidden="true">
        {Array.from({ length: lineCount }, (_, idx) => (
          <span key={idx} className="gutter-line">
            {String(idx + 1).padStart(2, '0')}
          </span>
        ))}
      </div>
      <div className="editor-surface">
        <pre className="editor-backdrop" ref={preRef} aria-hidden="true">
          {mode === 'json'
            ? jsonTokens.map((tok, i) => (
                <span key={i} className={`tok-${tok.type}`}>
                  {tok.text}
                </span>
              ))
            : forensicParts.map((part, i) =>
                part.hit ? (
                  <mark key={i} className="forensic-hit">
                    {part.text}
                  </mark>
                ) : (
                  <span key={i}>{part.text}</span>
                ),
              )}
          {'\n'}
        </pre>
        <textarea
          aria-label={ariaLabel}
          className="editor-textarea"
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onScroll={syncScroll}
          spellCheck={false}
          wrap={mode === 'forensic' ? 'soft' : 'off'}
        />
      </div>
    </div>
  );
}
