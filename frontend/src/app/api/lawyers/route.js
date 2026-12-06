import { NextResponse } from 'next/server';
import { getDb } from '../../../lib/mongodb';
import { serializeLawyer } from '../../../lib/lawyerSerializer';
import mockLawyers from '../../../mocks/lawyers.json';

export const dynamic = 'force-dynamic';

function filterAndSortMocks({ category, city, language, maxBudget, sortBy }) {
  let list = mockLawyers.map(serializeLawyer);
  if (category && ['Civil', 'Consumer', 'Criminal'].includes(category)) {
    list = list.filter((l) => l.category === category);
  }
  if (city && city.trim()) {
    const q = city.trim().toLowerCase();
    list = list.filter((l) => String(l.city || '').toLowerCase().includes(q));
  }
  if (language && language.trim()) {
    const q = language.trim().toLowerCase();
    list = list.filter((l) => l.languages.some((lang) => lang.toLowerCase().includes(q)));
  }
  if (maxBudget !== null && maxBudget !== '' && !Number.isNaN(Number(maxBudget))) {
    const max = Number(maxBudget);
    list = list.filter((l) => l.total_case_estimate <= max);
  }
  if (sortBy === 'fee_asc') list.sort((a, b) => a.total_case_estimate - b.total_case_estimate);
  else if (sortBy === 'fee_desc') list.sort((a, b) => b.total_case_estimate - a.total_case_estimate);
  else if (sortBy === 'experience_desc') list.sort((a, b) => b.experience_years - a.experience_years);
  else list.sort((a, b) => b.rating - a.rating || a.total_case_estimate - b.total_case_estimate);
  return list;
}

export async function GET(request) {
  const { searchParams } = new URL(request.url);
  const category = searchParams.get('category');
  const city = searchParams.get('city');
  const language = searchParams.get('language');
  const maxBudget = searchParams.get('max_budget');
  const sortBy = searchParams.get('sort_by');

  if (!process.env.MONGODB_URI) {
    return NextResponse.json(filterAndSortMocks({ category, city, language, maxBudget, sortBy }));
  }

  try {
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
    console.error('GET /api/lawyers error, falling back to mocks:', err);
    return NextResponse.json(filterAndSortMocks({ category, city, language, maxBudget, sortBy }));
  }
}
