'use client';
import { useState } from 'react';
import { useRouter } from 'next/navigation';
import { AnimatePresence, motion } from 'framer-motion';
import { Check, ChevronLeft, ChevronRight, X } from 'lucide-react';
import { createBooking } from '../services/apiClient';
import { useBooking } from '../context/BookingContext';
import { useAuth } from '../context/AuthContext';
import FeeBreakdownCard from './FeeBreakdownCard';

export default function BookingModal({ lawyer, onClose }) {
  const [step, setStep] = useState(1);
  const [issue, setIssue] = useState('');
  const [attach, setAttach] = useState(false);
  const [accepted, setAccepted] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const { chatSummary, setBookings } = useBooking();
  const { user } = useAuth();
  const router = useRouter();

  if (!lawyer) return null;

  async function confirm() {
    setBusy(true);
    setError('');
    const payload = {
      lawyer_id: lawyer.lawyer_id,
      lawyer_name: lawyer.full_name,
      lawyer,
      category: lawyer.category,
      issue_summary: attach ? chatSummary : issue,
      total_fee: lawyer.total_case_estimate,
      created_at: new Date().toISOString(),
      milestones: [
        { name: 'Consultation', percentage: 15, amount: lawyer.stage_fees.consultation, status: 'In Progress' },
        { name: 'Drafting Notice/Petition', percentage: 25, amount: lawyer.stage_fees.drafting, status: 'Locked' },
        { name: 'Filing & First Hearing', percentage: 30, amount: lawyer.stage_fees.filing_first_hearing, status: 'Locked' },
        { name: 'Final Arguments', percentage: 30, amount: lawyer.stage_fees.final_arguments, status: 'Locked' },
      ],
    };

    try {
      let booking;
      if (user) {
        const res = await fetch('/api/bookings', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        });
        if (!res.ok) {
          const data = await res.json().catch(() => ({}));
          throw new Error(data?.detail || 'Could not save booking to your account.');
        }
        booking = await res.json();
      } else {
        booking = await createBooking(payload);
      }

      setBookings((items) => [booking, ...items]);
      onClose();
      router.push('/dashboard?booked=1');
    } catch (e) {
      setError(e.message || 'Could not create booking.');
    } finally {
      setBusy(false);
    }
  }

  const validIssue = attach ? !!chatSummary.trim() : !!issue.trim();

  return (
    <AnimatePresence>
      {lawyer && (
        <motion.div
          className="fixed inset-0 z-[90] flex items-end justify-center bg-black/80 p-0 backdrop-blur-sm sm:items-center sm:p-4"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          onMouseDown={(e) => e.target === e.currentTarget && onClose()}
        >
          <motion.section
            role="dialog"
            aria-modal="true"
            aria-labelledby="booking-title"
            className="max-h-[94vh] w-full max-w-xl overflow-y-auto rounded-t-3xl border border-border bg-surface p-5 sm:rounded-3xl sm:p-7"
            initial={{ y: 30 }}
            animate={{ y: 0 }}
            exit={{ y: 20 }}
          >
            <header className="flex items-start justify-between">
              <div>
                <p className="text-xs uppercase tracking-widest text-orange">Booking · Step {step} of 4</p>
                <h2 id="booking-title" className="mt-2 font-serif text-2xl">
                  {['', 'Your lawyer', 'Tell us about the issue', 'Review the fee plan', 'Confirm booking'][step]}
                </h2>
              </div>
              <button onClick={onClose} aria-label="Close booking" className="rounded-full p-2 hover:bg-white/10">
                <X />
              </button>
            </header>
            <div className="mt-5 h-1.5 overflow-hidden rounded-full bg-white/10">
              <div className="h-full rounded-full bg-orange transition-all" style={{ width: `${step * 25}%` }} />
            </div>
            {step === 1 && (
              <div className="mt-6 rounded-2xl border border-border bg-black/20 p-4">
                <p className="font-semibold">{lawyer.full_name}</p>
                <p className="mt-1 text-sm text-text-muted">
                  {lawyer.category} · {lawyer.city} · {lawyer.experience_years} years&apos; experience
                </p>
                <p className="mt-3 text-sm text-peach">
                  Consultation ₹{lawyer.consultation_fee.toLocaleString('en-IN')} · Case plan ₹{lawyer.total_case_estimate.toLocaleString('en-IN')}
                </p>
              </div>
            )}
            {step === 2 && (
              <div className="mt-6">
                <label className="flex cursor-pointer items-center gap-3 rounded-xl border border-border p-4">
                  <input type="checkbox" checked={attach} onChange={(e) => setAttach(e.target.checked)} className="accent-orange" />
                  Attach my AI chat summary
                </label>
                {attach ? (
                  <div className="mt-3 max-h-40 overflow-auto break-words rounded-xl bg-black/20 p-4 text-sm text-text-muted">
                    {chatSummary || 'No chat summary is available yet. Ask a question in Ask AI first.'}
                  </div>
                ) : (
                  <>
                    <label htmlFor="issue" className="mb-2 mt-4 block text-sm font-medium">
                      Describe the issue
                    </label>
                    <textarea
                      id="issue"
                      value={issue}
                      onChange={(e) => setIssue(e.target.value)}
                      rows={5}
                      maxLength={2500}
                      placeholder="Share a brief summary to help the lawyer prepare…"
                      className="w-full resize-y rounded-xl border border-border bg-black/20 p-3 text-sm leading-6 outline-none focus:border-orange"
                    />
                  </>
                )}
              </div>
            )}
            {step === 3 && (
              <div className="mt-5">
                <FeeBreakdownCard lawyer={lawyer} />
              </div>
            )}
            {step === 4 && (
              <div className="mt-6 rounded-2xl border border-orange/20 bg-orange/5 p-5">
                <p className="font-semibold">Ready to request a consultation with {lawyer.full_name}?</p>
                <p className="mt-2 text-sm text-text-muted">
                  Total case fee: ₹{lawyer.total_case_estimate.toLocaleString('en-IN')}. The first milestone begins in progress after booking.
                </p>
                <label className="mt-5 flex cursor-pointer items-start gap-3 text-sm leading-6">
                  <input type="checkbox" checked={accepted} onChange={(e) => setAccepted(e.target.checked)} className="mt-1 accent-orange" />
                  I understand the fee schedule, no hidden charges.
                </label>
              </div>
            )}
            {error && (
              <p role="alert" className="mt-3 text-sm text-rose-300">
                {error}
              </p>
            )}
            <footer className="mt-6 flex justify-between gap-3">
              <button
                onClick={() => (step === 1 ? onClose() : setStep((s) => s - 1))}
                className="inline-flex items-center gap-1 rounded-xl border border-border px-4 py-3 text-sm"
              >
                <ChevronLeft size={16} />
                {step === 1 ? 'Cancel' : 'Back'}
              </button>
              {step < 4 ? (
                <button
                  disabled={step === 2 && !validIssue}
                  onClick={() => setStep((s) => s + 1)}
                  className="inline-flex items-center gap-2 rounded-xl bg-orange px-5 py-3 text-sm font-semibold text-background disabled:opacity-40"
                >
                  Continue
                  <ChevronRight size={16} />
                </button>
              ) : (
                <button
                  disabled={!accepted || busy}
                  onClick={confirm}
                  className="inline-flex items-center gap-2 rounded-xl bg-orange px-5 py-3 text-sm font-semibold text-background disabled:opacity-40"
                >
                  {busy ? (
                    'Booking…'
                  ) : (
                    <>
                      Confirm booking
                      <Check size={16} />
                    </>
                  )}
                </button>
              )}
            </footer>
          </motion.section>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
