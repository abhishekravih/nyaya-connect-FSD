import fs from 'node:fs';
import path from 'node:path';

const STORE_PATH = path.join(process.cwd(), '.nyayaconnect-local.json');

function readStore() {
  try {
    if (!fs.existsSync(STORE_PATH)) {
      return { users: [], bookings: [], activities: [] };
    }
    const data = JSON.parse(fs.readFileSync(STORE_PATH, 'utf8'));
    return {
      users: Array.isArray(data.users) ? data.users : [],
      bookings: Array.isArray(data.bookings) ? data.bookings : [],
      activities: Array.isArray(data.activities) ? data.activities : [],
    };
  } catch {
    return { users: [], bookings: [], activities: [] };
  }
}

function writeStore(store) {
  fs.writeFileSync(STORE_PATH, JSON.stringify(store, null, 2), 'utf8');
}

export const localStore = {
  findUserByEmail(email) {
    return readStore().users.find((u) => u.email === email) || null;
  },
  findUserById(userId) {
    return readStore().users.find((u) => u.user_id === userId) || null;
  },
  insertUser(userDoc) {
    const store = readStore();
    store.users.push(userDoc);
    writeStore(store);
  },
  updateUserLastLogin(userId, now) {
    const store = readStore();
    const u = store.users.find((x) => x.user_id === userId);
    if (u) {
      u.last_login_at = now;
      writeStore(store);
    }
  },
  insertActivity(actDoc) {
    const store = readStore();
    store.activities.unshift(actDoc);
    writeStore(store);
  },
  listActivities(userId) {
    return readStore()
      .activities.filter((a) => a.user_id === userId)
      .slice(0, 50);
  },
  listBookings(userId) {
    return readStore()
      .bookings.filter((b) => b.user_id === userId)
      .sort((a, b) => String(b.created_at).localeCompare(String(a.created_at)))
      .slice(0, 50);
  },
  insertBooking(record) {
    const store = readStore();
    store.bookings.unshift(record);
    writeStore(store);
  },
  updateBookingMilestone(bookingId, userId, stage, status) {
    const store = readStore();
    const booking = store.bookings.find(
      (b) =>
        String(b.booking_id) === String(bookingId) &&
        (!userId || b.user_id === userId || b.user_id === null)
    );
    if (!booking) return { error: 'not_found' };
    const idx = Number(stage);
    const milestones = Array.isArray(booking.milestones) ? [...booking.milestones] : [];
    const targetIdx = idx >= 0 && idx < milestones.length ? idx : idx - 1;
    if (targetIdx < 0 || targetIdx >= milestones.length) return { error: 'invalid_stage' };

    milestones[targetIdx] = { ...milestones[targetIdx], status };
    if (status === 'Completed' && targetIdx + 1 < milestones.length) {
      if (milestones[targetIdx + 1].status === 'Locked') {
        milestones[targetIdx + 1] = { ...milestones[targetIdx + 1], status: 'In Progress' };
      }
    }
    const allDone = milestones.every((m) => m.status === 'Completed');
    booking.milestones = milestones;
    booking.status = allDone ? 'completed' : 'pending';
    writeStore(store);
    return { booking, targetIdx };
  },
};
