import { NextResponse } from 'next/server';
import crypto from 'node:crypto';
import { getDb } from '../../../../lib/mongodb';
import { getSessionUser, SESSION_COOKIE_NAME } from '../../../../lib/auth';

export const dynamic = 'force-dynamic';

export async function POST() {
  try {
    const session = getSessionUser();
    if (session) {
      try {
        const db = await getDb();
        await db.collection('activities').insertOne({
          activity_id: crypto.randomUUID(),
          user_id: session.user_id,
          email: session.email,
          action: 'LOGOUT',
          details: 'Signed out',
          metadata: {},
          created_at: new Date().toISOString(),
        });
      } catch {
        // Still clear cookie even if logging fails
      }
    }

    const response = NextResponse.json({ ok: true });
    response.cookies.set(SESSION_COOKIE_NAME, '', {
      httpOnly: true,
      sameSite: 'lax',
      path: '/',
      maxAge: 0,
    });
    return response;
  } catch {
    return NextResponse.json({ ok: true });
  }
}
