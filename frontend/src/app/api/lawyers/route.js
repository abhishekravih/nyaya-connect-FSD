import { NextResponse } from 'next/server';
import { getDb } from '../../../lib/mongodb';
import { serializeLawyer } from '../../../lib/lawyerSerializer';

export const dynamic = 'force-dynamic';

export async function GET(request) {
  try {
    const { searchParams } = new URL(request.url);
    const category = searchParams.get('category');
    const city = searchParams.get('city');
    const language = searchParams.get('language');
    const maxBudget = searchParams.get('max_budget');
    const sortBy = searchParams.get('sort_by');

    const query = {};
    if (category && ['Civil', 'Consumer', 'Criminal'].includes(category)) {
      query.category = category;
    }
    if (city && city.trim()) {
      query.city = { $regex: city.trim(), $options: 'i' };
    }
    if (language && language.trim()) {
      query.languages = { $regex: language.trim(), $options: 'i' };
    }
    if (maxBudget !== null && maxBudget !== '' && !Number.isNaN(Number(maxBudget))) {
      query.full_case_estimate = { $lte: Number(maxBudget) };
    }

    let sort = { rating: -1, full_case_estimate: 1 };
    if (sortBy === 'fee_asc') sort = { full_case_estimate: 1, rating: -1 };
    else if (sortBy === 'fee_desc') sort = { full_case_estimate: -1, rating: -1 };
    else if (sortBy === 'experience_desc') sort = { experience_years: -1, rating: -1 };

    const db = await getDb();
    const docs = await db.collection('lawyers').find(query).sort(sort).limit(100).toArray();

    return NextResponse.json(docs.map(serializeLawyer));
  } catch (err) {
    console.error('GET /api/lawyers error:', err);
    return NextResponse.json(
      { detail: 'Failed to load lawyers from MongoDB.' },
      { status: 500 }
    );
  }
}
