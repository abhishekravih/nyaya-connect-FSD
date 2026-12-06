import { NextResponse } from 'next/server';
import { getDb } from '../../../../lib/mongodb';
import { localStore } from '../../../../lib/localStore';
import { getSessionUser, sanitizePublicUser } from '../../../../lib/auth';

export const dynamic = 'force-dynamic';

export async function GET() {
  const session = getSessionUser();
  if (!session) {
    return NextResponse.json({ user: null });
  }

  if (!process.env.MONGODB_URI) {
    const localUser = localStore.findUserById(session.user_id);
    return NextResponse.json({ user: sanitizePublicUser(localUser || session) });
  }

  try {
    const db = await getDb();
    const userDoc = await db.collection('users').findOne({ user_id: session.user_id });
    if (!userDoc) {
      return NextResponse.json({ user: null });
    }
    return NextResponse.json({ user: sanitizePublicUser(userDoc) });
  } catch {
    return NextResponse.json({
      user: sanitizePublicUser(session),
    });
  }
}
