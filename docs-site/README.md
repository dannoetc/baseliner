# docs-site

Static documentation site for `docs.baselinerops.com`, built from the repo-root MkDocs project.

## Source of truth

- MkDocs config: `mkdocs.yml` (repo root)
- Content: `docs/`
- Customer onboarding docs: `docs/user/`
- Screen and modal reference docs: `docs/reference/`
- Workflow screenshots: `docs/assets/screenshots/`

## Local build (without Docker)

```bash
pip install mkdocs-material
mkdocs serve --strict
```

Default URL: `http://127.0.0.1:8000`

## Validation

Use strict mode before publishing or cutting a release:

```bash
mkdocs build --strict
```

If screenshots have changed, refresh the image assets before rebuilding the site.

## Docker image

This repo ships `docs-site/Dockerfile`:

1. Build docs with MkDocs (`mkdocs build --strict`)
2. Serve static output with nginx on port `8080`

The compose service name is `baseliner-docs-site`.

`docs-site/` is a delivery wrapper only. Do not duplicate documentation content there; update `mkdocs.yml` and `docs/` instead.

## Publishing checklist

1. Update `docs/` and `mkdocs.yml`.
2. Run `mkdocs build --strict`.
3. Rebuild the `docs-site` image if deployment packaging changed.
4. Verify that route additions, screenshots, and modal references are reflected in the published nav.
