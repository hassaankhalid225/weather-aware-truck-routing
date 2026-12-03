# Deploying

The app needs no API keys and no database. Pick one of the options below.

## Current deployment: Vercel

Live at **https://weather-aware-truck-routing-neon.vercel.app**

[`vercel.json`](vercel.json) defines two Vercel services:

- `web`: the Vite build of `frontend/`, served as static files.
- `api`: the Django WSGI app in `backend/`.

`/api/*` is routed to Django and everything else to the React app.

To redeploy from your machine:

```bash
npm i -g vercel
vercel login
vercel link --project weather-aware-truck-routing
vercel deploy --prod
```

Environment variables (Project → Settings → Environment Variables, Production):

| Name | Value |
| --- | --- |
| `DJANGO_SECRET_KEY` | any long random string |
| `DJANGO_DEBUG` | `false` |

`*.vercel.app` hosts are allowed automatically.

To deploy on every push instead: in the Vercel dashboard, open the project, go to
**Settings → Git**, connect the GitHub repo `weather-aware-truck-routing`, and set the
production branch to `main`.

## Render (one Docker service)

[`render.yaml`](render.yaml) is a Blueprint. It builds the [`Dockerfile`](Dockerfile), which
builds the React app and serves it plus the API from one gunicorn process.

1. Go to https://dashboard.render.com and sign in with GitHub.
2. Click **New +** → **Blueprint**.
3. Pick the repo **weather-aware-truck-routing** and click **Connect**.
4. Render reads `render.yaml` and shows one web service, `weather-aware-truck-routing`, on
   the Free plan. Click **Apply**.
5. Wait for the build (about 3–5 minutes). The health check is `/api/health`.
6. Open the URL Render shows, for example `https://weather-aware-truck-routing.onrender.com`.

`DJANGO_SECRET_KEY` is generated automatically. `DJANGO_ALLOWED_HOSTS=.onrender.com` and
`DJANGO_DEBUG=false` are set by the Blueprint.

Free Render services sleep after about 15 minutes idle, so the first request after a sleep
takes up to a minute.

## Any Docker host

```bash
docker build -t weather-routing .
docker run -p 8000:8000 \
  -e DJANGO_SECRET_KEY=change-me \
  -e DJANGO_ALLOWED_HOSTS=your.domain.com \
  weather-routing
```

The container listens on `$PORT` (default 8000) and runs one gunicorn worker with 8 threads.
Requests mostly wait on third-party APIs, and a single process lets every request share the
in-memory weather cache.
