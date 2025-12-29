import { MantineColorsTuple, createTheme } from '@mantine/core'

// Olive-forward palette (matches the Figma direction): calm, secure, enterprise.
// Mantine uses 10-step scales. We keep the mid steps as the main accent.
const olive: MantineColorsTuple = [
  '#f3f6ef',
  '#e7eddc',
  '#d6deb9',
  '#c4cf95',
  '#b4c374',
  '#a7ba60',
  '#93a650',
  '#7d8f42',
  '#6a7b39',
  '#55622e'
]

export const theme = createTheme({
  primaryColor: 'olive',
  colors: {
    olive
  },
  defaultRadius: 'md',
  fontFamily: 'system-ui, -apple-system, Segoe UI, Roboto, Helvetica, Arial'
})
