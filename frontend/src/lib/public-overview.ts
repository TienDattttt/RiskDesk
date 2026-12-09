import { request, type Schema } from './api'
import { useLoad } from './async'

export function usePublicOverview() {
  return useLoad('public-overview', signal => request<{
    summary: Schema<'Summary'>
    trend: Schema<'Trend'>
  }>('/api/v1/public/overview', undefined, {signal}))
}
