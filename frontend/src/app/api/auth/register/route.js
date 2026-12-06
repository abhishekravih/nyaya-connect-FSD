import { NextResponse } from 'next/server';
import crypto from 'node:crypto';
import { getDb } from '../../../../lib/mongodb';
import { localStore } from '../../../../lib/localStore';
import {
  hashPassword,
  signSessionToken,
  SESSION_COOKIE_NAME,
  sessionCookieOptions,
  sanitizePublicUser,
} from '../../../../lib/auth';

export const dynamic = 'force-dynamic';

export async function POST(request) {
  try {
    const body = await request.json();
    const fullName = String(body.full_name || '').trim();
    const email = String(body.email || '').trim().toLowerCase();
    const password = String(body.password || '');
    const phone = String(body.phone || '').trim();
    const role = body.role === 'LAWYER' ? 'LAWYER' : 'CLIENT';

    if (fullName.length < 2) {
      return NextResponse.json(
        { detail: 'Full name must be at least 2 characters.' },
        { status: 400 }
      );
    }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
      return NextResponse.json(
        { detail: 'Please enter a valid email address.' },
        { status: 400 }
      );
    }
    if (password.length < 6) {
      return NextResponse.json(
        { detail: 'Password must be at least 6 characters.' },
        { status: 400 }
      );
    }

    const now = new Date().toISOString();
    const userDoc = {
      user_id: crypto.randomUUID(),
      email,
      full_name: fullName,
      phone,
      role,
      password_hash: hashPassword(password),
      created_at: now,
      last_login_at: now,
    };
    const actDoc = {
      activity_id: crypto.randomUUID(),
      user_id: userDoc.user_id,
      email: userDoc.email,
      action: 'ACCOUNT_CREATED',
      details: `Created ${role.toLowerCase()} account for ${fullName}`,
      metadata: { role },
      created_at: now,
    };

    if (!process.env.MONGODB_URI) {
      if (localStore.findUserByEmail(email)) {
        return NextResponse.json(
          { detail: 'An account with this email already exists. Please sign in.' },
          { status: 409 }
        );
      }
      localStore.insertUser(userDoc);
      localStore.insertActivity(actDoc);
    } else {
      const db = await getDb();
      const usersCol = db.collection('users');
      await usersCol.createIndex({ email: 1 }, { unique: true });

      const existing = await usersCol.findOne({ email });
      if (existing) {
        return NextResponse.json(
          { detail: 'An account with this email already exists. Please sign in.' },
          { status: 409 }
        );
      }

      await usersCol.insertOne(userDoc);
      await db.collection('activities').insertOne(actDoc);
    }

    const publicUser = sanitizePublicUser(userDoc);
    const token = signSessionToken(publicUser);
    const response = NextResponse.json({ user: publicUser }, { status: 201 });
    response.cookies.set(SESSION_COOKIE_NAME, token, sessionCookieOptions());
    return response;
  } catch (err) {
    console.error('POST /api/auth/register error:', err);
    return NextResponse.json(
      { detail: 'Failed to create account. Check database connection.' },
      { status: 500 }
    );
  }
}
