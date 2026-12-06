import { NextResponse } from 'next/server';
import crypto from 'node:crypto';
import { getDb } from '../../../../../../lib/mongodb';
import { localStore } from '../../../../../../lib/localStore';
import { getSessionUser } from '../../../../../../lib/auth';

export const dynamic = 'force-dynamic';

export async function PATCH(request, { params }) {
  try {
    const session = getSessionUser();
    const { id, stage } = params;
    const body = await request.json();
    const status = String(body.status || 'Completed');

    if (!process.env.MONGODB_URI) {
      const res = localStore.updateBookingMilestone(id, session?.user_id, stage, status);
      if (res.error === 'not_found') {
        return NextResponse.json({ detail: 'Booking not found' }, { status: 404 });
      }
      if (res.error === 'invalid_stage') {
        return NextResponse.json({ detail: 'Invalid milestone stage' }, { status: 400 });
      }
      if (session) {
        localStore.insertActivity({
          activity_id: crypto.randomUUID(),
          user_id: session.user_id,
          email: session.email,
          action: 'MILESTONE_UPDATED',
          details: `Marked "${res.booking.milestones[res.targetIdx].name}" as ${status} for ${res.booking.lawyer_name}`,
          metadata: {
            booking_id: res.booking.booking_id,
            milestone_index: res.targetIdx,
            milestone_name: res.booking.milestones[res.targetIdx].name,
            status,
          },
          created_at: new Date().toISOString(),
        });
      }
      return NextResponse.json({
        booking_id: res.booking.booking_id,
        milestones: res.booking.milestones,
        status: res.booking.status,
      });
    }

    const db = await getDb();
    const numericId = Number(id);
    const idFilter = Number.isNaN(numericId)
      ? { booking_id: id }
      : { $or: [{ booking_id: numericId }, { booking_id: id }] };

    const filter = session
      ? { ...idFilter, $or: [{ user_id: session.user_id }, { user_id: null }] }
      : idFilter;

    const booking = await db.collection('bookings').findOne(filter);
    if (!booking) {
      return NextResponse.json({ detail: 'Booking not found' }, { status: 404 });
    }

    const idx = Number(stage);
    const milestones = Array.isArray(booking.milestones) ? [...booking.milestones] : [];
    const targetIdx = idx >= 0 && idx < milestones.length ? idx : idx - 1;
    if (targetIdx < 0 || targetIdx >= milestones.length) {
      return NextResponse.json({ detail: 'Invalid milestone stage' }, { status: 400 });
    }

    milestones[targetIdx] = { ...milestones[targetIdx], status };
    if (status === 'Completed' && targetIdx + 1 < milestones.length) {
      if (milestones[targetIdx + 1].status === 'Locked') {
        milestones[targetIdx + 1] = { ...milestones[targetIdx + 1], status: 'In Progress' };
      }
    }

    const allDone = milestones.every((m) => m.status === 'Completed');
    await db.collection('bookings').updateOne(
      { _id: booking._id },
      { $set: { milestones, status: allDone ? 'completed' : 'pending' } }
    );

    if (session) {
      await db.collection('activities').insertOne({
        activity_id: crypto.randomUUID(),
        user_id: session.user_id,
        email: session.email,
        action: 'MILESTONE_UPDATED',
        details: `Marked "${milestones[targetIdx].name}" as ${status} for ${booking.lawyer_name}`,
        metadata: {
          booking_id: booking.booking_id,
          milestone_index: targetIdx,
          milestone_name: milestones[targetIdx].name,
          status,
        },
        created_at: new Date().toISOString(),
      });
    }

    return NextResponse.json({
      booking_id: booking.booking_id,
      milestones,
      status: allDone ? 'completed' : 'pending',
    });
  } catch (err) {
    console.error('PATCH /api/bookings/[id]/milestones/[stage] error:', err);
    return NextResponse.json({ detail: 'Failed to update milestone.' }, { status: 500 });
  }
}
