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
  primaryShade: 6,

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
      '#FFF0EF',
      '#FFD8D6',
      '#F6B0AA',
      '#EE8880',
      '#E66459',
      '#D94D40',
      '#C63F34',
      '#B45753',
      '#91312C',
      '#6A211F',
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
    dark: [
      '#E8EEE9',
      '#D8E0DA',
      '#B7C1BA',
      '#8D988F',
      '#657066',
      '#465048',
      '#2C342F',
      '#1B241F',
      '#151C18',
      '#0F1412',
    ],
  },

  black: '#0F1412',
  defaultRadius: 'md',

  components: {
    Button: {
      defaultProps: {
        radius: 'md',
        size: 'sm',
      },
      styles: {
        root: {
          fontWeight: 600,
          borderWidth: rem(1),
          transition: 'background-color 120ms ease, border-color 120ms ease, color 120ms ease',
          '&[data-variant="filled"]': {
            backgroundColor: 'var(--mantine-color-olive-6)',
            borderColor: 'var(--mantine-color-olive-7)',
            color: 'var(--mantine-color-white)',
          },
          '&[data-variant="light"]': {
            backgroundColor: 'var(--mantine-color-olive-0)',
            borderColor: 'var(--mantine-color-olive-2)',
            color: 'var(--mantine-color-gray-9)',
          },
          '&[data-variant="default"]': {
            backgroundColor: 'var(--mantine-color-white)',
            borderColor: 'var(--mantine-color-gray-4)',
            color: 'var(--mantine-color-gray-9)',
          },
          '&[data-variant="subtle"]': {
            backgroundColor: 'transparent',
            borderColor: 'transparent',
            color: 'var(--mantine-color-gray-8)',
          },
        },
      },
    },

    Card: {
      defaultProps: {
        withBorder: true,
        shadow: 'xs',
        radius: 'md',
      },
      styles: {
        root: {
          backgroundColor: 'var(--mantine-color-white)',
          borderColor: 'var(--mantine-color-gray-4)',
        },
      },
    },

    Paper: {
      defaultProps: {
        radius: 'md',
      },
      styles: {
        root: {
          backgroundColor: 'var(--mantine-color-white)',
          borderColor: 'var(--mantine-color-gray-4)',
        },
      },
    },

    Badge: {
      defaultProps: {
        radius: 'sm',
        variant: 'light',
      },
      styles: {
        root: {
          height: rem(22),
          paddingInline: rem(10),
        },
        label: {
          fontSize: rem(12),
          fontWeight: 700,
          letterSpacing: rem(0.2),
        },
      },
    },

    Tabs: {
      styles: {
        list: {
          gap: rem(6),
          border: `${rem(1)} solid var(--mantine-color-gray-4)`,
          borderRadius: rem(999),
          padding: rem(4),
          backgroundColor: 'var(--mantine-color-gray-0)',
          position: 'relative',
          '&::before': {
            display: 'none',
          },
          '&::after': {
            display: 'none',
          },
        },
        tab: {
          height: rem(32),
          borderRadius: rem(999),
          border: `${rem(1)} solid transparent`,
          paddingInline: rem(14),
          fontSize: rem(13),
          fontWeight: 600,
          color: 'var(--mantine-color-gray-8)',
          '&[data-active]': {
            color: 'var(--mantine-color-gray-9)',
            backgroundColor: 'var(--mantine-color-olive-1)',
            borderColor: 'var(--mantine-color-olive-4)',
          },
        },
      },
    },

    SegmentedControl: {
      styles: {
        root: {
          border: `${rem(1)} solid var(--mantine-color-gray-4)`,
          borderRadius: rem(999),
          backgroundColor: 'var(--mantine-color-gray-0)',
          padding: rem(3),
        },
        indicator: {
          backgroundColor: 'var(--mantine-color-white)',
          border: `${rem(1)} solid var(--mantine-color-gray-4)`,
          boxShadow: 'none',
        },
        label: {
          fontWeight: 600,
          fontSize: rem(12),
        },
      },
    },

    TextInput: {
      defaultProps: {
        radius: 'md',
      },
      styles: {
        input: {
          borderColor: 'var(--mantine-color-gray-4)',
          backgroundColor: 'var(--mantine-color-white)',
        },
      },
    },

    NumberInput: {
      defaultProps: {
        radius: 'md',
      },
      styles: {
        input: {
          borderColor: 'var(--mantine-color-gray-4)',
          backgroundColor: 'var(--mantine-color-white)',
        },
      },
    },

    Textarea: {
      defaultProps: {
        radius: 'md',
      },
      styles: {
        input: {
          borderColor: 'var(--mantine-color-gray-4)',
          backgroundColor: 'var(--mantine-color-white)',
        },
      },
    },

    Select: {
      defaultProps: {
        radius: 'md',
      },
      styles: {
        input: {
          borderColor: 'var(--mantine-color-gray-4)',
          backgroundColor: 'var(--mantine-color-white)',
        },
        dropdown: {
          borderColor: 'var(--mantine-color-gray-4)',
          backgroundColor: 'var(--mantine-color-white)',
        },
      },
    },

    Modal: {
      defaultProps: {
        radius: 'lg',
        centered: true,
        overlayProps: { opacity: 0.5, blur: 2 },
      },
      styles: {
        content: {
          border: `${rem(1)} solid var(--mantine-color-gray-4)`,
          backgroundColor: 'var(--mantine-color-white)',
          boxShadow: '0 10px 24px rgba(53, 58, 54, 0.14)',
        },
        header: {
          borderBottom: `${rem(1)} solid var(--mantine-color-gray-3)`,
          backgroundColor: 'var(--mantine-color-gray-0)',
        },
        body: {
          backgroundColor: 'var(--mantine-color-white)',
        },
        title: {
          fontWeight: 700,
          color: 'var(--mantine-color-gray-9)',
        },
      },
    },

    Drawer: {
      defaultProps: {
        radius: 'lg',
      },
      styles: {
        content: {
          border: `${rem(1)} solid var(--mantine-color-gray-4)`,
          backgroundColor: 'var(--mantine-color-white)',
        },
        header: {
          borderBottom: `${rem(1)} solid var(--mantine-color-gray-3)`,
          backgroundColor: 'var(--mantine-color-gray-0)',
        },
        body: {
          backgroundColor: 'var(--mantine-color-white)',
        },
        title: {
          fontWeight: 700,
          color: 'var(--mantine-color-gray-9)',
        },
      },
    },

    Table: {
      defaultProps: {
        verticalSpacing: 'md',
        highlightOnHover: true,
      },
      styles: {
        th: {
          fontSize: rem(13),
          fontWeight: 700,
          color: 'var(--mantine-color-gray-8)',
          backgroundColor: 'var(--mantine-color-gray-0)',
          borderBottom: `${rem(1)} solid var(--mantine-color-gray-4)`,
        },
        td: {
          fontSize: rem(14),
          borderBottom: `${rem(1)} solid var(--mantine-color-gray-3)`,
        },
      },
    },
  },
})
