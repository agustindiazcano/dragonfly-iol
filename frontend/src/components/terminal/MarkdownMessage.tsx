'use client';

import React, { memo } from 'react';
import ReactMarkdown, { type Components } from 'react-markdown';
import remarkGfm from 'remark-gfm';

// Contenido del modelo = no confiable. Sin rehype-raw: el HTML embebido se muestra como texto inerte.
const REMARK_PLUGINS = [remarkGfm];
const SAFE_URL = /^(https?:|mailto:)/i;

function safeUrl(url: string): string {
  return SAFE_URL.test(url.trim()) ? url : '';
}

const COMPONENTS: Components = {
  a({ href, children }) {
    if (!href || !SAFE_URL.test(href)) return <span>{children}</span>;
    return (
      <a href={href} target="_blank" rel="noopener noreferrer" className="underline underline-offset-2 text-[#c2afff] break-words">
        {children}
      </a>
    );
  },
  // Nunca se cargan imágenes remotas: se muestra el texto alternativo y el enlace como texto.
  img({ src, alt }) {
    const label = alt ? `${alt} ` : '';
    return <span className="text-[#9baac1]">{`[imagen bloqueada] ${label}${typeof src === 'string' ? `(${src})` : ''}`}</span>;
  },
  h1: ({ children }) => <h3 className="mt-3 mb-1.5 text-[15px] font-semibold first:mt-0">{children}</h3>,
  h2: ({ children }) => <h4 className="mt-3 mb-1.5 text-[14px] font-semibold first:mt-0">{children}</h4>,
  h3: ({ children }) => <h5 className="mt-2.5 mb-1 text-[13px] font-semibold first:mt-0">{children}</h5>,
  h4: ({ children }) => <h6 className="mt-2.5 mb-1 text-[13px] font-semibold first:mt-0">{children}</h6>,
  h5: ({ children }) => <h6 className="mt-2 mb-1 text-[13px] font-semibold">{children}</h6>,
  h6: ({ children }) => <h6 className="mt-2 mb-1 text-[13px] font-medium text-[#9baac1]">{children}</h6>,
  p: ({ children }) => <p className="m-0 mb-2 last:mb-0 break-words whitespace-pre-line">{children}</p>,
  strong: ({ children }) => <strong className="font-semibold text-white">{children}</strong>,
  ul: ({ children }) => <ul className="m-0 mb-2 last:mb-0 pl-5 list-disc space-y-0.5">{children}</ul>,
  ol: ({ children }) => <ol className="m-0 mb-2 last:mb-0 pl-5 list-decimal space-y-0.5">{children}</ol>,
  li: ({ children, className }) => (
    <li className={`break-words ${className?.includes('task-list-item') ? 'list-none -ml-4' : ''}`}>{children}</li>
  ),
  input: ({ checked }) => <input type="checkbox" checked={Boolean(checked)} disabled readOnly className="mr-1.5 align-middle" />,
  blockquote: ({ children }) => (
    <blockquote className="m-0 mb-2 last:mb-0 border-l-2 border-[#b8a0ff]/50 pl-3 text-white/80">{children}</blockquote>
  ),
  hr: () => <hr className="my-2 border-0 border-t border-white/15" />,
  pre: ({ children }) => (
    <pre className="m-0 mb-2 last:mb-0 overflow-x-auto rounded-[8px] border border-white/10 bg-black/40 p-2.5 text-[12px] leading-[1.5] font-mono whitespace-pre">
      {children}
    </pre>
  ),
  code: ({ children, className }) =>
    className ? (
      <code className={`${className} font-mono`}>{children}</code>
    ) : (
      <code className="rounded-[4px] bg-white/10 px-1 py-px font-mono text-[12px] break-words">{children}</code>
    ),
  table: ({ children }) => (
    <div className="mb-2 last:mb-0 max-w-full overflow-x-auto" tabIndex={0} role="region" aria-label="Tabla desplazable">
      <table className="border-collapse text-[12px] tabular-nums">{children}</table>
    </div>
  ),
  th: ({ children, style }) => (
    <th style={style} className="border border-white/15 bg-white/[0.07] px-2 py-1 text-left font-semibold whitespace-nowrap">{children}</th>
  ),
  td: ({ children, style }) => (
    <td style={style} className="border border-white/10 px-2 py-1 align-top">{children}</td>
  ),
};

function MarkdownMessageBase({ content }: { content: string }) {
  return (
    <div className="min-w-0 break-words [&_td:not([style])]:text-left">
      <ReactMarkdown remarkPlugins={REMARK_PLUGINS} components={COMPONENTS} urlTransform={safeUrl} skipHtml={false}>
        {content}
      </ReactMarkdown>
    </div>
  );
}

export const MarkdownMessage = memo(MarkdownMessageBase);
