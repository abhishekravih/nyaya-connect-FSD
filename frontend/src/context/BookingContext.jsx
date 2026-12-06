'use client';
import { createContext, useContext, useEffect, useState } from 'react';
import { useAuth } from './AuthContext';

const Context = createContext(null);
const KEY = 'nyayaconnect-bookings-v1';

export function BookingProvider({ children }) {
  const { user, loading: authLoading } = useAuth();
  const [bookings, setBookingsState] = useState([]);
  const [chatSummary, setChatSummary] = useState('');
  const [ready, setReady] = useState(false);

  useEffect(() => {
    if (authLoading) return;
    let active = true;

    async function loadBookings() {
      let localList = [];
      try {
        localList = JSON.parse(localStorage.getItem(KEY) || '[]');
      } catch {
        localList = [];
      }

      if (user) {
        try {
          const res = await fetch('/api/bookings', { cache: 'no-store' });
          if (res.ok) {
            const dbList = await res.json();
            if (active && Array.isArray(dbList)) {
              setBookingsState(dbList);
              setReady(true);
              return;
            }
          }
        } catch {
          // Fall back to local list
        }
      }

      if (active) {
        setBookingsState(localList);
        setReady(true);
      }
    }

    loadBookings();
    return () => {
      active = false;
    };
  }, [user, authLoading]);

  const setBookings = (value) =>
    setBookingsState((previous) => {
      const next = typeof value === 'function' ? value(previous) : value;
      if (typeof window !== 'undefined' && !user) {
        localStorage.setItem(KEY, JSON.stringify(next));
      }
      return next;
    });

  return (
    <Context.Provider value={{ bookings, setBookings, chatSummary, setChatSummary, ready }}>
      {children}
    </Context.Provider>
  );
}

export function useBooking() {
  return useContext(Context);
}
