import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { MongoClient } from 'mongodb';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const seedPyPath = path.resolve(__dirname, '../../backend/seed_data.py');

function parseLawyersFromSeedPy(filePath) {
  const raw = fs.readFileSync(filePath, 'utf8');
  const start = raw.indexOf('LAWYERS_DATA = [');
  const end = raw.indexOf('\n]', start);
  if (start === -1 || end === -1) {
    throw new Error('Could not locate LAWYERS_DATA in backend/seed_data.py');
  }

  const block = raw.slice(start + 'LAWYERS_DATA = '.length, end + 2);
  const cleaned = block
    .replace(/#.*$/gm, '')
    .replace(/models\.CaseCategory\.(\w+)/g, '"$1"')
    .replace(/Decimal\("([^"]+)"\)/g, '$1')
    .replace(/,\s*([}\]])/g, '$1');

  const items = JSON.parse(cleaned);
  return items.map((item, idx) => ({
    lawyer_id: idx + 1,
    ...item,
    languages_list: item.languages.split(',').map((s) => s.trim()).filter(Boolean),
  }));
}

async function main() {
  const uri = process.env.MONGODB_URI;
  if (!uri) {
    console.error('Error: MONGODB_URI environment variable is required.');
    process.exit(1);
  }

  const dbName = process.env.MONGODB_DB || 'nyayaconnect';
  const lawyers = parseLawyersFromSeedPy(seedPyPath);

  const client = new MongoClient(uri);
  try {
    await client.connect();
    const db = client.db(dbName);
    const col = db.collection('lawyers');

    await col.createIndex({ bar_council_id: 1 }, { unique: true });
    await col.createIndex({ category: 1 });
    await col.createIndex({ city: 1 });
    await col.createIndex({ full_case_estimate: 1 });

    for (const lawyer of lawyers) {
      await col.updateOne(
        { bar_council_id: lawyer.bar_council_id },
        { $set: lawyer },
        { upsert: true }
      );
    }

    const total = await col.countDocuments();
    const civil = await col.countDocuments({ category: 'Civil' });
    const consumer = await col.countDocuments({ category: 'Consumer' });
    const criminal = await col.countDocuments({ category: 'Criminal' });
    const bengaluru = await col.countDocuments({ city: 'Bengaluru' });

    console.log(`Seeded MongoDB (${dbName}.lawyers):`);
    console.log(`  Total:     ${total}`);
    console.log(`  Civil:     ${civil}`);
    console.log(`  Consumer:  ${consumer}`);
    console.log(`  Criminal:  ${criminal}`);
    console.log(`  Bengaluru: ${bengaluru}`);
  } finally {
    await client.close();
  }
}

main().catch((err) => {
  console.error('MongoDB seed failed:', err);
  process.exit(1);
});
