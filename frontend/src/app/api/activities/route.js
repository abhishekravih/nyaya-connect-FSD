import { NextResponse } from 'next/server';
import crypto from 'node:crypto';
import { getDb } from '../../../lib/mongodb';
import { localStore } from '../../../lib/localStore';
import { getSessionUser } from '../../../lib/auth';

export const dynamic = 'force-dynamic';

export async function GET() {
  const session = getSessionUser();
  if (!session) {
    return NextResponse.json({ detail: 'Authentication required' }, { status: 401 });
  }

  if (!process.env.MONGODB_URI) {
    return NextResponse.json({ activities: localStore.listActivities(session.user_id) });
  }

  try {
    const db = await getDb();
    const col = db.collection('activities');
    await col.createIndex({ user_id: 1, created_at: -1 });

    const items = await col
      .find({ user_id: session.user_id }, { projection: { _id: 0 } })
      .sort({ created_at: -1 })
      .limit(50)
      .toArray();

    return NextResponse.json({ activities: items });
  } catch (err) {
    console.error('GET /api/activities error:', err);
    return NextResponse.json({ detail: 'Failed to load activities.' }, { status: 500 });
  }
}

export async function POST(request) {
  const session = getSessionUser();
  if (!session) {
    return NextResponse.json({ recorded: false, reason: 'unauthenticated' });
  }

  if (!process.env.MONGODB_URI) {
    return NextResponse.json({ activities: localStore.listActivities(session.user_id) });
  }

  try {
    const body = await request.json();
    const action = String(body.action || 'ACTIVITY').trim().slice(0, 64);
    const details = String(body.details || '').trim().slice(0, 500);
    const metadata = body.metadata && typeof body.metadata === 'object' ? body.metadata : {};

    const doc = {
      activity_id: crypto.randomUUID(),
      user_id: session.user_id,
      email: session.email,
      action,
      details,
      metadata,
      created_at: new Date().toISOString(),
    };

    if (!process.env.MONGODB_URI) {
      localStore.insertActivity(doc);
      return NextResponse.json({ recorded: true, activity: doc }, { status: 201 });
    }

    const db = await getDb();
    await db.collection('activities').insertOne(doc);
    return NextResponse.json({ recorded: true, activity: doc }, { status: 201 });
  } catch (err) {
    console.error('POST /api/activities error:', err);
    return NextResponse.json({ detail: 'Failed to record activity.' }, { status: 500 });
  }
}
