// 세 화면이 함께 쓰는 작은 부품: 전환 버튼, 버튼, 입력 칸, 상태 표시, 트리, 리스트 행.
import { Icon } from '@astryxdesign/core/Icon'
import type { ButtonHTMLAttributes, ComponentProps, CSSProperties, InputHTMLAttributes, ReactNode } from 'react'

export type IconName = ComponentProps<typeof Icon>['icon']

// 한 줄 안에서 항목을 가르는 넓은 빈칸(가운뎃점 대신). 겹쳐 쓰지 않는 em 공백이다.
export const GAP = ' '

// plain: 배경 알약 없이 글자만(고른 것만 밝게).
export function Seg<T extends string>({ value, onChange, options, label, plain }: { value: T; onChange: (v: T) => void; options: [T, string][]; label: string; plain?: boolean }) {
  return (
    <div className="seg" data-plain={plain} role="group" aria-label={label}>
      {options.map(([v, text]) => (
        <button key={v} type="button" aria-pressed={v === value} onClick={() => onChange(v)}>{text}</button>
      ))}
    </div>
  )
}

export function Btn({ v, icon, children, ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { v?: 'primary' | 'ghost'; icon?: IconName }) {
  return (
    <button type="button" className="btn" data-v={v} {...rest}>
      {icon && <Icon icon={icon} size="sm" />}
      {children}
    </button>
  )
}

export function Field({ label, hideLabel, onValue, ...rest }: Omit<InputHTMLAttributes<HTMLInputElement>, 'onChange'> & { label: string; hideLabel?: boolean; onValue: (v: string) => void }) {
  return (
    <label className="field">
      <span className={hideLabel ? 'sr' : undefined}>{label}</span>
      <input {...rest} onChange={(e) => onValue(e.target.value)} />
    </label>
  )
}

export type Tone = 'live' | 'ok' | 'warn' | 'bad' | 'info' | 'add'
export function Pill({ t, dot, children }: { t?: Tone; dot?: boolean; children: ReactNode }) {
  return (
    <span className="pill" data-t={t}>
      {dot && <i className="dot" />}
      {children}
    </span>
  )
}

// 제목 하나와, 선으로 이어진 아래 항목들. open 을 주면 제목 앞에 꺾쇠가 붙고 접고 펼 수 있다.
export function Tree({ title, on, open, end, onTitle, children }: { title: ReactNode; on?: boolean; open?: boolean; end?: ReactNode; onTitle?: () => void; children?: ReactNode }) {
  return (
    <div className="tree" data-on={on}>
      <button type="button" className="tree-h" onClick={onTitle} disabled={!onTitle} aria-expanded={open}>
        <span>
          {open !== undefined && (
            <i className="tree-fold" data-open={open} aria-hidden="true">
              <Icon icon="chevronRight" size="sm" />
            </i>
          )}
          {title}
        </span>
        {end && <em>{end}</em>}
      </button>
      {children && <div className="tree-list">{children}</div>}
    </div>
  )
}

export function TreeItem({ i, on, icon, tone, end, onClick, children }: { i: number; on?: boolean; icon?: IconName; tone?: Tone; end?: ReactNode; onClick?: () => void; children: ReactNode }) {
  return (
    <button type="button" className="tree-i" data-on={on} data-t={tone} style={{ '--i': i } as CSSProperties} onClick={onClick} disabled={!onClick}>
      {icon && <Icon icon={icon} size="sm" />}
      <span className="tree-t">{children}</span>
      {end && <em>{end}</em>}
    </button>
  )
}

export function Row({ title, sub, meta, done, onClick }: { title: ReactNode; sub?: ReactNode; meta?: ReactNode; done?: boolean; onClick?: () => void }) {
  const body = (
    <>
      <div className="row-text">
        <strong>{title}</strong>
        {sub && <span>{sub}</span>}
      </div>
      {meta && <div className="row-meta">{meta}</div>}
    </>
  )
  return onClick ? (
    <button type="button" className="row" data-done={done} onClick={onClick}>{body}</button>
  ) : (
    <div className="row" data-done={done}>{body}</div>
  )
}
