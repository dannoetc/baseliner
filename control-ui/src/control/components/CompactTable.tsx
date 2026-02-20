import { Table, type TableProps } from '@mantine/core'
import type { ReactNode } from 'react'

type CompactTableProps = TableProps & {
  children: ReactNode
}

export default function CompactTable({ children, ...props }: CompactTableProps) {
  return (
    <Table
      verticalSpacing="xs"
      highlightOnHover
      withColumnBorders={false}
      stickyHeader
      stickyHeaderOffset={0}
      {...props}
      styles={{
        table: { borderCollapse: 'separate', borderSpacing: 0 },
        thead: {
          position: 'sticky',
          top: 0,
          zIndex: 3,
          background: 'rgba(255, 255, 255, 0.92)',
          backdropFilter: 'blur(8px)',
        },
        th: {
          paddingTop: 8,
          paddingBottom: 8,
          borderBottom: '1px solid var(--mantine-color-gray-4)',
        },
        td: {
          paddingTop: 10,
          paddingBottom: 10,
          borderBottom: '1px solid var(--mantine-color-gray-3)',
          verticalAlign: 'top',
        },
        tr: {
          transition: 'background 120ms ease',
        },
        ...props.styles,
      }}
    >
      {children}
    </Table>
  )
}
