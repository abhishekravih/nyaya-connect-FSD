'use client';
import { Suspense, useEffect, useState } from 'react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { motion } from 'framer-motion';
import {
  ArrowUpRight,
  CheckCircle2,
  Phone,
  Mail,
  FolderOpen,
  History,
  LogIn,
} from 'lucide-react';
import { useBooking } from '../../context/BookingContext';
import { useAuth } from '../../context/AuthContext';
import { updateMilestone } from '../../services/apiClient';
import MilestoneStepper from '../../components/MilestoneStepper';

const colors = { Civil: '#3B6CF0', Consumer: '#14B8A6', Criminal: '#E11D48' };

export default function DashboardPage() {
  return (
    <Suspense
      fallback={
        <main className="page-shell min-h-screen px-4 pb-20 pt-28 sm:px-8">
          <div className="mx-auto h-72 max-w-6xl animate-pulse rounded-2xl bg-surface" />
        </main>
      }
    >
      <DashboardContent />
    </Suspense>
  );
}

function DashboardContent() {
  const { bookings, setBookings, ready } = useBooking();
  const { user, loading: authLoading } = useAuth();
  const params = useSearchParams();
  const [tab, setTab] = useState('All');
  const [toast, setToast] = useState('');
  const [activities, setActivities] = useState([]);
  const [loadingActivities, setLoadingActivities] = useState(false);

  useEffect(() => {
    if (params.get('booked')) setToast('Booking confirmed. Your first milestone is ready.');
  }, [params]);

  useEffect(() => {
    if (!user) {
      setActivities([]);
      return;
    }
    let active = true;
    setLoadingActivities(true);
    fetch('/api/activities', { cache: 'no-store' })
      .then((res) => (res.ok ? res.json() : { activities: [] }))
      .then((data) => {
        if (active) setActivities(Array.isArray(data?.activities) ? data.activities : []);
      })
      .catch(() => {
        if (active) setActivities([]);
      })
      .finally(() => {
        if (active) setLoadingActivities(false);
      });
    return () => {
      active = false;
    };
  }, [user, bookings.length]);

  async function complete(b, index) {
    const next = b.milestones.map((m, i) =>
      i === index ? { ...m, status: 'Completed' } : i === index + 1 ? { ...m, status: 'In Progress' } : m
    );
    try {
      if (user) {
        const res = await fetch(`/api/bookings/${b.booking_id}/milestones/${index}`, {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ status: 'Completed' }),
        });
        if (!res.ok) {
          const err = await res.json().catch(() => ({}));
          throw new Error(err?.detail || 'Could not update milestone.');
        }
      } else {
        await updateMilestone(b.booking_id, index, 'Completed');
      }

      setBookings((list) =>
        list.map((x) =>
          x.booking_id === b.booking_id
            ? {
                ...x,
                milestones: next,
                status: next.every((m) => m.status === 'Completed') ? 'completed' : 'pending',
              }
            : x
        )
      );
      setToast(`${b.milestones[index].name} marked complete.`);
    } catch (e) {
      setToast(e.message);
    }
  }

  const shown = bookings.filter(
    (b) =>
      tab === 'All' ||
      (tab === 'Active'
        ? !((b.milestones || []).length > 0 && (b.milestones || []).every((m) => m.status === 'Completed'))
        : b.status === 'completed')
  );

  return (
    <main className="page-shell min-h-screen px-4 pb-20 pt-28 sm:px-8">
      <div className="mx-auto max-w-6xl">
        <header className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="text-sm uppercase tracking-[.18em] text-orange">
              {user ? `${user.full_name} · Client dashboard` : 'Client dashboard'}
            </p>
            <h1 className="mt-2 font-serif text-4xl">Your cases, in view.</h1>
            <p className="mt-2 text-sm text-text-muted">
              Track each milestone, fee schedule, and your saved activity history.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            {!authLoading && !user && (
              <Link
                href="/login?next=/dashboard"
                className="inline-flex items-center gap-2 rounded-full border border-orange/40 bg-orange/10 px-4 py-2.5 text-sm font-medium text-peach"
              >
                <LogIn size={16} />
                Sign in to sync activity
              </Link>
            )}
            <Link
              href="/marketplace"
              className="inline-flex items-center gap-2 rounded-full bg-orange px-4 py-2.5 text-sm font-semibold text-background"
            >
              Find a lawyer
              <ArrowUpRight size={16} />
            </Link>
          </div>
        </header>

        {toast && (
          <motion.div
            initial={{ opacity: 0, y: -5 }}
            animate={{ opacity: 1, y: 0 }}
            role="status"
            className="mt-5 flex items-center gap-2 rounded-xl border border-emerald-500/20 bg-emerald-500/10 p-3 text-sm text-emerald-200"
          >
            <CheckCircle2 size={17} />
            {toast}
            <button aria-label="Dismiss message" onClick={() => setToast('')} className="ml-auto">
              ×
            </button>
          </motion.div>
        )}

        <div className="mt-7 flex gap-2">
          {['All', 'Active', 'Completed'].map((x) => (
            <button
              key={x}
              onClick={() => setTab(x)}
              className={`rounded-full border px-4 py-2 text-sm ${
                tab === x ? 'border-orange/50 bg-orange/10 text-peach' : 'border-border text-text-muted'
              }`}
            >
              {x}
            </button>
          ))}
        </div>

        {!ready ? (
          <div className="mt-6 h-64 animate-pulse rounded-2xl bg-surface" />
        ) : shown.length === 0 ? (
          <div className="mt-8 rounded-3xl border border-dashed border-border px-5 py-16 text-center">
            <div className="mx-auto grid h-14 w-14 place-items-center rounded-2xl bg-orange/10 text-orange">
              <FolderOpen />
            </div>
            <h2 className="mt-4 font-serif text-2xl">No bookings here yet</h2>
            <p className="mt-2 text-sm text-text-muted">
              Browse verified lawyers and book a consultation to start tracking your case.
            </p>
            <Link
              href="/marketplace"
              className="mt-5 inline-flex items-center gap-2 rounded-full bg-orange px-5 py-3 text-sm font-semibold text-background"
            >
              Explore lawyers
              <ArrowUpRight size={16} />
            </Link>
          </div>
        ) : (
          <div className="mt-6 space-y-6">
            {shown.map((b) => (
              <BookingCard key={b.booking_id} booking={b} onComplete={complete} />
            ))}
          </div>
        )}

        <section className="mt-12 rounded-3xl border border-border bg-surface p-5 sm:p-7">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <History size={18} className="text-orange" />
              <h2 className="font-serif text-2xl">Recent Activity</h2>
            </div>
            {user && (
              <span className="text-xs text-text-muted">
                Saved to MongoDB for {user.email}
              </span>
            )}
          </div>

          {!user ? (
            <p className="mt-4 text-sm text-text-muted">
              <Link href="/login?next=/dashboard" className="font-semibold text-peach hover:underline">
                Sign in or create an account
              </Link>{' '}
              to record and view your legal questions, bookings, and milestone updates across devices.
            </p>
          ) : loadingActivities ? (
            <div className="mt-4 h-24 animate-pulse rounded-2xl bg-black/20" />
          ) : activities.length === 0 ? (
            <p className="mt-4 text-sm text-text-muted">No recorded activity yet.</p>
          ) : (
            <ul className="mt-4 divide-y divide-border">
              {activities.slice(0, 15).map((act) => (
                <li key={act.activity_id} className="flex flex-wrap items-center justify-between gap-2 py-3 text-sm">
                  <div className="min-w-0">
                    <span className="mr-2 inline-block rounded-full border border-orange/30 bg-orange/10 px-2 py-0.5 text-[11px] font-medium text-peach">
                      {act.action}
                    </span>
                    <span className="text-text-primary">{act.details}</span>
                  </div>
                  <time className="text-xs text-text-muted">
                    {new Date(act.created_at).toLocaleString('en-IN')}
                  </time>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </main>
  );
}

function BookingCard({ booking: b, onComplete }) {
  const [done, setDone] = useState(0);
  const total = b.total_fee || b.lawyer?.total_case_estimate || b.consultation_fee || 0;
  const amountPaid = (b.milestones || [])
    .filter((m) => m.status === 'Completed')
    .reduce((n, m) => n + (m.amount || 0), 0);
  const progress = total ? Math.round((amountPaid / total) * 100) : 0;
  const color = colors[b.category || b.lawyer?.category] || '#FF6B1A';

  useEffect(() => {
    const start = done;
    const diff = amountPaid - start;
    const begin = performance.now();
    let raf;
    const tick = (now) => {
      const p = Math.min(1, (now - begin) / 500);
      setDone(Math.round(start + diff * p));
      if (p < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [amountPaid]);

  return (
    <motion.article
      initial={{ opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      className="overflow-hidden rounded-3xl border border-border bg-surface p-4 sm:p-6"
    >
      <div className="grid gap-5 md:grid-cols-[1fr_auto]">
        <div className="min-w-0">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <span className="text-xs uppercase tracking-widest text-orange">{b.booking_id}</span>
              <h2 className="mt-1 font-serif text-2xl">{b.lawyer_name || b.lawyer?.full_name}</h2>
              <p className="mt-1 text-sm text-text-muted">
                {b.category || b.lawyer?.category} · {b.lawyer?.city || 'Verified lawyer'}
              </p>
            </div>
            <div className="flex gap-2">
              <a
                aria-label="Call lawyer"
                href={`tel:${b.lawyer?.phone || ''}`}
                className="rounded-xl border border-border p-2.5 text-peach hover:border-orange/50"
              >
                <Phone size={17} />
              </a>
              <a
                aria-label="Email lawyer"
                href={`mailto:${b.lawyer?.email || ''}`}
                className="rounded-xl border border-border p-2.5 text-peach hover:border-orange/50"
              >
                <Mail size={17} />
              </a>
            </div>
          </div>
          {b.issue_summary && (
            <p className="mt-4 line-clamp-2 break-words text-sm leading-6 text-text-muted">
              {b.issue_summary}
            </p>
          )}
          <MilestoneStepper booking={b} onComplete={(i) => onComplete(b, i)} />
        </div>
        <div className="flex items-center gap-4 rounded-2xl border border-border bg-black/20 p-4 md:w-52 md:flex-col md:justify-center">
          <div
            className="relative grid h-24 w-24 shrink-0 place-items-center rounded-full"
            style={{ background: `conic-gradient(${color} ${progress}%, #ffffff18 0)` }}
          >
            <div className="grid h-[76px] w-[76px] place-items-center rounded-full bg-surface text-center">
              <span className="font-semibold">{progress}%</span>
              <span className="text-[10px] text-text-muted">paid</span>
            </div>
          </div>
          <div className="min-w-0 text-sm md:text-center">
            <p className="text-xs text-text-muted">Total fee</p>
            <p className="font-semibold">₹{total.toLocaleString('en-IN')}</p>
            <p className="mt-2 text-emerald-300">Paid ₹{done.toLocaleString('en-IN')}</p>
            <p className="text-text-muted">
              Remaining ₹{Math.max(0, total - amountPaid).toLocaleString('en-IN')}
            </p>
          </div>
        </div>
      </div>
    </motion.article>
  );
}
