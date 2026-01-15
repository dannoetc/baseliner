import { useQuery } from '@tanstack/react-query'
import { useEffect } from 'react'
import { useParams } from 'react-router-dom'
import { api } from '../lib/api'

export default function DeviceDetailPage() {
  const { deviceId } = useParams()
  const q = useQuery({
    queryKey: ['deviceDebug', deviceId],
    enabled: !!deviceId,
    queryFn: () => api.deviceDebug(deviceId!)
  })

  useEffect(() => {
    if (q.data?.detail !== undefined) {
      console.debug('Device debug detail', q.data.detail)
    }
  }, [q.data?.detail])

  if (q.isLoading) return <div>Loading…</div>
  if (q.isError) return <pre>{JSON.stringify(q.error, null, 2)}</pre>

  const data = q.data
  const healthUnavailable = data?.health === null

  return (
    <div>
      <h2 style={{ marginTop: 0 }}>Device</h2>
      <p style={{ color: '#6b7280', marginTop: 0 }}>
        This page uses <code>GET /api/v1/admin/devices/{deviceId ?? '{id}'}/debug</code>.
      </p>
      {healthUnavailable ? (
        <div
          style={{
            border: '1px solid #f59e0b',
            backgroundColor: '#fffbeb',
            color: '#92400e',
            padding: '12px',
            borderRadius: '8px',
            marginBottom: '16px'
          }}
        >
          <strong>Health data not available on server.</strong> Ensure the device agent is running
          and has performed a heartbeat or run. On the device, run:{' '}
          <code>baseliner-agent health show --state-dir &lt;state-dir&gt;</code> and{' '}
          <code>baseliner-agent run-once --server &lt;server&gt;</code>.
        </div>
      ) : null}

      <h3>Summary</h3>
      <pre style={{ whiteSpace: 'pre-wrap' }}>{JSON.stringify(data.device, null, 2)}</pre>

      <h3>Assignments</h3>
      <pre style={{ whiteSpace: 'pre-wrap' }}>{JSON.stringify(data.assignments, null, 2)}</pre>

      <h3>Effective policy</h3>
      <pre style={{ whiteSpace: 'pre-wrap' }}>{JSON.stringify(data.effective_policy, null, 2)}</pre>

      <h3>Last run</h3>
      <pre style={{ whiteSpace: 'pre-wrap' }}>{JSON.stringify(data.last_run, null, 2)}</pre>

      <h3>Last run items</h3>
      <pre style={{ whiteSpace: 'pre-wrap' }}>{JSON.stringify(data.last_run_items, null, 2)}</pre>
    </div>
  )
}
