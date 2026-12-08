import { createTheme, rem } from '@mantine/core'

export const semanticColors = {
  success: {
    base: 'olive.6',
    strong: 'olive.7',
    surface: 'olive.0',
    border: 'olive.3',
  },
  warning: {
    base: 'orange.5',
    strong: 'orange.7',
    surface: 'orange.0',
    border: 'orange.3',
  },
  critical: {
    base: 'red.7',
    strong: 'red.8',
    surface: 'red.0',
    border: 'red.3',
  },
  neutral: {
    pageBg: 'gray.0',
    title: 'gray.9',
    text: 'gray.8',
    mutedText: 'gray.7',
    border: 'gray.4',
  },
} as const

export const theme = createTheme({
  primaryColor: 'olive',
  primaryShade: 7,

  fontFamily:
    'IBM Plex Sans, ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, Helvetica, Arial, sans-serif',
  fontFamilyMonospace:
    'IBM Plex Mono, ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", "Courier New", monospace',

  headings: {
    fontFamily:
      'IBM Plex Sans, ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, Helvetica, Arial, sans-serif',
    fontWeight: '700',
  },

  colors: {
    gray: [
      '#F8F7F7',
      '#F1EFF0',
      '#EBE7E8',
      '#E2E2DD',
      '#D9D8D5',
      '#C2BEC0',
      '#A4A3A0',
      '#7E8380',
      '#515751',
      '#353A36',
    ],
    olive: [
      '#F4F5F1',
      '#E7E9DC',
      '#D4D8B7',
      '#BDC697',
      '#A6B57A',
      '#8C9177',
      '#74815C',
      '#61685C',
      '#515751',
      '#3B423D',
    ],
    red: [
      '#FFF1F0',
      '#FFD9D7',
      '#F8B2AE',
      '#F08A83',
      '#E96057',
      '#DE4338',
      '#D13124',
      '#B5291F',
      '#8E2018',
      '#66150F',
    ],
    orange: [
      '#FFF6EC',
      '#FFE8CF',
      '#FFD2A6',
      '#FFB975',
      '#F79D4D',
      '#DE843B',
      '#C96F2C',
      '#A75922',
      '#844415',
      '#5C2C06',
    ],
    neon: [
      '#F9FFEB',
      '#F1FFC2',
      '#E8FF99',
      '#DFFF70',
      '#D7FF47',
      '#CCFF00', // Neon Signal Green ( Melissa's Spec )
      '#B8E600',
      '#A3CC00',
      '#8FB200',
      '#7A9900',
    ],
    dark: [
      '#E8EEE9',
      '#D8E0DA',
      '#B7C1BA',
      '#8D988F',
      '#657066',
      '#465048',
      '#2C342F',
      '#1B241F', // surface2
      '#151C18', // surface
      '#0F1412', // bg
    ],
  },

  // Mantine uses this for default text/icon contrasts.
  black: '#0F1412',
  defaultRadius: 'md',

  components: {
    Modal: {
      defaultProps: { radius: 'md' },
      styles: {
        content: { border: '1px solid var(--bl-border-soft)' },
        header: { borderBottom: '1px solid var(--bl-border-soft)' },
        title: { fontWeight: 700 },
        body: { paddingTop: 'var(--mantine-spacing-md)' },
      },
    },
    Drawer: {
      styles: {
        header: { borderBottom: '1px solid var(--bl-border-soft)' },
        title: { fontWeight: 700 },
      },
    },
    Card: {
      defaultProps: {
        withBorder: true,
        shadow: undefined,
        radius: 'md',
        padding: 'md',
      },
      styles: {
        root: {
          backgroundColor: 'var(--bl-surface-card)',
          borderColor: 'var(--bl-border-soft)',
          boxShadow: 'var(--bl-shadow-card)',
        },
      },
    },
    Paper: {
      defaultProps: {
        withBorder: true,
        radius: 'md',
      },
      styles: {
        root: {
          backgroundColor: 'var(--bl-surface-card)',
          borderColor: 'var(--bl-border-soft)',
          boxShadow: 'var(--bl-shadow-card)',
        },
      },
    },
    Button: {
      defaultProps: {
        radius: 'md',
      },
      styles: {
        root: {
          fontWeight: 600,
          letterSpacing: rem(0.1),
        },
      },
    },
    TextInput: {
      defaultProps: { size: 'sm' },
    },
    Select: {
      defaultProps: { size: 'sm' },
    },
    Textarea: {
      defaultProps: { size: 'sm' },
    },
    Badge: {
      defaultProps: {
        radius: 'xl',
        variant: 'light',
      },
      styles: {
        root: {
          minHeight: rem(20),
          height: 'auto',
          paddingInline: rem(8),
          borderRadius: rem(999),
        },
        label: {
          fontSize: rem(11.5),
          fontWeight: 700,
          lineHeight: 1.15,
          letterSpacing: rem(0.1),
        },
      },
    },
    Tabs: {
      styles: {
        list: {
          gap: rem(8),
        },
        tab: {
          height: rem(32),
          paddingInline: rem(14),
          fontSize: rem(13),
          fontWeight: 600,
        },
      },
    },
    Table: {
      defaultProps: {
        verticalSpacing: 'sm',
      },
      styles: {
        thead: { background: 'var(--bl-surface-inset)' },
        th: {
          fontSize: rem(13),
          fontWeight: 700,
          color: 'var(--mantine-color-gray-8)',
        },
        td: {
          fontSize: rem(14),
          color: 'var(--mantine-color-gray-9)',
        },
      },
    },
    SegmentedControl: {
      styles: {
        root: {
          backgroundColor: 'var(--mantine-color-gray-1)',
        },
        indicator: {
          backgroundColor: 'var(--mantine-color-gray-0)',
          border: '1px solid var(--mantine-color-gray-4)',
          boxShadow: 'none',
        },
        label: {
          fontWeight: 600,
          fontSize: rem(12),
        },
      },
    },
  },
})
