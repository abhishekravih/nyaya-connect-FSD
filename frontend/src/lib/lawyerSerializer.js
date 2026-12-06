/**
 * Normalizes a MongoDB lawyer document into the shape expected by the Next.js UI.
 */
export function serializeLawyer(doc) {
  if (!doc) return null;
  const totalEstimate = Number(doc.full_case_estimate ?? doc.total_case_estimate ?? 0);
  const consultation = Math.round(totalEstimate * 0.15);
  const drafting = Math.round(totalEstimate * 0.25);
  const filingFirstHearing = Math.round(totalEstimate * 0.30);
  const finalArguments = totalEstimate - consultation - drafting - filingFirstHearing;

  const languages = Array.isArray(doc.languages)
    ? doc.languages
    : Array.isArray(doc.languages_list)
    ? doc.languages_list
    : String(doc.languages || '')
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean);

  const pastCases =
    Array.isArray(doc.past_cases) && doc.past_cases.length > 0
      ? doc.past_cases
      : [
          `Experienced in ${doc.category} Law matters across ${doc.city}`,
          `${doc.experience_years}+ years of courtroom & advisory practice`,
        ];

  return {
    lawyer_id: doc.lawyer_id ?? String(doc._id),
    full_name: doc.full_name,
    bar_council_id: doc.bar_council_id,
    category: doc.category,
    experience_years: Number(doc.experience_years),
    languages,
    city: doc.city,
    phone: doc.phone,
    email: doc.email,
    consultation_fee: Number(doc.consultation_fee),
    drafting_fee: Number(doc.drafting_fee ?? drafting),
    hearing_fee: Number(doc.hearing_fee ?? filingFirstHearing),
    total_case_estimate: totalEstimate,
    full_case_estimate: totalEstimate,
    rating: Number(doc.rating ?? 4.5),
    past_cases: pastCases,
    stage_fees: doc.stage_fees || {
      consultation,
      drafting,
      filing_first_hearing: filingFirstHearing,
      final_arguments: finalArguments,
    },
  };
}
