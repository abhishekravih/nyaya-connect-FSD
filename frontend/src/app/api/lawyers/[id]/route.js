import { NextResponse } from 'next/server';
import { getDb } from '../../../../lib/mongodb';
import { serializeLawyer } from '../../../../lib/lawyerSerializer';
import mockLawyers from '../../../../mocks/lawyers.json';

export const dynamic = 'force-dynamic';

function findMock(id) {
  const found = mockLawyers.find(
    (l) => String(l.lawyer_id) === String(id) || l.bar_council_id === id
  );
  return found ? serializeLawyer(found) : null;
}

export async function GET(_request, { params }) {
  if (!process.env.MONGODB_URI) {
    const mock = findMock(params.id);
    return mock
      ? NextResponse.json(mock)
      : NextResponse.json({ detail: `Lawyer ${params.id} not found` }, { status: 404 });
  }

  try {
    const db = await getDb();
    const numericId = Number(params.id);
    const query = Number.isNaN(numericId)
      ? { bar_council_id: params.id }
      : { lawyer_id: numericId };

    const doc = await db.collection('lawyers').findOne(query);
    if (!doc) {
      return NextResponse.json({ detail: `Lawyer ${params.id} not found` }, { status: 404 });
    }
    return NextResponse.json(serializeLawyer(doc));
  } catch (err) {
    console.error('GET /api/lawyers/[id] error:', err);
    const mock = findMock(params.id);
    return mock
      ? NextResponse.json(mock)
      : NextResponse.json({ detail: 'Failed to fetch lawyer.' }, { status: 500 });
  }
}
