/** Only application destinations may survive an authentication redirect. */
export function safeNext(value: string | null): string {
  if (!value || /[\\\s#%]/.test(value)) return '/'
  const [path] = value.split('?')
  return /^\/(?:companies(?:\/[A-Za-z0-9._-]+)?|watchlists(?:\/\d+)?|analytics|screening|compare|alerts|reports|scoring|bankruptcy|admin|more|install)?$/.test(path) ? value : '/'
}

export function membershipsFor<T extends {owner_id: number; items: {ticker: string}[]}>(lists: T[], userId: number, ticker: string): T[] {
  return lists.filter(list => list.owner_id === userId && list.items.some(item => item.ticker === ticker))
}
