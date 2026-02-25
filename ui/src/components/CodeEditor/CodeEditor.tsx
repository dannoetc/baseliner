import { useEffect, useMemo, useState } from 'react'
import { ActionIcon, Group, Modal, Text, Textarea } from '@mantine/core'
import { IconMaximize, IconMinimize } from '@tabler/icons-react'

type Props = {
  value: string
  onChange: (v: string) => void
  readOnly?: boolean
  minHeight?: number
  placeholder?: string
  ariaLabel?: string
  language?: 'powershell' | 'text'
  showFullscreenToggle?: boolean
  fullscreenTitle?: string
  onSaveShortcut?: () => void
}

type CodeMirrorModule = typeof import('@uiw/react-codemirror')

export default function CodeEditor({
  value,
  onChange,
  readOnly = false,
  minHeight = 200,
  placeholder,
  ariaLabel,
  language = 'text',
  showFullscreenToggle = false,
  fullscreenTitle = 'Code editor',
  onSaveShortcut,
}: Props) {
  const [editorModule, setEditorModule] = useState<CodeMirrorModule | null>(null)
  const [lineWrapping, setLineWrapping] = useState<any>(null)
  const [languageExtension, setLanguageExtension] = useState<any>(null)
  const [loadFailed, setLoadFailed] = useState(false)
  const [fullscreenOpen, setFullscreenOpen] = useState(false)

  useEffect(() => {
    let active = true
    const load = async () => {
      try {
        const [cmModule, viewModule] = await Promise.all([import('@uiw/react-codemirror'), import('@codemirror/view')])
        if (!active) return
        setEditorModule(cmModule)
        setLineWrapping(viewModule.EditorView.lineWrapping)
        if (language === 'powershell') {
          const [{ StreamLanguage }, { powerShell }] = await Promise.all([
            import('@codemirror/language'),
            import('@codemirror/legacy-modes/mode/powershell'),
          ])
          if (!active) return
          setLanguageExtension(StreamLanguage.define(powerShell))
        } else {
          setLanguageExtension(null)
        }
      } catch {
        if (!active) return
        setLoadFailed(true)
      }
    }
    load()
    return () => {
      active = false
    }
  }, [language])

  const extensions = useMemo(() => {
    const items: any[] = []
    if (lineWrapping) items.push(lineWrapping)
    if (languageExtension) items.push(languageExtension)
    return items
  }, [lineWrapping, languageExtension])

  useEffect(() => {
    if (!onSaveShortcut) return
    const handler = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's') {
        event.preventDefault()
        onSaveShortcut()
      }
    }
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [onSaveShortcut])

  useEffect(() => {
    if (!fullscreenOpen) return
    const handler = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault()
        setFullscreenOpen(false)
      }
    }
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [fullscreenOpen])

  if (!editorModule || loadFailed) {
    return (
      <Textarea
        value={value}
        onChange={(event) => onChange(event.currentTarget.value)}
        readOnly={readOnly}
        placeholder={placeholder}
        autosize
        minRows={Math.max(4, Math.round(minHeight / 24))}
        aria-label={ariaLabel}
        styles={{
          input: {
            fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace',
            minHeight
          }
        }}
      />
    )
  }

  const CodeMirror = editorModule.default
  const inlineHeight = Math.max(minHeight, 160)
  const renderEditor = (height: string | number, maxHeight?: string) => (
    <CodeMirror
      value={value}
      height={typeof height === 'number' ? `${height}px` : height}
      maxHeight={maxHeight}
      theme="light"
      basicSetup={{ lineNumbers: true }}
      extensions={extensions}
      editable={!readOnly}
      readOnly={readOnly}
      placeholder={placeholder}
      aria-label={ariaLabel || `${language} editor`}
      onChange={(nextValue) => onChange(nextValue)}
    />
  )

  return (
    <>
      {showFullscreenToggle ? (
        <Group justify="space-between" mb={6}>
          <Text size="xs" c="dimmed">
            {language === 'powershell' ? 'PowerShell' : 'Text'} editor
          </Text>
          <ActionIcon variant="subtle" aria-label="Open fullscreen editor" onClick={() => setFullscreenOpen(true)}>
            <IconMaximize size={16} />
          </ActionIcon>
        </Group>
      ) : null}
      {renderEditor(inlineHeight, '70vh')}
      <Modal opened={fullscreenOpen} onClose={() => setFullscreenOpen(false)} fullScreen padding="md" title={fullscreenTitle}>
        <Group justify="flex-end" mb="xs">
          <ActionIcon variant="subtle" aria-label="Close fullscreen editor" onClick={() => setFullscreenOpen(false)}>
            <IconMinimize size={16} />
          </ActionIcon>
        </Group>
        {renderEditor('calc(100vh - 120px)')}
      </Modal>
    </>
  )
}
