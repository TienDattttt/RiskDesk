import { Bell, Buildings, DotsThree, SquaresFour, Star } from '@phosphor-icons/react'
import { Button } from '@/components/ui/button'
import { LoadState, PageHeading, Panel, KpiStrip } from '@/components/common'
import { RiskBandStackedTrend } from '@/components/charts'
import { useLoad } from '@/lib/async'
import { request, type Schema } from '@/lib/api'
import { count, percent } from '@/lib/format'
import { safeNext } from '@/lib/mobile-access'
import { useRoute } from '@/lib/navigation'
import { useState, type ReactNode } from 'react'
import { useIsMobile } from '@/hooks/use-mobile'

export const mobilePages = [
  {path:'/',label:'Tổng quan',icon:SquaresFour}, {path:'/companies',label:'Doanh nghiệp',icon:Buildings},
  {path:'/watchlists',label:'Theo dõi',icon:Star}, {path:'/alerts',label:'Cảnh báo',icon:Bell},
  {path:'/more',label:'Thêm',icon:DotsThree},
]
export function MobileNav({path}: {path:string}) {
  return <nav className="mobile-bottom-nav" aria-label="Điều hướng trên điện thoại">{mobilePages.map(({path:href,label,icon:Icon}) => <a key={href} href={'#'+href} aria-current={(href==='/'?path==='/':path.startsWith(href))?'page':undefined}><Icon size={22}/><span>{label}</span></a>)}</nav>
}
export function LoginGate({next}: {next:string}) {
  return <section className="desk-panel login-gate"><h1>Cần đăng nhập</h1><p>Đăng nhập hoặc tạo tài khoản để theo dõi doanh nghiệp, nhận cảnh báo và sử dụng các công cụ phân tích.</p><a className="text-link" href={'#/login?next='+encodeURIComponent(safeNext(next))}>Đăng nhập</a><a className="text-link" href={'#/register?next='+encodeURIComponent(safeNext(next))}>Tạo tài khoản</a><a href="#/">Về tổng quan</a></section>
}
export function Introduction({onStart}: {onStart:()=>void}) {
  return <main className="mobile-introduction"><img src="/icons/apple-touch-icon.png" width="88" height="88" alt="RiskDesk"/><p>RISKDESK</p><h1>Hiểu doanh nghiệp.<br/>Chủ động trước rủi ro.</h1><p>Tra cứu thị trường, phân tích tài chính và theo dõi những doanh nghiệp bạn quan tâm.</p><ul><li>Tổng quan rủi ro thị trường Việt Nam</li><li>Biểu đồ tài chính và công cụ dự báo</li><li>Danh sách theo dõi và cảnh báo cho thành viên</li></ul><Button className="desk-button" onClick={onStart}>Bắt đầu</Button><a className="text-link" href="#/install">Cài RiskDesk trên iPhone</a></main>
}
export function GuestWorkspace({header}: {header:ReactNode}) {
  const {path,params}=useRoute()
  const [started,setStarted]=useState(()=>{try{return localStorage.getItem('riskdesk-intro-seen')==='1'}catch{return false}})
  const mobile = useIsMobile()
  if (mobile && !started && path==='/') return <Introduction onStart={()=>{setStarted(true);try{localStorage.setItem('riskdesk-intro-seen','1')}catch{/* optional preference */}}}/>
  return <div className="guest-workspace"><header className="guest-header">{header}<a className="text-link" href="#/login">Đăng nhập</a></header><div className="guest-layout"><nav className="guest-desktop-nav" aria-label="Điều hướng chính">{mobilePages.map(page=><a key={page.path} href={'#'+page.path}>{page.label}</a>)}<a href="#/install">Cài ứng dụng</a></nav><main className="guest-main">{path==='/'?<PublicOverview/>:path==='/install'?<InstallPage/>:<LoginGate next={path+(params.size?'?'+params.toString():'')}/>}</main></div><MobileNav path={path}/></div>
}
function PublicOverview() {
  const data=useLoad('public-overview',signal=>request<{summary:Schema<'Summary'>;trend:Schema<'Trend'>}>('/api/v1/public/overview',undefined,{signal}))
  return <div className="page"><PageHeading title="Tổng quan thị trường" description="Theo dõi bức tranh rủi ro tài chính doanh nghiệp niêm yết Việt Nam."/>{data.loading||data.error?<><LoadState {...data}/>{!!data.error&&<Button variant="outline" onClick={data.reload}>Thử lại</Button>}</>:data.data&&<>
    <KpiStrip items={[{key:'all',label:'Doanh nghiệp có dự báo',value:count(data.data.summary.total_companies)},{key:'year',label:'Năm tài chính',value:String(data.data.summary.year??'—')},...(['low','medium','high'] as const).map((key)=>({key,label:{low:'Rủi ro thấp',medium:'Rủi ro trung bình',high:'Rủi ro cao'}[key],value:count(data.data!.summary.risk_levels[key]?.count??0),detail:percent(data.data!.summary.risk_levels[key]?.percent??0)}))]}/>
    <Panel title="Diễn biến mức rủi ro"><RiskBandStackedTrend rows={data.data.trend.items.map(row=>({year:row.year,low:row.low_risk_count,medium:row.medium_risk_count,high:row.high_risk_count,total:row.total_companies}))}/></Panel>
  </>}<Panel title="Không gian phân tích của bạn"><p>Đăng nhập để xem hồ sơ doanh nghiệp, so sánh chỉ tiêu, tạo danh sách theo dõi và xem cảnh báo.</p><a className="text-link" href="#/login">Đăng nhập</a> · <a className="text-link" href="#/register">Tạo tài khoản</a></Panel></div>
}
export function InstallPage() {
  const installed=window.matchMedia('(display-mode: standalone)').matches || Boolean((navigator as Navigator & {standalone?:boolean}).standalone)
  return <div className="page install-page"><PageHeading title="Cài RiskDesk trên iPhone"/><Panel title={installed?'RiskDesk đã mở như ứng dụng':'Thêm RiskDesk vào màn hình chính'}><img src="/icons/apple-touch-icon.png" width="80" height="80" alt="Biểu tượng RiskDesk"/><ol><li>Mở link RiskDesk này bằng Safari.</li><li>Nhấn nút Chia sẻ.</li><li>Chọn “Thêm vào màn hình chính”, bật “Mở dưới dạng ứng dụng” nếu có, rồi nhấn “Thêm”.</li><li>Mở RiskDesk bằng biểu tượng trên màn hình chính.</li></ol><p>Cần kết nối Wi-Fi hoặc dữ liệu di động để tải dữ liệu mới, đăng nhập và sử dụng chức năng tài khoản. Khi mất mạng, chỉ giao diện đã tải được mở lại.</p><a href="https://support.apple.com/guide/iphone/open-as-web-app-iphea86e5236/ios" target="_blank" rel="noreferrer" className="text-link">Hướng dẫn của Apple</a></Panel><a className="text-link" href="#/">Về tổng quan</a></div>
}
