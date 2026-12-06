'use client';
import { Suspense, useState } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import Link from 'next/link';
import { Lock, Mail, User, Phone, ArrowRight, Scale, LoaderCircle } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';

export default function LoginPage() {
  return (
    <Suspense
      fallback={
        <main className="page-shell min-h-screen px-4 pb-20 pt-28 sm:px-8">
          <div className="mx-auto h-96 max-w-md animate-pulse rounded-3xl bg-surface" />
        </main>
      }
    >
      <LoginContent />
    </Suspense>
  );
}

function LoginContent() {
  const router = useRouter();
  const params = useSearchParams();
  const nextPath = params.get('next') || '/dashboard';
  const initialMode = params.get('mode') === 'register' ? 'register' : 'login';

  const { login, register } = useAuth();
  const [mode, setMode] = useState(initialMode);
  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [phone, setPhone] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function handleSubmit(e) {
    e.preventDefault();
    setError('');
    setBusy(true);
    try {
      if (mode === 'login') {
        await login(email, password);
      } else {
        await register({ full_name: fullName, email, phone, password });
      }
      router.push(nextPath);
    } catch (err) {
      setError(err?.message || 'Something went wrong. Please try again.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="page-shell flex min-h-screen items-center justify-center px-4 pb-20 pt-28 sm:px-8">
      <div className="w-full max-w-md rounded-3xl border border-border bg-surface p-6 sm:p-8">
        <div className="flex items-center gap-2 font-serif text-xl font-semibold">
          <span className="grid h-9 w-9 place-items-center rounded-xl bg-orange/15 text-orange">
            <Scale size={18} />
          </span>
          Nyaya<span className="text-peach">Connect</span>
        </div>

        <h1 className="mt-5 font-serif text-3xl">
          {mode === 'login' ? 'Welcome back' : 'Create your account'}
        </h1>
        <p className="mt-2 text-sm text-text-muted">
          {mode === 'login'
            ? 'Sign in to access your saved cases, AI legal questions, and activity history.'
            : 'Create an account to save your lawyer bookings, milestones, and legal queries.'}
        </p>

        <div className="mt-6 grid grid-cols-2 gap-2 rounded-2xl border border-border bg-black/20 p-1">
          <button
            type="button"
            onClick={() => {
              setMode('login');
              setError('');
            }}
            className={`rounded-xl py-2 text-sm font-medium transition ${
              mode === 'login'
                ? 'bg-orange text-background'
                : 'text-text-muted hover:text-text-primary'
            }`}
          >
            Sign In
          </button>
          <button
            type="button"
            onClick={() => {
              setMode('register');
              setError('');
            }}
            className={`rounded-xl py-2 text-sm font-medium transition ${
              mode === 'register'
                ? 'bg-orange text-background'
                : 'text-text-muted hover:text-text-primary'
            }`}
          >
            Create Account
          </button>
        </div>

        <form onSubmit={handleSubmit} className="mt-6 space-y-4">
          {mode === 'register' && (
            <>
              <label className="block text-sm">
                <span className="mb-1.5 block font-medium">Full name</span>
                <div className="relative">
                  <User
                    size={16}
                    className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-text-muted"
                  />
                  <input
                    type="text"
                    required
                    minLength={2}
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    placeholder="e.g. Rahul Verma"
                    className="w-full rounded-xl border border-border bg-black/20 py-2.5 pl-10 pr-3 text-base outline-none focus:border-orange sm:text-sm"
                  />
                </div>
              </label>

              <label className="block text-sm">
                <span className="mb-1.5 block font-medium">Phone (optional)</span>
                <div className="relative">
                  <Phone
                    size={16}
                    className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-text-muted"
                  />
                  <input
                    type="tel"
                    value={phone}
                    onChange={(e) => setPhone(e.target.value)}
                    placeholder="+91 98765 43210"
                    className="w-full rounded-xl border border-border bg-black/20 py-2.5 pl-10 pr-3 text-base outline-none focus:border-orange sm:text-sm"
                  />
                </div>
              </label>
            </>
          )}

          <label className="block text-sm">
            <span className="mb-1.5 block font-medium">Email address</span>
            <div className="relative">
              <Mail
                size={16}
                className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-text-muted"
              />
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@example.com"
                className="w-full rounded-xl border border-border bg-black/20 py-2.5 pl-10 pr-3 text-base outline-none focus:border-orange sm:text-sm"
              />
            </div>
          </label>

          <label className="block text-sm">
            <span className="mb-1.5 block font-medium">Password</span>
            <div className="relative">
              <Lock
                size={16}
                className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-text-muted"
              />
              <input
                type="password"
                required
                minLength={6}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Minimum 6 characters"
                className="w-full rounded-xl border border-border bg-black/20 py-2.5 pl-10 pr-3 text-base outline-none focus:border-orange sm:text-sm"
              />
            </div>
          </label>

          {error && (
            <p
              role="alert"
              className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-sm text-rose-200"
            >
              {error}
            </p>
          )}

          <button
            type="submit"
            disabled={busy}
            className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-orange px-5 py-3 text-sm font-semibold text-background transition hover:bg-orange-hover disabled:opacity-50"
          >
            {busy ? (
              <>
                <LoaderCircle size={16} className="animate-spin" />
                {mode === 'login' ? 'Signing in…' : 'Creating account…'}
              </>
            ) : (
              <>
                {mode === 'login' ? 'Sign In' : 'Create Account'}
                <ArrowRight size={16} />
              </>
            )}
          </button>
        </form>

        <p className="mt-6 text-center text-xs text-text-muted">
          {mode === 'login' ? (
            <>
              Don&apos;t have an account?{' '}
              <button
                type="button"
                onClick={() => {
                  setMode('register');
                  setError('');
                }}
                className="font-semibold text-peach hover:underline"
              >
                Create one now
              </button>
            </>
          ) : (
            <>
              Already have an account?{' '}
              <button
                type="button"
                onClick={() => {
                  setMode('login');
                  setError('');
                }}
                className="font-semibold text-peach hover:underline"
              >
                Sign in
              </button>
            </>
          )}
        </p>

        <div className="mt-4 text-center">
          <Link href="/marketplace" className="text-xs text-text-muted hover:text-peach">
            Continue browsing lawyers →
          </Link>
        </div>
      </div>
    </main>
  );
}
