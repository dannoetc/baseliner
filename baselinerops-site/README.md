# baselinerops-site

Standalone marketing website for `baselinerops.com`.

This app is intentionally separate from `ui/` and `control-ui/` so it can be deployed independently as a static site.

## Stack

- Vite
- React
- TypeScript

## Local development

```bash
cd baselinerops-site
npm install
npm run dev
```

Default local URL: `http://localhost:5180`

## Build

```bash
npm run build
npm run preview
```

Output directory: `dist/`

## Generate product screenshots

The landing page product frames are captured from the real Baseliner UI (`/policies`) with deterministic mocked API responses.

1. Make sure the UI is reachable (default expected URL is `http://127.0.0.1:5173`).
2. Install Playwright Chromium once:

```bash
npx playwright install chromium
```

3. Run the capture script:

```bash
npm run capture:shots
```

Optional target URL override:

```bash
BASELINER_UI_CAPTURE_URL=http://127.0.0.1:8080 npm run capture:shots
```

Generated assets:

- `src/assets/product-shot-policies.png`
- `src/assets/product-shot-onboarding.png`
- `src/assets/product-shot-assignments.png`

## Runtime configuration

`VITE_LEAD_FORM_ENDPOINT` (optional)

- If set, lead form submissions are posted as JSON with `POST`.
- If unset, the form defaults to `POST /api/leads` on the same domain.

Example `.env`:

```bash
VITE_LEAD_FORM_ENDPOINT=https://api.example.com/leads
```

## Deployment notes

- Serve `dist/` from the dedicated `baselinerops.com` host.
- `Documentation` links target `https://docs.baselinerops.com`.
