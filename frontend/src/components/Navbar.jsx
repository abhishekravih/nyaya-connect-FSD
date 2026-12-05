'use client';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { Scale, Menu, X } from 'lucide-react';
import { useState } from 'react';
import { isDemoMarketplace, isRagConfigured } from '../services/apiClient';

export default function Navbar() {
  const path = usePathname();
  const [open, setOpen] = useState(false);
  const links = [
    ['Home', '/'],
    ['Ask AI', '/chat'],
    ['Lawyers', '/marketplace'],
    ['My Cases', '/dashboard'],
  ];

  return (
    <header className="fixed inset-x-0 top-0 z-50 border-b border-white/[.07] bg-background/75 backdrop-blur-xl">
      <nav className="mx-auto flex h-[72px] max-w-7xl items-center justify-between px-5 sm:px-8">
        <div className="flex items-center gap-3">
          <Link href="/" className="flex items-center gap-2 font-serif text-xl font-semibold">
            <span className="grid h-9 w-9 place-items-center rounded-xl bg-orange/15 text-orange">
              <Scale size={19} />
            </span>
            Nyaya<span className="text-peach">Connect</span>
          </Link>
          {isDemoMarketplace && (
            <span
              title="Marketplace directory and bookings use local demo data; AI chatbot uses live RAG when configured."
              className="hidden rounded-full border border-amber-500/30 bg-amber-500/10 px-2.5 py-0.5 text-[11px] font-medium text-amber-200 sm:inline-flex"
            >
              {isRagConfigured ? 'Demo mode · Live RAG' : 'Demo mode'}
            </span>
          )}
        </div>
        <div className="hidden items-center gap-8 md:flex">
          {links.map(([name, url]) => (
            <Link
              key={url}
              href={url}
              className={`text-sm transition ${
                path === url ? 'text-orange' : 'text-text-muted hover:text-text-primary'
              }`}
            >
              {name}
            </Link>
          ))}
        </div>
        <Link
          href="/marketplace"
          className="hidden rounded-full bg-orange px-5 py-2.5 text-sm font-semibold text-background transition hover:bg-orange-hover sm:inline-flex"
        >
          Find a Lawyer
        </Link>
        <button
          type="button"
          onClick={() => setOpen(!open)}
          className="text-text-primary md:hidden"
          aria-label="Toggle menu"
        >
          {open ? <X /> : <Menu />}
        </button>
      </nav>
      {open && (
        <div className="border-t border-border bg-surface px-5 py-4 md:hidden">
          {links.map(([name, url]) => (
            <Link
              key={url}
              onClick={() => setOpen(false)}
              href={url}
              className="block py-3 text-text-muted"
            >
              {name}
            </Link>
          ))}
        </div>
      )}
    </header>
  );
}
