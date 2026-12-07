/**
 * Environment, read once. NEXT_PUBLIC_* values reach the browser: only the Supabase URL
 * and the *publishable* key belong there. The API URL is server-only.
 */
function required(name: string, value: string | undefined): string {
  if (!value) throw new Error(`${name} is not set (see backend/apps/web/.env.example)`);
  return value;
}

export const publicEnv = {
  supabaseUrl: required("NEXT_PUBLIC_SUPABASE_URL", process.env.NEXT_PUBLIC_SUPABASE_URL),
  supabaseKey: required(
    "NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY",
    process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY,
  ),
};
