import {
  ArrowRight, ArrowsLeftRight, Bell, Calculator, CaretRight, ChartBar, ChartLineUp,
  Check, DownloadSimple, DotsNine, Gear, MagnifyingGlass, ShieldCheck, SignIn,
  SignOut, SlidersHorizontal, SquaresFour, Star, UserCircle, FileText,
} from '@phosphor-icons/react'
import { useEffect, useState, type ReactNode } from 'react'
import { Button } from '@/components/ui/button'
import { LoadState, PageHeading, Panel, KpiStrip } from '@/components/common'
import { HistoryChart, RiskBandStackedTrend } from '@/components/charts'
import { type User } from '@/lib/api'
import { count, percent } from '@/lib/format'
import { exposureRate } from '@/lib/risk'
import { safeNext } from '@/lib/mobile-access'
import { useRoute } from '@/lib/navigation'
import { useIsMobile } from '@/hooks/use-mobile'
import { usePublicOverview } from '@/lib/public-overview'
import { useInstallAvailability } from '@/pwa/use-install-availability'
import { PublicDesktopShell, PublicDesktopOverview } from '@/components/public-desktop'

export const mobilePages = [
  {path:'/',label:'Tổng quan',icon:SquaresFour}, {path:'/companies',label:'Tra cứu',icon:MagnifyingGlass},
  {path:'/watchlists',label:'Theo dõi',icon:Star}, {path:'/alerts',label:'Cảnh báo',icon:Bell},
  {path:'/more',label:'Thêm',icon:DotsNine},
]

export function MobileNav({path}: {path:string}) {
  return <nav className="mobile-bottom-nav" aria-label="Điều hướng trên điện thoại">{mobilePages.map(({path:href,label,icon:Icon}) => {
    const main = mobilePages.slice(0,4).some(page=>page.path==='/'?path==='/':path.startsWith(page.path))
    const active = href==='/'?path==='/':href==='/more'?!main:path.startsWith(href)
    return <a key={href} href={'#'+href} aria-current={active?'page':undefined}><Icon size={22} weight={active?'bold':'regular'} aria-hidden/><span>{label}</span></a>
  })}</nav>
}

export function MobileQuickActions() {
  return <nav className="mobile-quick-actions" aria-label="Công cụ phân tích nhanh">
    {[{path:'/companies',label:'Tra cứu',icon:MagnifyingGlass},{path:'/screening',label:'Sàng lọc',icon:SlidersHorizontal},
      {path:'/compare',label:'So sánh',icon:ArrowsLeftRight},{path:'/scoring',label:'Dự báo',icon:Calculator}].map(({path,label,icon:Icon}) =>
      <a key={path} href={'#'+path}><span><Icon size={23} aria-hidden/></span>{label}</a>)}
  </nav>
}

export function MobileRiskHero({year, alerts, loading, failed}: {year?:number; alerts?:number; loading?:boolean; failed?:boolean}) {
  return <section className="mobile-risk-hero mobile-only" aria-label="Tín hiệu trong danh mục quan tâm">
    <div className="mobile-hero-meta"><span>Danh mục quan tâm</span>{year&&<span>{year}</span>}</div><h2>Những tín hiệu cần chú ý</h2>
    <p className="mobile-hero-value"><strong>{loading?'…':failed||alerts==null?'—':count(alerts)}</strong><span>cảnh báo chưa xử lý</span></p>
    <p>Theo dõi thay đổi qua các kỳ báo cáo.</p><a href="#/alerts" className="mobile-hero-action">Xem cảnh báo <CaretRight size={17}/></a>
  </section>
}

export function LoginGate({next}: {next:string}) {
  return <div className="page mobile-gate-page"><div className="mobile-gate-icon"><ShieldCheck size={28}/></div>
    <PageHeading title="Cần đăng nhập" description="Không gian phân tích dành cho thành viên RiskDesk."/>
    <section className="desk-panel login-gate"><h2>Theo dõi những điều quan trọng</h2><p>Đăng nhập hoặc tạo tài khoản để theo dõi doanh nghiệp, nhận cảnh báo và sử dụng các công cụ phân tích.</p>
      <a className="mobile-primary-link" href={'#/login?next='+encodeURIComponent(safeNext(next))}>Đăng nhập <SignIn size={18}/></a>
      <a className="mobile-secondary-link" href={'#/register?next='+encodeURIComponent(safeNext(next))}>Tạo tài khoản</a></section>
    <a className="text-link" href="#/">Về tổng quan <ArrowRight size={16}/></a></div>
}

