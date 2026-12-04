import { Badge } from '@/components/ui/badge'
import type { Schema } from '@/lib/api'

type Zone = NonNullable<Schema<'AltmanResult'>['zone']>

export const altmanZoneLabels: Record<Zone, string> = {
  distress: 'Vùng kiệt quệ',
  grey: 'Vùng xám',
  safe: 'Vùng an toàn',
}

const altmanZoneTone: Record<Zone, 'high' | 'medium' | 'low'> = {
  distress: 'high',
  grey: 'medium',
  safe: 'low',
}

export function AltmanZone({
  zone,
  emptyLabel = 'Chưa có chỉ số',
}: {
  zone: Schema<'AltmanResult'>['zone']
  emptyLabel?: string
}) {
  return <Badge variant="outline" className={'risk-badge ' + (zone ? altmanZoneTone[zone] : 'unknown')}>
    {zone ? <><i aria-hidden />{altmanZoneLabels[zone]}</> : emptyLabel}
  </Badge>
}
