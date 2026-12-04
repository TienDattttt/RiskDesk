import { Check, Plus } from '@phosphor-icons/react'
import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { Feedback, LoadState, State } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { ApiError, type Schema } from '@/lib/api'
import { useLoad, useTask } from '@/lib/async'
import { count } from '@/lib/format'
import { useSession } from '@/lib/session'

type Props = {
  open: boolean
  tickers: string[]
  onOpenChange: (open: boolean) => void
  onCompleted?: (message: string) => void
}

export function WatchlistPickerDialog({ open, tickers, onOpenChange, onCompleted }: Props) {
  const [sessionKey, setSessionKey] = useState(0)
  const wasOpen = useRef(false)

  useEffect(() => {
    if (open && !wasOpen.current) {
      setSessionKey(k => k + 1)
    }
    wasOpen.current = open
  }, [open])

  return <Dialog open={open} onOpenChange={onOpenChange}>
    <DialogContent className="workspace-dialog">
      <DialogHeader>
        <DialogTitle>Thêm vào Danh sách theo dõi</DialogTitle>
        <DialogDescription>
          Chọn danh sách của bạn để theo dõi {count(tickers.length)} mã đã chọn: <span className="mono">{tickers.join(', ')}</span>
        </DialogDescription>
      </DialogHeader>
      <WatchlistPickerBody
        key={sessionKey}
        open={open}
        tickers={tickers}
        onOpenChange={onOpenChange}
        onCompleted={onCompleted}
      />
    </DialogContent>
  </Dialog>
}

