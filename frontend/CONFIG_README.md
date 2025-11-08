Copy config.example.json to config.json in this folder to allow the frontend to automatically
connect to Supabase with values from your workspace.

Example:
  cd frontend
  copy config.example.json config.json

Notes:
- The root .gitignore already excludes frontend/config.json so local credentials won't be committed.
- Use a public anon key for the browser. Do NOT use a service-role key in client-side code.
- For production, prefer Supabase Auth + RLS or a server-side proxy.

File format (JSON):
{
  "SUPABASE_URL": "https://your-project.supabase.co",
  "SUPABASE_KEY": "public-anon-key"
}
