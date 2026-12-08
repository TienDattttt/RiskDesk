import {
  ArrowSquareOut, ArrowsLeftRight, Bell, Buildings, Calculator, ChartBar, ChartLineUp, FileText, Gear, MagnifyingGlass,
  Moon, SignOut, SlidersHorizontal, SquaresFour, Star, Sun, UserCircle, Waveform,
} from '@phosphor-icons/react'
import { lazy, Suspense, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { Feedback, LoadState, PageHeading, State } from '@/components/common'
import { AccountDialog, LoginPage, SearchDialog } from '@/components/workspace-dialogs'
import { Breadcrumb, BreadcrumbItem, BreadcrumbLink, BreadcrumbList, BreadcrumbPage, BreadcrumbSeparator } from '@/components/ui/breadcrumb'
import { Button } from '@/components/ui/button'
import { Separator } from '@/components/ui/separator'
import {
  Sidebar, SidebarContent, SidebarFooter, SidebarGroup, SidebarGroupLabel, SidebarHeader,
  SidebarInset, SidebarMenu, SidebarMenuButton, SidebarMenuItem, SidebarProvider, SidebarTrigger, useSidebar,
} from '@/components/ui/sidebar'
import { TooltipProvider } from '@/components/ui/tooltip'
import { query, request, type User } from '@/lib/api'
import { useLoad, useTask } from '@/lib/async'
import { metricLabel } from '@/lib/format'
import { decodeSegment, getFiscalYear, useRoute } from '@/lib/navigation'
import { useSession } from '@/lib/session'
import { routeAccess } from '@/lib/access-policy'
import { GuestWorkspace, InstallPage, MobileNav } from '@/components/mobile-shell'
import { PwaStatus } from '@/pwa/status'
import '@/styles/mobile.css'

const Dashboard = lazy(() => import('@/pages/dashboard'))
const Analytics = lazy(() => import('@/pages/analytics'))
const Companies = lazy(() => import('@/pages/companies'))
const Compare = lazy(() => import('@/pages/compare'))
const Screening = lazy(() => import('@/pages/screening'))
const Watchlists = lazy(() => import('@/pages/watchlists'))
const Alerts = lazy(() => import('@/pages/alerts'))
const Reports = lazy(() => import('@/pages/reports'))
const Scoring = lazy(() => import('@/pages/scoring'))
const Bankruptcy = lazy(() => import('@/pages/bankruptcy'))
const Admin = lazy(() => import('@/pages/admin'))

const sections = [
  { label: 'Kiệt quệ tài chính (VN)', pages: [
    { path: '/', label: 'Tổng quan', icon: SquaresFour },
    { path: '/analytics', label: 'Thị trường', icon: ChartBar },
    { path: '/companies', label: 'Doanh nghiệp', icon: Buildings },
    { path: '/screening', label: 'Sàng lọc', icon: SlidersHorizontal },
    { path: '/compare', label: 'So sánh', icon: ArrowsLeftRight },
    { path: '/scoring', label: 'Dự báo từ số liệu', icon: Calculator },
  ] },
  { label: 'Dự báo phá sản (US)', pages: [
    { path: '/bankruptcy', label: 'Phá sản doanh nghiệp (US)', icon: ChartBar },
  ] },
  { label: 'Theo dõi & Báo cáo', pages: [
    { path: '/watchlists', label: 'Danh sách theo dõi', icon: Star },
    { path: '/alerts', label: 'Cảnh báo', icon: Bell },
    { path: '/reports', label: 'Báo cáo', icon: FileText },
  ] },
]

function getTheme() {
  try { return localStorage.getItem('riskdesk-appearance') === 'dark' ? 'dark' : 'light' } catch { return 'light' }
}

function Brand({ onClick }: { onClick?: () => void }) {
  const content = <>
    <span className="brand-mark"><ChartLineUp size={23} weight="bold" aria-hidden /></span>
    <span className="brand-text"><strong>RiskDesk</strong><small>Phân tích doanh nghiệp</small></span>
  </>
  return onClick ? <a className="brand" href="#/" aria-label="RiskDesk, mở tổng quan" onClick={onClick}>{content}</a>
    : <div className="brand">{content}</div>
}

function DeskSidebar({
  path,
  connected,
  user,
  onOpenAccount,
}: {
  path: string
  connected?: boolean
  user: User
  onOpenAccount: () => void
}) {
  const { logout } = useSession()
  const logoutTask = useTask()
  const { isMobile, setOpenMobile } = useSidebar()
  const onNavigate = () => { if (isMobile) setOpenMobile(false) }
  const initials = user.full_name.trim().split(/\s+/).slice(-2).map(name => name[0]?.toUpperCase()).join('')
  const groups = sections.map(group => ({
    ...group,
    pages: group.pages,
  }))
  if (routeAccess(user.role, '/admin') === 'allowed') groups.push({ label: 'Hệ thống', pages: [
    { path: '/admin', label: 'Quản trị', icon: Waveform },
  ] })

  return <Sidebar collapsible="icon" variant="inset">
    <SidebarHeader className="sidebar-brand"><Brand onClick={onNavigate} /></SidebarHeader>
    <SidebarContent className="workspace-navigation">
      <nav aria-label="Điều hướng chính">
        {groups.map(group => <SidebarGroup key={group.label}>
          <SidebarGroupLabel className="nav-label">{group.label}</SidebarGroupLabel>
          <SidebarMenu>
            {group.pages.map(({ path: href, label, icon: Icon }) => {
              const active = href === '/' ? path === '/' : path === href || path.startsWith(href + '/')
              return <SidebarMenuItem key={href}>
                <SidebarMenuButton className="nav-link" isActive={active} tooltip={label}
                  render={<a href={'#' + href} aria-label={label} aria-current={active ? 'page' : undefined} onClick={onNavigate} />}>
                  <Icon size={18} weight={active ? 'bold' : 'regular'} aria-hidden /><span>{label}</span>
                </SidebarMenuButton>
              </SidebarMenuItem>
            })}
          </SidebarMenu>
        </SidebarGroup>)}
      </nav>
    </SidebarContent>
    <SidebarFooter className="sidebar-bottom">
      {connected === false && <div className="connection" role="status"><i className="down" aria-hidden />
        <span>Dữ liệu đang gián đoạn</span>
      </div>}
      <Feedback {...logoutTask} />
      <Button
        variant="outline"
        type="button"
        className="account-button"
        onClick={() => {
          onNavigate()
          onOpenAccount()
        }}
        aria-label="Tài khoản và đổi mật khẩu"
        title="Hồ sơ cá nhân và đổi mật khẩu"
      >
        <span className="account-avatar">{initials || <UserCircle size={19} />}</span>
        <span className="account-text"><strong>{user.full_name}</strong><small>{metricLabel(user.role)}</small></span>
        <Gear size={16} aria-hidden />
      </Button>
      <Button
        variant="outline"
        type="button"
        className="desk-button"
        disabled={logoutTask.busy}
        onClick={() => void logoutTask.run(async () => {
          onNavigate()
          await logout()
        })}
        aria-label="Đăng xuất"
        title="Đăng xuất"
      >
        <SignOut size={16} aria-hidden />
        <span className="account-text">Đăng xuất</span>
      </Button>
    </SidebarFooter>
  </Sidebar>
}

function Restricted({
  title = 'Quản trị',
  heading = 'Cần quyền quản trị',
  message = 'Tài khoản hiện tại chưa có quyền vào trang này.',
}: {
  title?: string
  heading?: string
  message?: string
}) {
  return <div className="page">
    <PageHeading title={title} />
    <div className="desk-panel">
      <State title={heading}>
        <p>{message}</p>
        <p><a className="text-link" href="#/">Về tổng quan <ArrowSquareOut size={14} /></a></p>
      </State>
    </div>
  </div>
}

export default function App() {
  const { session } = useSession()
  const route = useRoute()
  const [theme, setTheme] = useState(getTheme)
  const status = useLoad(session ? 'readiness/workspace' : 'readiness/login', signal => request<{ status: string }>('/ready', undefined, { signal }))
  const connected = status.loading ? undefined : status.data?.status === 'ready'
  const themeControl = <Button className="icon-button" variant="ghost" size="icon" aria-label={theme === 'dark' ? 'Chuyển sang giao diện sáng' : 'Chuyển sang giao diện tối'} onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}>
    {theme === 'dark' ? <Sun size={19} /> : <Moon size={19} />}
  </Button>

  useLayoutEffect(() => {
    document.documentElement.dataset.theme = theme
    document.documentElement.classList.toggle('dark', theme === 'dark')
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content', theme === 'dark' ? '#171c19' : '#f0f2ec')
    try { localStorage.setItem('riskdesk-appearance', theme) } catch { /* Theme still changes in memory. */ }
  }, [theme])

  const header=<><Brand />{themeControl}</>
  const access = routeAccess(session?.user.role, route.path)
  if (!session || access === 'account' || access === 'public' || access === 'login') return <><PwaStatus />{access === 'account'
    ? <LoginPage header={<>{header}<a className="text-link" href="#/">Tổng quan</a></>} connected={connected} />
    : <GuestWorkspace header={header}/>}</>


  const expanded = !document.cookie.split('; ').includes('sidebar_state=false')
  return <TooltipProvider>
    <PwaStatus />
    <SidebarProvider className="workspace" defaultOpen={expanded}>
      <Workspace user={session.user} connected={connected} themeControl={themeControl} />
    </SidebarProvider>
  </TooltipProvider>
}

