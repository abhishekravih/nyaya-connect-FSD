import { NextResponse } from 'next/server';
import crypto from 'node:crypto';
import { getDb } from '../../../../lib/mongodb';
import {
  verifyPassword,
  signSessionToken,
  SESSION_COOKIE_NAME,
  sessionCookieOptions,
  sanitizePublicUser,
} from '../../../../lib/auth';

export const dynamic = 'force-dynamic';

export async function POST(request) {
  try {
    const body = await request.json();
    const email = String(body.email || '').trim().toLowerCase();
    const password = String(body.password || '');

    if (!email || !password) {
      return NextResponse.json(
        { detail: 'Email and password are required.' },
        { status: 400 }
      );
    }

    const db = await getDb();
    const usersCol = db.collection('users');
    const userDoc = await usersCol.findOne({ email });

    if (!userDoc || !verifyPassword(password, userDoc.password_hash)) {
      return NextResponse.json(
        { detail: 'Incorrect email or password.' },
        { status: 401 }
      );
    }

    const now = new Date().toISOString();
    await usersCol.updateOne({ user_id: userDoc.user_id }, { $set: { last_login_at: now } });

    await db.collection('activities').insertOne({
      activity_id: crypto.randomUUID(),
      user_id: userDoc.user_id,
      email: userDoc.email,
      action: 'LOGIN',
      details: 'Signed in to NyayaConnect',
      metadata: {},
      created_at: now,
    });

    const publicUser = sanitizePublicUser(userDoc);
    const token = signSessionToken(publicUser);
    const response = NextResponse.json({ user: publicUser });
    response.cookies.set(SESSION_COOKIE_NAME, token, sessionCookieOptions());
    return response;
  } catch (err) {
    console.error('POST /api/auth/login error:', err);
    return NextResponse.json(
      { detail: 'Login failed. Check database connection.' },
      { status: 500 }
    );
  }
}
