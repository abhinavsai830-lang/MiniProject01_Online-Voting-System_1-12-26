# Voting frontend

This React/Vite application uses Supabase Auth for browser sessions and calls
the FastAPI service through `VITE_API_BASE_URL`.

For local development, set `VITE_API_BASE_URL=http://localhost:8000`,
`VITE_SUPABASE_URL`, and `VITE_SUPABASE_PUBLISHABLE_KEY` in the workspace-root
`.env.local`; never put a Supabase secret or service-role key in a `VITE_`
variable. For production, configure Vercel's Root Directory as `frontend` and
set the API URL to a public HTTPS Render URL. A production Vite build rejects
missing, insecure, localhost, or credential-bearing API URLs.

`vercel.json` configures the SPA route fallback and browser security headers.
The authenticated workspace and sign-in dialog are lazy-loaded to keep the
landing-page bundle smaller. Deployment, Supabase redirect, Realtime, and
database migration instructions are in `../docs/deployment.md`.

Run `npm test`, `npm run lint`, and `npm run build` from this directory. The
build requires `VITE_API_BASE_URL`; CI supplies the reserved
`https://api.example.invalid` value for build validation only.
