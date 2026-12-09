import { Eye, EyeSlash } from '@phosphor-icons/react'
import { useId, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'

export function PasswordField({
  label,
  name,
  autoComplete,
  value,
  onChange,
  readOnly,
  maxLength = 72,
  describedBy,
  required = true,
}: {
  label: string
  name: string
  autoComplete: string
  value: string
  onChange: (value: string) => void
  readOnly?: boolean
  maxLength?: number
  describedBy?: string
  required?: boolean
}) {
  const [visible, setVisible] = useState(false)
  const id = useId()
  return (
    <div className="password-field">
      <label htmlFor={id}>{label}</label>
      <div className="password-control">
        <Input
          id={id}
          name={name}
          type={visible ? 'text' : 'password'}
          autoComplete={autoComplete}
          aria-describedby={describedBy}
          value={value}
          readOnly={readOnly}
          required={required}
          maxLength={maxLength}
          onChange={event => onChange(event.target.value)}
        />
        <Button
          type="button"
          variant="ghost"
          size="icon"
          className="icon-button"
          aria-label={visible ? `Ẩn ${label.toLowerCase()}` : `Hiện ${label.toLowerCase()}`}
          aria-pressed={visible}
          onClick={() => setVisible(v => !v)}
        >
          {visible ? <EyeSlash size={19} aria-hidden /> : <Eye size={19} aria-hidden />}
        </Button>
      </div>
    </div>
  )
}
