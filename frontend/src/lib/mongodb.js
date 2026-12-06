import { MongoClient } from 'mongodb';

const DB_NAME = process.env.MONGODB_DB || 'nyayaconnect';

let cachedPromise = globalThis.__nyayaMongoPromise;

/**
 * Returns a connected MongoDB Db instance, reusing the client across hot reloads
 * and serverless invocations.
 */
export async function getDb() {
  const uri = process.env.MONGODB_URI;
  if (!uri) {
    throw new Error('MONGODB_URI environment variable is not set.');
  }

  if (!cachedPromise) {
    const client = new MongoClient(uri);
    cachedPromise = client.connect();
    globalThis.__nyayaMongoPromise = cachedPromise;
  }

  const client = await cachedPromise;
  return client.db(DB_NAME);
}
