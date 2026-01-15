import { useEffect, useMemo, useState } from 'react'
import { Textarea } from '@mantine/core'

type Props = {
  value: string
  onChange: (v: string) => void
  readOnly?: boolean
  minHeight?: number
  placeholder?: string
  ariaLabel?: string
  language?: 'powershell' | 'text'
}

type CodeMirrorModule = typeof import('@uiw/react-codemirror')

export default function CodeEditor({
  value,
  onChange,
  readOnly = false,
  minHeight = 200,
  placeholder,
  ariaLabel,
  language = 'text'
}: Props) {
  const [editorModule, setEditorModule] = useState<CodeMirrorModule | null>(null)
  const [lineWrapping, setLineWrapping] = useState<any>(null)
  const [loadFailed, setLoadFailed] = useState(false)

  useEffect(() => {
    let active = true
    const load = async () => {
      try {
        const [cmModule, viewModule] = await Promise.all([import('@uiw/react-codemirror'), import('@codemirror/view')])
        if (!active) return
        setEditorModule(cmModule)
        setLineWrapping(viewModule.EditorView.lineWrapping)
      } catch {
        if (!active) return
        setLoadFailed(true)
      }
    }
    load()
    return () => {
      active = false
    }
  }, [])

  const extensions = useMemo(() => {
    if (!lineWrapping) return []
    return [lineWrapping]
  }, [lineWrapping])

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

  return (
    <CodeMirror
      value={value}
      height={`${minHeight}px`}
      maxHeight="70vh"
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
}
