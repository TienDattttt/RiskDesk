import type { Schema } from '@/lib/api'

export type WatchlistItemView = Schema<'WatchlistItemDetail'> & {
  loadingScore?: boolean
  scoreUnavailable?: boolean
}

export type WatchlistDetailView = Omit<Schema<'WatchlistDetail'>, 'items'> & {
  items: WatchlistItemView[]
}