function WatchlistPickerBody({ open, tickers, onOpenChange, onCompleted }: Props) {
  const { api, session } = useSession()
  const lists = useLoad(
    open ? 'screening-watchlists' : '',
    signal => open ? api<Schema<'WatchlistSummary'>[]>('/api/v1/watchlists', { signal }) : Promise.resolve([]),
  )
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const [newName, setNewName] = useState('')
  const [nameError, setNameError] = useState('')
  const [creating, setCreating] = useState(false)
  const task = useTask()
  const radioRefs = useRef<Array<HTMLButtonElement | null>>([])
  const newNameInputRef = useRef<HTMLInputElement>(null)

  const ownedLists = (lists.data ?? []).filter(
    item => item.is_active && (session?.user.id == null || item.owner_id === session.user.id),
  )
  const activeId = selectedId != null && ownedLists.some(item => item.id === selectedId)
    ? selectedId
    : ownedLists[0]?.id ?? null

  async function addTickersToList(watchlistId: number, watchlistName: string) {
    let added = 0
    let skipped = 0
    for (const ticker of tickers) {
      try {
        await api('/api/v1/watchlists/' + watchlistId + '/items', {
          method: 'POST',
          body: { ticker, status: 'new' },
        })
        added += 1
      } catch (error) {
        if (error instanceof ApiError && error.status === 409) {
          skipped += 1
        } else {
          throw error
        }
      }
    }
    const parts = []
    if (added > 0) parts.push(`đã thêm ${count(added)} mã vào “${watchlistName}”`)
    if (skipped > 0) parts.push(`${count(skipped)} mã đã có sẵn`)
    const summary = parts.length ? parts.join(', ') + '.' : 'Không có mã nào được thêm.'
    const formatted = summary.charAt(0).toUpperCase() + summary.slice(1)
    onCompleted?.(formatted)
    onOpenChange(false)
  }

  function handleAdd(event: FormEvent) {
    event.preventDefault()
    if (!tickers.length || activeId == null) return
    const target = ownedLists.find(item => item.id === activeId)
    if (!target) return
    void task.run(() => addTickersToList(target.id, target.name))
  }

  function handleCreateAndAdd(event: FormEvent) {
    event.preventDefault()
    const trimmed = newName.trim()
    if (!trimmed) {
      setNameError('Nhập tên danh sách theo dõi mới.')
      newNameInputRef.current?.focus()
      return
    }
    if (!tickers.length) return
    setNameError('')
    void task.run(async () => {
      const created = await api<Schema<'WatchlistSummary'>>('/api/v1/watchlists', {
        method: 'POST',
        body: { name: trimmed },
      })
      setNewName('')
      setCreating(false)
      setSelectedId(created.id)
      lists.reload()
      await addTickersToList(created.id, created.name)
    })
  }

  function handleRadioKeyDown(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    if (!ownedLists.length) return
    let nextIndex: number | null = null
    if (event.key === 'ArrowDown' || event.key === 'ArrowRight') {
      nextIndex = (index + 1) % ownedLists.length
    } else if (event.key === 'ArrowUp' || event.key === 'ArrowLeft') {
      nextIndex = (index - 1 + ownedLists.length) % ownedLists.length
    } else if (event.key === 'Home') {
      nextIndex = 0
    } else if (event.key === 'End') {
      nextIndex = ownedLists.length - 1
    }
    if (nextIndex == null) return
    event.preventDefault()
    const nextItem = ownedLists[nextIndex]
    if (nextItem) {
      setSelectedId(nextItem.id)
      radioRefs.current[nextIndex]?.focus()
    }
  }

  if (lists.loading || lists.error) return <LoadState {...lists} />

  return <>
    {!creating && ownedLists.length > 0 && <form className="form-stack" noValidate onSubmit={handleAdd}>
      <div className="watchlist-picker-list" role="radiogroup" aria-label="Danh sách theo dõi của bạn">
        {ownedLists.map((item, index) => {
          const checked = activeId === item.id
          return <button
            key={item.id}
            ref={el => { radioRefs.current[index] = el }}
            type="button"
            role="radio"
            aria-checked={checked}
            tabIndex={checked ? 0 : -1}
            className="watchlist-picker-option"
            onClick={() => setSelectedId(item.id)}
            onKeyDown={event => handleRadioKeyDown(event, index)}
          >
            <span>
              <strong>{item.name}</strong>
              {item.description && <small>{item.description}</small>}
            </span>
            {checked && <Check size={16} weight="bold" aria-hidden />}
          </button>
        })}
      </div>
      <Feedback error={task.error} success={task.success} />
      <div className="inline-actions wrap">
        <Button className="desk-button" type="submit" disabled={task.busy || activeId == null}>
          {task.busy ? 'Đang thêm…' : `Thêm ${count(tickers.length)} mã`}
        </Button>
        <Button className="desk-button" type="button" variant="outline" disabled={task.busy} onClick={() => { setCreating(true); setNameError('') }}>
          <Plus size={15} /> Tạo danh sách mới
        </Button>
      </div>
    </form>}
    {(creating || ownedLists.length === 0) && <form className="form-stack" noValidate onSubmit={handleCreateAndAdd}>
      {ownedLists.length === 0 && <State title="Bạn chưa có danh sách theo dõi nào">
        Tạo danh sách mới để lưu {count(tickers.length)} mã đang chọn.
      </State>}
      <label>Tên danh sách theo dõi mới
        <Input
          ref={newNameInputRef}
          value={newName}
          maxLength={255}
          aria-invalid={!!nameError}
          placeholder="Ví dụ: Doanh nghiệp đòn bẩy cao 2025"
          onChange={event => { setNewName(event.target.value); setNameError('') }}
        />
      </label>
      <Feedback error={nameError || task.error} success={task.success} />
      <div className="inline-actions wrap">
        <Button className="desk-button" type="submit" disabled={task.busy}>
          {task.busy ? 'Đang tạo…' : 'Tạo và thêm mã'}
        </Button>
        {ownedLists.length > 0 && <Button className="desk-button" type="button" variant="ghost" disabled={task.busy} onClick={() => { setCreating(false); setNameError('') }}>
          Quay lại chọn danh sách
        </Button>}
      </div>
    </form>}
  </>
}