export function Introduction({onStart}: {onStart:()=>void}) {
  const {canInstall}=useInstallAvailability()
  return <main className="mobile-introduction"><div className="mobile-intro-brand"><img src="/icons/apple-touch-icon.png" width="44" height="44" alt=""/><strong>RiskDesk</strong></div>
    <div className="mobile-intro-content"><div className="mobile-intro-symbol"><ChartLineUp size={55} weight="light"/></div><p className="mobile-eyebrow">Phân tích doanh nghiệp</p>
      <h1>Hiểu rủi ro.<br/>Ở bất cứ đâu.</h1><p>Tra cứu thị trường, phân tích tài chính và theo dõi những doanh nghiệp bạn quan tâm.</p>
      <ul>{[{icon:ChartBar,text:'Tổng quan rủi ro thị trường Việt Nam'},{icon:SlidersHorizontal,text:'Biểu đồ tài chính và công cụ dự báo'},
        {icon:Bell,text:'Theo dõi và cảnh báo cho thành viên'}].map(({icon:Icon,text})=><li key={text}><span><Icon size={20}/></span>{text}</li>)}</ul></div>
    <div className="mobile-intro-footer"><Button className="desk-button" onClick={onStart}>Bắt đầu <ArrowRight size={18}/></Button>{canInstall&&<a href="#/install">Cài RiskDesk trên iPhone <DownloadSimple size={16}/></a>}</div>
  </main>
}

export function GuestWorkspace({header,desktopBrand,themeControl}: {header:ReactNode;desktopBrand:ReactNode;themeControl:ReactNode}) {
  const {path,params}=useRoute()
  const [started,setStarted]=useState(()=>{try{return localStorage.getItem('riskdesk-intro-seen')==='1'}catch{return false}})
  const mobile=useIsMobile()
  const {canInstall}=useInstallAvailability()
  useEffect(()=>{window.scrollTo(0,0)},[path])
  if (!mobile) return <PublicDesktopShell brand={desktopBrand} themeControl={themeControl}>{path==='/'?<PublicDesktopOverview/>:path==='/install'?<InstallPage/>:<LoginGate next={path+(params.size?'?'+params.toString():'')}/>}</PublicDesktopShell>
  if (mobile&&!started&&path==='/') return <Introduction onStart={()=>{window.scrollTo(0,0);setStarted(true);try{localStorage.setItem('riskdesk-intro-seen','1')}catch{/* optional preference */}}}/>
  return <div className="guest-workspace"><header className="guest-header">{header}
    <a className="mobile-header-link mobile-only" href="#/companies" aria-label="Tìm doanh nghiệp"><MagnifyingGlass size={22}/></a>
    <a className="mobile-header-link mobile-only" href="#/alerts" aria-label="Mở cảnh báo"><Bell size={22}/></a>
    <a className="text-link guest-sign-in" href="#/login" aria-label="Đăng nhập"><UserCircle className="mobile-only" size={23}/><span>Đăng nhập</span></a></header>
    <div className="guest-layout"><nav className="guest-desktop-nav" aria-label="Điều hướng chính">{mobilePages.map(page=><a key={page.path} href={'#'+page.path}>{page.label}</a>)}{canInstall&&<a href="#/install">Cài ứng dụng</a>}</nav>
      <main className="guest-main">{path==='/'?<PublicOverview/>:path==='/install'?<InstallPage/>:<LoginGate next={path+(params.size?'?'+params.toString():'')}/>}</main></div><MobileNav path={path}/></div>
}

