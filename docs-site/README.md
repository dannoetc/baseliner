# docs-site

Static documentation site for `docs.baselinerops.com`, built with MkDocs Material.

## Source of truth

- MkDocs config: `mkdocs.yml` (repo root)
- Content: `docs/`
- End-user onboarding docs: `docs/user/`

## Local build (without Docker)

```bash
pip install mkdocs-material
mkdocs serve
```

Default URL: `http://127.0.0.1:8000`

## Docker image

This repo ships `docs-site/Dockerfile`:

1. Build docs with MkDocs (`mkdocs build --strict`)
2. Serve static output with nginx on port `8080`

The compose service name is `baseliner-docs-site`.
