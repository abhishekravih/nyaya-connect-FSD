import { NextResponse } from 'next/server';
import crypto from 'node:crypto';
import { getDb } from '../../../lib/mongodb';
import { localStore } from '../../../lib/localStore';
import { getSessionUser } from '../../../lib/auth';

export const dynamic = 'force-dynamic';

export async function GET() {
  try {
    const session = getSessionUser();
    if (!session) {
      return NextResponse.json([]);
    }

    if (!process.env.MONGODB_URI) {
      return NextResponse.json(localStore.listBookings(session.user_id));
    }

    const db = await getDb();
    const bookings = await db
      .collection('bookings')
      .find({ user_id: session.user_id }, { projection: { _id: 0 } })
      .sort({ created_at: -1 })
      .limit(50)
      .toArray();
    return NextResponse.json(bookings);
  } catch (err) {
    console.error('GET /api/bookings error:', err);
    return NextResponse.json({ detail: 'Failed to load bookings.' }, { status: 500 });
  }
}

export async function POST(request) {
  try {
    const session = getSessionUser();
    const body = await request.json();
    if (!process.env.MONGODB_URI) {
      return NextResponse.json(localStore.listBookings(session.user_id));
    }

    const db = await getDb();

    const bookingId = body.booking_id || Date.now();
    const totalFee = Number(body.total_fee ?? body.total_agreed_fee ?? 0);
    const m1 = Math.round(totalFee * 0.15);
    const m2 = Math.round(totalFee * 0.25);
    const m3 = Math.round(totalFee * 0.30);
    const m4 = totalFee - m1 - m2 - m3;

    const now = new Date().toISOString();
    const record = {
      booking_id: bookingId,
      user_id: session?.user_id || null,
      user_email: session?.email || null,
      lawyer_id: body.lawyer_id,
      lawyer_name: body.lawyer_name || 'Assigned Advocate',
      lawyer: body.lawyer || null,
      client_name: session?.full_name || body.client_name || 'Citizen Client',
      client_phone: body.client_phone || '',
      category: body.category || body.case_category || 'Civil',
      case_category: body.category || body.case_category || 'Civil',
      issue_summary: body.issue_summary || body.case_summary || '',
      total_fee: totalFee,
      status: 'pending',
      payment_status: 'Pending',
      milestones: body.milestones || [
        { stage_number: 1, name: 'Consultation', percentage: 15, amount: m1, status: 'In Progress' },
        { stage_number: 2, name: 'Drafting Notice/Petition', percentage: 25, amount: m2, status: 'Locked' },
        { stage_number: 3, name: 'Filing & First Hearing', percentage: 30, amount: m3, status: 'Locked' },
        { stage_number: 4, name: 'Final Arguments', percentage: 30, amount: m4, status: 'Locked' },
      ],
      created_at: body.created_at || now,
    };

    if (!process.env.MONGODB_URI) {
      localStore.insertBooking({ ...record });
      if (session) {
        localStore.insertActivity({
          activity_id: crypto.randomUUID(),
          user_id: session.user_id,
          email: session.email,
          action: 'BOOKING_CREATED',
          details: `Booked ${record.lawyer_name} (${record.category} Law · ₹${totalFee.toLocaleString('en-IN')})`,
          metadata: {
            booking_id: bookingId,
            lawyer_id: record.lawyer_id,
            lawyer_name: record.lawyer_name,
            category: record.category,
            total_fee: totalFee,
          },
          created_at: now,
        });
      }
      return NextResponse.json(record, { status: 201 });
    }

    await db.collection('bookings').insertOne({ ...record });

    if (session) {
      await db.collection('activities').insertOne({
        activity_id: crypto.randomUUID(),
        user_id: session.user_id,
        email: session.email,
        action: 'BOOKING_CREATED',
        details: `Booked ${record.lawyer_name} (${record.category} Law · ₹${totalFee.toLocaleString('en-IN')})`,
        metadata: {
          booking_id: bookingId,
          lawyer_id: record.lawyer_id,
          lawyer_name: record.lawyer_name,
          category: record.category,
          total_fee: totalFee,
        },
        created_at: now,
      });
    }

    return NextResponse.json(record, { status: 201 });
  } catch (err) {
    console.error('POST /api/bookings error:', err);
    return NextResponse.json({ detail: 'Failed to create booking.' }, { status: 500 });
  }
}
