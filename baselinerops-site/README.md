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

## Runtime configuration

`VITE_LEAD_FORM_ENDPOINT` (optional)

- If set, lead form submissions are posted as JSON with `POST`.
- If unset, the form stays functional and shows a clear non-configured capture state.

Example `.env`:

```bash
VITE_LEAD_FORM_ENDPOINT=https://api.example.com/leads
```

## Deployment notes

- Serve `dist/` from the dedicated `baselinerops.com` host.
- `Documentation` links target `https://docs.baselinerops.com`.
