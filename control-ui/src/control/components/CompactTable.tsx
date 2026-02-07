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
      {...props}
      styles={{
        th: { paddingTop: 6, paddingBottom: 6, fontSize: 12, textTransform: 'uppercase' },
        td: { paddingTop: 8, paddingBottom: 8 },
        ...props.styles,
      }}
    >
      {children}
    </Table>
  )
}
