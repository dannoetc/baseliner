import { useEffect, useMemo, useState } from 'react'
import { DEFAULT_DEVICE_LIMIT, fetchDevicesWithFallback, type ApiError } from '../../lib/api'

type DeviceOption = { value: string; label: string }

let cachedDeviceMap: Record<string, string> | null = null
let devicePromise: Promise<Record<string, string>> | null = null

async function loadDeviceMap(): Promise<Record<string, string>> {
  if (cachedDeviceMap) return cachedDeviceMap
  if (!devicePromise) {
    devicePromise = fetchDevicesWithFallback({ limit: DEFAULT_DEVICE_LIMIT, offset: 0 })
      .then((resp) => {
        const map: Record<string, string> = {}
        ;(resp?.items || []).forEach((device: any) => {
          if (device?.id) {
            map[device.id] = device.hostname || device.device_key || device.id
          }
        })
        cachedDeviceMap = map
        return map
      })
      .catch((err) => {
        const apiErr = err as ApiError
        console.error('Failed to load devices', err, apiErr?.detail)
        return cachedDeviceMap ?? {}
      })
  }
  return devicePromise
}

export function useDeviceMap() {
  const [deviceNameById, setDeviceNameById] = useState<Record<string, string>>(cachedDeviceMap ?? {})

  useEffect(() => {
    let active = true
    if (cachedDeviceMap) {
      setDeviceNameById(cachedDeviceMap)
      return () => {
        active = false
      }
    }
    loadDeviceMap().then((map) => {
      if (active) setDeviceNameById(map)
    })
    return () => {
      active = false
    }
  }, [])

  const deviceOptions = useMemo<DeviceOption[]>(() => {
    return Object.entries(deviceNameById)
      .map(([value, label]) => ({ value, label }))
      .sort((a, b) => a.label.localeCompare(b.label))
  }, [deviceNameById])

  return { deviceNameById, deviceOptions }
}
