import { useState } from 'react'
import { Modal, Stack, Button, Group, Textarea } from '@mantine/core'
import ScriptLibrarySelect from '../scriptLibrary/ScriptLibrarySelect'

type Props = {
    opened: boolean
    onClose: () => void
    onSubmit: (scriptId: string, params: Record<string, any>) => Promise<void>
    title?: string
    confirmLabel?: string
    deviceCount?: number
}

export default function RunLibraryScriptModal({
    opened,
    onClose,
    onSubmit,
    title = 'Run Library Script',
    confirmLabel = 'Run',
    deviceCount,
}: Props) {
    const [scriptId, setScriptId] = useState<string | null>(null)
    const [paramsJson, setParamsJson] = useState('{}')
    const [paramsError, setParamsError] = useState<string | null>(null)
    const [isSubmitting, setIsSubmitting] = useState(false)

    const handleSubmit = async () => {
        if (!scriptId) {
            setParamsError('Please select a script')
            return
        }

        let params: Record<string, any> = {}
        try {
            params = JSON.parse(paramsJson)
            if (typeof params !== 'object' || Array.isArray(params)) {
                setParamsError('Params must be a JSON object')
                return
            }
            setParamsError(null)
        } catch {
            setParamsError('Invalid JSON')
            return
        }

        setIsSubmitting(true)
        try {
            await onSubmit(scriptId, params)
            onClose()
            setScriptId(null)
            setParamsJson('{}')
        } catch (err: any) {
            setParamsError(err?.message || String(err))
        } finally {
            setIsSubmitting(false)
        }
    }

    const handleClose = () => {
        if (!isSubmitting) {
            onClose()
            setScriptId(null)
            setParamsJson('{}')
            setParamsError(null)
        }
    }

    return (
        <Modal opened={opened} onClose={handleClose} title={title} centered>
            <Stack>
                <ScriptLibrarySelect
                    label="Script"
                    value={scriptId}
                    onChange={setScriptId}
                    placeholder="Select a script to run"
                    language="powershell"
                    onlyActive={true}
                />

                <Textarea
                    label="Parameters (JSON)"
                    description="Optional parameters to pass to the script as JSON"
                    placeholder='{"key": "value"}'
                    value={paramsJson}
                    onChange={(e) => setParamsJson(e.currentTarget.value)}
                    rows={4}
                    error={paramsError}
                />

                {deviceCount !== undefined && deviceCount > 0 && (
                    <div style={{ fontSize: '0.875rem', color: 'gray' }}>
                        This will run on {deviceCount} device{deviceCount > 1 ? 's' : ''}.
                    </div>
                )}

                <Group justify="flex-end">
                    <Button variant="default" onClick={handleClose} disabled={isSubmitting}>
                        Cancel
                    </Button>
                    <Button onClick={handleSubmit} loading={isSubmitting}>
                        {confirmLabel}
                    </Button>
                </Group>
            </Stack>
        </Modal>
    )
}
