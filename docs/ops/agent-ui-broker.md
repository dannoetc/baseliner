# Agent UI Broker Contract

Local desktop clients talk to the Windows service over a named pipe:

- Pipe: `\\.\pipe\BaselinerAgent.Ui.v1`
- Protocol version: `v1`
- Transport: one JSON request line, one JSON response line

## Compatibility rules

- `v1` is additive-only.
- Existing fields and method names remain stable.
- New clients must ignore unknown fields.
- Service-side errors return `ok=false` with a structured `error` object.

## Request envelope

```json
{
  "request_id": "tray-123",
  "method": "GetSnapshot",
  "params": {}
}
```

## Response envelope

```json
{
  "request_id": "tray-123",
  "ok": true,
  "result": {},
  "error": null
}
```

Error shape:

```json
{
  "request_id": "tray-123",
  "ok": false,
  "result": null,
  "error": {
    "code": "unknown_method",
    "message": "unsupported method 'Foo'"
  }
}
```

## Supported methods

### `Ping`

Returns protocol metadata and the supported method list.

### `GetSnapshot`

Returns the normalized tray/status snapshot built from local state, health, service status, and queue metadata.

### `GetDiagnostics`

Returns local file/path metadata for the service, broker, tray, and run-loop logs.

### `CreateSupportBundle`

Creates a support bundle on the service host and returns:

- `path`
- `file_name`
- `exists`
- `generated_at`

Accepted params:

- `since_hours`
- `max_run_logs`
- `include_queue`
- `out_path`

## Ownership boundary

- Service broker owns service-context operations such as status, diagnostics, and support bundle creation.
- User-session startup registration stays client-local because it is stored in the signed-in user’s `HKCU` hive.
