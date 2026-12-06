import { NextResponse } from 'next/server';
import { getDb } from '../../../lib/mongodb';

export const dynamic = 'force-dynamic';

export async function GET() {
  try {
    const db = await getDb();
    const bookings = await db
      .collection('bookings')
      .find({})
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
    const body = await request.json();
    const db = await getDb();

    const bookingId = Date.now();
    const totalFee = Number(body.total_fee ?? body.total_agreed_fee ?? 0);
    const m1 = Math.round(totalFee * 0.15);
    const m2 = Math.round(totalFee * 0.25);
    const m3 = Math.round(totalFee * 0.30);
    const m4 = totalFee - m1 - m2 - m3;

    const record = {
      booking_id: bookingId,
      lawyer_id: body.lawyer_id,
      lawyer_name: body.lawyer_name || 'Assigned Advocate',
      client_name: body.client_name || 'Citizen Client',
      client_phone: body.client_phone || '',
      case_category: body.case_category || 'Civil',
      issue_summary: body.issue_summary || body.case_summary || '',
      total_fee: totalFee,
      status: 'pending',
      payment_status: 'Pending',
      milestones: [
        { stage_number: 1, name: 'Initial Assessment & Consultation', percentage: 15, amount: m1, status: 'In Progress' },
        { stage_number: 2, name: 'Document Drafting & Legal Notice', percentage: 25, amount: m2, status: 'Locked' },
        { stage_number: 3, name: 'Case Filing & First Hearing', percentage: 30, amount: m3, status: 'Locked' },
        { stage_number: 4, name: 'Final Arguments & Resolution', percentage: 30, amount: m4, status: 'Locked' },
      ],
      created_at: new Date().toISOString(),
    };

    await db.collection('bookings').insertOne(record);
    return NextResponse.json(record, { status: 201 });
  } catch (err) {
    console.error('POST /api/bookings error:', err);
    return NextResponse.json({ detail: 'Failed to create booking.' }, { status: 500 });
  }
}