function Workspace({ user, connected, themeControl }: { user: User; connected?: boolean; themeControl: ReactNode }) {
  const { expiryWarning, logout } = useSession()
  const logoutTask = useTask()
  const route = useRoute()
  const { path, params } = route
  const [showSearch, setShowSearch] = useState(false)
  const [showAccount, setShowAccount] = useState(false)
  const { isMobile, openMobile } = useSidebar()
  const main = useRef<HTMLElement>(null)
  const previousPath = useRef(path)
  const current = sections.flatMap(section => section.pages).find(page => page.path === path || (page.path !== '/' && path.startsWith(page.path + '/')))
  const breadcrumb = current?.label ?? (path === '/admin' ? 'Quản trị' : path === '/more' ? 'Thêm' : path === '/install' ? 'Cài ứng dụng' : 'Không tìm thấy')
  const companySegment = /^\/companies\/([^/]+)$/.exec(path)?.[1]
  const listSegment = /^\/watchlists\/(\d+)$/.exec(path)?.[1]
  const ticker = companySegment ? decodeSegment(companySegment).toUpperCase() : undefined
  const year = getFiscalYear(params.get('year'))
  const oldTicker = path === '/analytics' ? params.get('company')?.trim().toUpperCase().slice(0, 20) : undefined
  const oldDirectory = path === '/analytics' && params.get('view') === 'company'

  useEffect(() => {
    if (oldTicker) location.replace('#/companies/' + encodeURIComponent(oldTicker) + query({ tab: 'financials', year }))
    else if (oldDirectory) location.replace('#/companies')
  }, [oldTicker, oldDirectory, year])

  useEffect(() => {
    if (previousPath.current === path) return
    previousPath.current = path
    window.scrollTo(0, 0)
    main.current?.focus({ preventScroll: true })
  }, [path])

  useEffect(() => {
    const onKeys = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k' && !(isMobile && openMobile)) {
        event.preventDefault()
        setShowSearch(open => !open)
      }
    }
    window.addEventListener('keydown', onKeys)
    return () => window.removeEventListener('keydown', onKeys)
  }, [isMobile, openMobile])

  let content
  if (routeAccess(user.role, path) === 'forbidden') content = <Restricted />
  else if (path === '/') content = <Dashboard />
  else if (path === '/analytics') content = oldTicker || oldDirectory ? <div className="page"><LoadState loading error={null} /></div> : <Analytics />
  else if (path === '/screening') content = <Screening key={year ?? 'latest'} initialYear={year} />
  else if (path === '/compare') content = <Compare />
  else if (path === '/companies' || ticker) content = <Companies key={ticker ?? 'list'} ticker={ticker} />
  else if (path === '/watchlists' || listSegment) {
    content = <Watchlists key={listSegment ?? 'list'} id={listSegment ? Number(listSegment) : undefined} />
  }
  else if (path === '/alerts') content = <Alerts />
  else if (path === '/reports') content = <Reports userId={user.id} />
  else if (path === '/scoring') content = <Scoring />
  else if (path === '/bankruptcy') content = <Bankruptcy />
  else if (path === '/install') content = <InstallPage />
  else if (path === '/more') content = <div className="page"><PageHeading title="Thêm" /><div className="mobile-more-links">{sections.flatMap(section=>section.pages).filter(page=>!['/','/companies','/watchlists','/alerts'].includes(page.path)).map(page=><a key={page.path} href={'#'+page.path}>{page.label}<ArrowSquareOut size={16}/></a>)}<a href="#/install">Cài ứng dụng trên iPhone</a><Button variant="outline" onClick={()=>setShowAccount(true)}>Tài khoản và đổi mật khẩu</Button>{user.role==='admin'&&<a href="#/admin">Quản trị</a>}<Button variant="outline" disabled={logoutTask.busy} onClick={()=>void logoutTask.run(()=>logout())}><SignOut size={18}/>Đăng xuất</Button><Feedback {...logoutTask}/></div></div>
  else if (path === '/admin') content = <Admin />
  else content = <div className="page"><PageHeading title="Không tìm thấy trang" /><a className="text-link" href="#/">Về tổng quan <ArrowSquareOut size={14} /></a></div>

  return <>
    <a className="skip-link" href="#workspace-main" onClick={event => { event.preventDefault(); main.current?.focus() }}>Đến nội dung chính</a>
    <DeskSidebar path={path} connected={connected} user={user} onOpenAccount={() => setShowAccount(true)} />
    <SidebarInset className="workspace-shell">
      <header className="topbar">
        <div className="topbar-start">
          <SidebarTrigger className="icon-button" />
          <Separator orientation="vertical" className="toolbar-divider" />
          <Breadcrumb className="breadcrumbs" aria-label="Vị trí hiện tại">
            <BreadcrumbList>
              <BreadcrumbItem className="breadcrumb-parent"><BreadcrumbLink href="#/">Không gian làm việc</BreadcrumbLink></BreadcrumbItem>
              <BreadcrumbSeparator className="breadcrumb-parent" />
              {ticker ? <>
                <BreadcrumbItem><BreadcrumbLink href="#/companies">Doanh nghiệp</BreadcrumbLink></BreadcrumbItem>
                <BreadcrumbSeparator />
                <BreadcrumbItem><BreadcrumbPage>{ticker}</BreadcrumbPage></BreadcrumbItem>
              </> : listSegment ? <>
                <BreadcrumbItem><BreadcrumbLink href="#/watchlists">Danh sách theo dõi</BreadcrumbLink></BreadcrumbItem>
                <BreadcrumbSeparator />
                <BreadcrumbItem><BreadcrumbPage>Danh sách #{listSegment}</BreadcrumbPage></BreadcrumbItem>
              </> : (
                <BreadcrumbItem><BreadcrumbPage>{breadcrumb}</BreadcrumbPage></BreadcrumbItem>
              )}
            </BreadcrumbList>
          </Breadcrumb>
        </div>
        <div className="topbar-actions">
          <Button variant="outline" className="top-search" type="button" aria-label="Tìm doanh nghiệp" aria-haspopup="dialog" onClick={() => setShowSearch(true)}>
            <MagnifyingGlass size={17} aria-hidden /><span>Tìm mã doanh nghiệp</span><kbd>Ctrl K</kbd>
          </Button>
          {themeControl}
        </div>
      </header>
      {expiryWarning && <div className="session-notice" role="status">{expiryWarning}</div>}
      <main id="workspace-main" ref={main} tabIndex={-1}>
        <Suspense fallback={<div className="page"><LoadState loading error={null} /></div>}>
          <div key={user.id}>{content}</div>
        </Suspense>
      </main>
    </SidebarInset>
    <MobileNav path={path}/>
    <SearchDialog open={showSearch} onOpenChange={setShowSearch} />
    <AccountDialog open={showAccount} onOpenChange={setShowAccount} />
  </>
}
