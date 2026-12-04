import { Badge } from '@/components/ui/badge'
import type { Schema } from '@/lib/api'

const zones = { distress: 'Vùng kiệt quệ', grey: 'Vùng xám', safe: 'Vùng an toàn' }
const styles = { distress: 'high', grey: 'medium', safe: 'low' }

export function AltmanZone({ zone }: { zone: Schema<'AltmanResult'>['zone'] }) {
  return <Badge variant="outline" className={'risk-badge ' + (zone ? styles[zone] : 'unknown')}>
    {zone ? <><i aria-hidden />{zones[zone]}</> : 'Chưa có chỉ số'}
  </Badge>
}

export function Provenance({ source }: { source: Schema<'DataProvenance'> }) {
  return (
    <p className="analytics-source">
      Dữ liệu tổng hợp từ báo cáo tài chính năm (tần suất {source.frequency === 'annual' ? 'thường niên' : source.frequency}, đơn vị {source.unit}).
      {' '}Điểm dự báo là tín hiệu proxy kế toán hồi tố, không phải xác suất vỡ nợ hay khuyến nghị đầu tư.
      {' '}
      <a
        href={'https://huggingface.co/datasets/' + source.dataset + '/tree/' + source.revision}
        target="_blank"
        rel="noreferrer"
      >
        Xem nguồn dữ liệu
      </a>
    </p>
  )
}
