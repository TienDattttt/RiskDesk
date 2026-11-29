import { DownloadSimple, FilePdf, FileXls } from '@phosphor-icons/react'
import { DataTable, Feedback, LoadState, PageHeading, Panel } from '@/components/common'
import { Button } from '@/components/ui/button'
import type { Schema } from '@/lib/api'
import { useLoad, useTask } from '@/lib/async'
import { date, metricLabel } from '@/lib/format'
import { useSession } from '@/lib/session'

export default function Reports({ userId }: { userId: number }) {
  const { api, downloadReport } = useSession()
  const task = useTask()
  const result = useLoad('reports', signal => api<Schema<'ReportSummary'>[]>('/api/v1/reports', { signal }))

  return <div className="page">
    <PageHeading title="Báo cáo" description="Mở các tệp PDF và Excel đã tạo từ hồ sơ, sàng lọc và danh sách theo dõi." />
    <Panel title="Lịch sử xuất báo cáo" className="table-panel">
      {result.loading || result.error ? <LoadState {...result} /> : <>
          <Feedback {...task} />
          <DataTable items={result.data ?? []} rowKey={row => row.report_id} caption="Báo cáo đã tạo" empty="Chưa có báo cáo." columns={[
            { label: 'Báo cáo', cell: row => <span className="report-title">{row.report_type === 'company' ? <FilePdf size={19} /> : <FileXls size={19} />}<strong>{metricLabel(row.report_type)}</strong></span> },
            { label: 'Mã báo cáo', cell: row => <span className="mono">#{row.report_id}</span> },
            { label: 'Ngày tạo', cell: row => date(row.created_at) },
            { label: 'Người tạo', cell: row => row.generated_by === userId ? 'Bạn' : '#' + row.generated_by },
            { label: 'Tệp', cell: row => row.generated_by === userId ? <Button className="desk-button" variant="outline" disabled={task.busy}
              onClick={() => void task.run(() => downloadReport(row.report_id), 'Đã tải báo cáo.')}><DownloadSimple size={16} /> Tải tệp</Button> : '—' },
          ]} />
        </>}
    </Panel>
    <div className="help-links">
      <a className="text-link" href="#/companies">Tìm doanh nghiệp để xuất PDF</a>
      <a className="text-link" href="#/screening">Sàng lọc để xuất Excel</a>
    </div>
  </div>
}