function PublicOverview() {
  const data=usePublicOverview()
  const summary=data.data?.summary
  return <div className="page public-overview"><PageHeading title="Tổng quan thị trường" description="Cùng xem bức tranh rủi ro doanh nghiệp Việt Nam."/>
    {data.loading||data.error?<LoadState {...data}/>:data.data&&summary&&<>
      <section className="mobile-risk-hero mobile-only" aria-label="Tổng quan rủi ro thị trường"><div className="mobile-hero-meta"><span>Bức tranh thị trường</span><span>{summary.year}</span></div>
        <h2>Những tín hiệu cần chú ý</h2><p className="mobile-hero-value"><strong>{count(summary.risk_levels.high?.count??0)}</strong><span>doanh nghiệp rủi ro cao</span></p>
        <p>Trong {count(summary.total_companies)} doanh nghiệp có dự báo.</p><a href="#/companies" className="mobile-hero-action">Khám phá doanh nghiệp <CaretRight size={17}/></a></section>
      <KpiStrip items={[{key:'all',label:'Doanh nghiệp có dự báo',value:count(summary.total_companies),detail:'HOSE & HNX'},
        {key:'high',label:'Rủi ro cao',value:count(summary.risk_levels.high?.count??0),detail:percent(summary.risk_levels.high?.percent??0),tone:'high'},
        ...(['low','medium'] as const).map(key=>({key,label:{low:'Rủi ro thấp',medium:'Rủi ro trung bình'}[key],value:count(summary.risk_levels[key]?.count??0),detail:percent(summary.risk_levels[key]?.percent??0)}))]}/>
      <MobileQuickActions/>
      <Panel title="Xu hướng rủi ro" description="Tỷ lệ doanh nghiệp rủi ro cao theo năm tài chính" className="mobile-only mobile-public-trend">
        <HistoryChart label="Xu hướng tỷ lệ doanh nghiệp rủi ro cao" points={data.data.trend.items.map(row=>({year:row.year,value:exposureRate(row.high_risk_count,row.total_companies)}))}/></Panel>
      <Panel title="Diễn biến mức rủi ro"><RiskBandStackedTrend rows={data.data.trend.items.map(row=>({year:row.year,low:row.low_risk_count,medium:row.medium_risk_count,high:row.high_risk_count,total:row.total_companies}))}/></Panel>
    </>}
    <Panel title="Không gian phân tích của bạn" className="mobile-member-invitation"><ShieldCheck size={25}/><p>Đăng nhập để xem hồ sơ doanh nghiệp, so sánh chỉ tiêu, tạo danh sách theo dõi và xem cảnh báo.</p><a className="mobile-primary-link" href="#/login">Đăng nhập <ArrowRight size={17}/></a><a className="mobile-secondary-link" href="#/register">Tạo tài khoản</a></Panel>
  </div>
}

const toolItems=[
  {path:'/analytics',label:'Thị trường',description:'Độ phủ báo cáo và cơ cấu rủi ro',icon:ChartBar},
  {path:'/screening',label:'Sàng lọc',description:'Bộ lọc và điều kiện tài chính',icon:SlidersHorizontal},
  {path:'/compare',label:'So sánh',description:'Đối chiếu tối đa 4 doanh nghiệp',icon:ArrowsLeftRight},
  {path:'/scoring',label:'Dự báo từ số liệu',description:'Nhập báo cáo hoặc tỷ số VN',icon:Calculator},
  {path:'/bankruptcy',label:'Phá sản doanh nghiệp US',description:'Nhập tay, CSV và lịch sử nghiên cứu',icon:ShieldCheck},
  {path:'/reports',label:'Báo cáo',description:'PDF và Excel đã tạo',icon:FileText},
  {path:'/alerts?view=rules',label:'Quy tắc cảnh báo',description:'Thiết lập điều kiện theo dõi',icon:Bell},
]

