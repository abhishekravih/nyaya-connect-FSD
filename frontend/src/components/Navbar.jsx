'use client';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { Scale, Menu, X, LogIn, LogOut, User } from 'lucide-react';
import { useState } from 'react';
import { isDemoMarketplace, isRagConfigured } from '../services/apiClient';
import { useAuth } from '../context/AuthContext';

export default function Navbar() {
  const path = usePathname();
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const { user, loading, logout } = useAuth();
  const links = [
    ['Home', '/'],
    ['Ask AI', '/chat'],
    ['Lawyers', '/marketplace'],
    ['My Cases', '/dashboard'],
  ];

  async function handleLogout() {
    await logout();
    setOpen(false);
    router.push('/');
  }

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
        <div className="hidden items-center gap-3 sm:flex">
          {!loading &&
            (user ? (
              <>
                <Link
                  href="/dashboard"
                  className="inline-flex items-center gap-2 rounded-full border border-border bg-surface px-3.5 py-2 text-xs font-medium text-peach hover:border-orange/40"
                >
                  <User size={14} />
                  {user.full_name.split(' ')[0]}
                </Link>
                <button
                  type="button"
                  onClick={handleLogout}
                  aria-label="Sign out"
                  className="inline-flex items-center gap-1.5 rounded-full border border-border px-3.5 py-2 text-xs text-text-muted transition hover:border-orange/40 hover:text-text-primary"
                >
                  <LogOut size={14} />
                  Sign out
                </button>
              </>
            ) : (
              <Link
                href="/login"
                className="inline-flex items-center gap-1.5 rounded-full border border-border px-4 py-2 text-sm text-text-primary transition hover:border-orange/50"
              >
                <LogIn size={15} />
                Sign In
              </Link>
            ))}
          <Link
            href="/marketplace"
            className="rounded-full bg-orange px-5 py-2.5 text-sm font-semibold text-background transition hover:bg-orange-hover"
          >
            Find a Lawyer
          </Link>
        </div>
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
          <div className="mt-2 border-t border-border pt-3">
            {user ? (
              <div className="flex items-center justify-between py-2">
                <span className="text-sm font-medium text-peach">{user.full_name}</span>
                <button
                  type="button"
                  onClick={handleLogout}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-border px-3 py-1.5 text-xs text-text-muted"
                >
                  <LogOut size={14} />
                  Sign out
                </button>
              </div>
            ) : (
              <Link
                href="/login"
                onClick={() => setOpen(false)}
                className="inline-flex items-center gap-2 py-2 text-sm font-semibold text-peach"
              >
                <LogIn size={15} />
                Sign In / Create Account
              </Link>
            )}
          </div>
        </div>
      )}
    </header>
  );
}
