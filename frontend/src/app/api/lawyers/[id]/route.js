import { NextResponse } from 'next/server';
import { getDb } from '../../../../lib/mongodb';
import { serializeLawyer } from '../../../../lib/lawyerSerializer';

export const dynamic = 'force-dynamic';

export async function GET(_request, { params }) {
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
    return NextResponse.json({ detail: 'Failed to fetch lawyer.' }, { status: 500 });
  }
}