export function MobileMore({user,onAccount,onLogout,busy,feedback}: {user:User;onAccount:()=>void;onLogout:()=>void;busy:boolean;feedback:ReactNode}) {
  const {standalone,canInstall}=useInstallAvailability()
  const mobile=useIsMobile()
  const showInstall=!standalone&&(!mobile||canInstall)
  const initials=user.full_name.trim().split(/\s+/).slice(-2).map(name=>name[0]?.toUpperCase()).join('')
  return <div className="page mobile-more-page"><PageHeading title="Không gian làm việc" description="Toàn bộ công cụ RiskDesk trên điện thoại."/>
    <button type="button" className="mobile-account-card" onClick={onAccount}><span className="mobile-monogram">{initials}</span><span><strong>{user.full_name}</strong><small>{user.role==='admin'?'Quản trị viên':'Thành viên'}</small></span><CaretRight size={19}/></button>
    <div className="mobile-menu-group">{toolItems.map(({path,label,description,icon:Icon})=><a key={path} href={'#'+path}><Icon size={21}/><span><strong>{label}</strong><small>{description}</small></span><CaretRight size={17}/></a>)}
      {user.role==='admin'&&<a href="#/admin"><Gear size={21}/><span><strong>Quản trị</strong><small>Tài khoản, mô hình và nhật ký</small></span><CaretRight size={17}/></a>}</div>
    <div className="mobile-menu-group">{showInstall&&<a href="#/install"><DownloadSimple size={21}/><span><strong>Cài RiskDesk lên iPhone</strong><small>Thêm vào màn hình chính</small></span><CaretRight size={17}/></a>}
      <button type="button" onClick={onAccount}><UserCircle size={21}/><span><strong>Tài khoản & giao diện</strong><small>Hồ sơ và mật khẩu</small></span><CaretRight size={17}/></button></div>
    <Button variant="outline" className="mobile-logout" disabled={busy} onClick={onLogout}><SignOut size={18}/>Đăng xuất</Button>{feedback}</div>
}

export function InstallPage() {
  const {standalone,canInstall,browser}=useInstallAvailability()
  if (standalone||!canInstall) return <div className="page install-page"><PageHeading title="Ứng dụng RiskDesk" description={standalone?'RiskDesk đang mở từ màn hình chính.':'Tiếp tục sử dụng RiskDesk trên trình duyệt hiện tại.'}/><Panel title={standalone?'Bạn đã ở trong ứng dụng':'Không gian phân tích của bạn'}><p>Tra cứu, phân tích và theo dõi doanh nghiệp trong cùng không gian làm việc.</p><a className="text-link" href="#/">Về tổng quan <ArrowRight size={16}/></a></Panel></div>
  const ios=browser==='ios-safari'
  const steps=ios?[['Mở bằng Safari','Mở link RiskDesk này trong trình duyệt Safari trên iPhone.'],['Nhấn Chia sẻ','Nhấn biểu tượng Chia sẻ trên thanh công cụ Safari.'],
    ['Thêm vào màn hình chính','Chọn “Thêm vào màn hình chính”, bật “Mở dưới dạng ứng dụng” nếu có, rồi nhấn “Thêm”.'],['Mở RiskDesk','Chạm biểu tượng RiskDesk trên màn hình chính để bắt đầu.']]:[['Mở trình đơn cài ứng dụng','Chọn biểu tượng cài ứng dụng trên thanh địa chỉ hoặc mở mục cài ứng dụng trong menu trình duyệt.'],['Xác nhận cài RiskDesk','Kiểm tra tên RiskDesk và xác nhận trong cửa sổ của trình duyệt.'],['Mở RiskDesk','Mở ứng dụng từ biểu tượng đã thêm trên thiết bị.']]
  return <div className="page install-page"><PageHeading title={ios?"Cài RiskDesk trên iPhone":"Cài ứng dụng RiskDesk"} description="Không gian phân tích, ngay trên màn hình chính."/>
    <section className="mobile-install-summary"><img src="/icons/apple-touch-icon.png" width="64" height="64" alt="Biểu tượng RiskDesk"/><div><strong>RiskDesk</strong><p>Phân tích doanh nghiệp</p><span><Check size={14}/>{ios?'Cài trực tiếp bằng Safari':'Cài từ trình duyệt đang dùng'}</span></div></section>
    <Panel title={ios?'Thêm vào màn hình chính':'Mở RiskDesk như một ứng dụng'}><ol className="mobile-install-steps">{steps.map(([title,description],index)=><li key={title}><span>{index+1}</span><div><strong>{title}</strong><p>{description}</p></div></li>)}</ol></Panel>
    <p className="mobile-install-note">Cần Wi-Fi hoặc dữ liệu di động để tải dữ liệu mới, đăng nhập và dùng chức năng tài khoản. Khi mất mạng, chỉ giao diện đã tải được mở lại.</p>
    {ios&&<a href="https://support.apple.com/guide/iphone/open-as-web-app-iphea86e5236/ios" target="_blank" rel="noreferrer" className="text-link">Hướng dẫn của Apple <ArrowRight size={16}/></a>}<a className="text-link" href="#/">Về tổng quan</a></div>
}
