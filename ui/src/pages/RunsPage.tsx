import { Navigate } from 'react-router-dom'

export default function RunsPage() {
  return <Navigate to="/logs?tab=runs" replace />
}
