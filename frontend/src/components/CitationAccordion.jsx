'use client';
import { useState } from 'react';
import { ChevronDown, ScrollText } from 'lucide-react';

function formatCitationBadge(articleNumber) {
  const value = String(articleNumber || '').trim();
  if (!value) return 'Legal Provision';
  if (/^\d+[A-Za-z0-9()]*$/.test(value)) {
    return `Article ${value}`;
  }
  return value;
}

export default function CitationAccordion({ articles = [] }) {
  const [open, setOpen] = useState(false);

  return (
    <section className="mt-4 overflow-hidden rounded-xl border border-border bg-black/20">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center justify-between gap-3 p-3 text-left text-sm font-semibold text-peach transition-transform duration-150 active:scale-[0.99] focus-visible:outline focus-visible:outline-2 focus-visible:outline-orange"
      >
        <span className="flex items-center gap-2">
          <ScrollText size={16} />
          Verified Legal Sources ({articles.length})
        </span>
        <ChevronDown
          size={16}
          className={`transition-transform duration-200 ${open ? 'rotate-180' : ''}`}
        />
      </button>
      {open && (
        <div className="max-h-72 space-y-3 overflow-y-auto px-3 pb-3">
          {articles.length ? (
            articles.map((a, i) => {
              const badge = formatCitationBadge(a.article_number);
              const showTitle =
                a.title && a.title !== a.part && a.title !== a.article_number;
              return (
                <article
                  key={`${a.article_number}-${i}`}
                  className="rounded-lg border border-white/10 p-3"
                >
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="rounded-full bg-orange/15 px-2.5 py-1 text-xs font-bold text-peach">
                      {badge}
                    </span>
                    {a.part && (
                      <span className="text-xs text-text-muted">{a.part}</span>
                    )}
                  </div>
                  {showTitle && (
                    <h4 className="mt-2 text-sm font-semibold">{a.title}</h4>
                  )}
                  {a.excerpt && (
                    <p className="mt-1 break-words text-sm leading-6 text-text-muted">
                      {a.excerpt}
                    </p>
                  )}
                </article>
              );
            })
          ) : (
            <p className="p-2 text-sm text-text-muted">
              No citations were matched for this response.
            </p>
          )}
        </div>
      )}
    </section>
  );
}
