import { ArrowRight, Bell, Buildings, CaretRight, ChartLineUp, LockKey, ShieldCheck, SlidersHorizontal, UserPlus } from '@phosphor-icons/react'
import { useState, type ReactNode } from 'react'
import { KpiStrip, LoadState, Panel, Segmented } from '@/components/common'
import { HistoryChart, RiskBandStackedTrend } from '@/components/charts'
import { Progress } from '@/components/ui/progress'
import { count, percent, points } from '@/lib/format'
import { usePublicOverview } from '@/lib/public-overview'
import { exposureRate } from '@/lib/risk'
import { useRoute } from '@/lib/navigation'
import '@/styles/public-desktop.css'

export function PublicDesktopShell({brand,themeControl,children}: {brand:ReactNode;themeControl:ReactNode;children:ReactNode}) {
  const {path}=useRoute()
  return <div className="public-desktop-shell"><header className="public-desktop-header"><div className="public-desktop-header-inner">
    {brand}<nav aria-label="Điều hướng công khai">
      <a href="#/" aria-current={path==='/'?'page':undefined}>Tổng quan</a>
      <a href="#/companies" aria-current={path.startsWith('/companies')?'page':undefined}>Doanh nghiệp</a>
      <a href="#/more" aria-current={path==='/more'?'page':undefined}>Công cụ phân tích</a>
    </nav><div className="public-desktop-actions">{themeControl}<a className="public-login" href="#/login">Đăng nhập</a><a className="public-register" href="#/register"><UserPlus size={16}/>Đăng ký thành viên</a></div>
  </div></header><main className="public-desktop-main">{children}</main>
    <footer className="public-desktop-footer"><span>RiskDesk · Phân tích doanh nghiệp</span><span>Tín hiệu theo kỳ báo cáo, không phải giá thị trường thời gian thực.</span></footer>
  </div>
}

const tools=[
  {path:'/companies',title:'Hồ sơ doanh nghiệp',description:'Báo cáo tài chính, điểm dự báo và diễn biến qua các năm.',icon:Buildings},
  {path:'/screening',title:'Sàng lọc & so sánh',description:'Tìm doanh nghiệp theo chỉ tiêu và đối chiếu cùng kỳ.',icon:SlidersHorizontal},
  {path:'/scoring',title:'Phân tích & dự báo',description:'Nhập số liệu, xem kết quả và các yếu tố đóng góp.',icon:ChartLineUp},
  {path:'/watchlists',title:'Theo dõi & cảnh báo',description:'Quản lý danh sách riêng và những thay đổi cần chú ý.',icon:Bell},
]

export function PublicDesktopOverview() {
  const result=usePublicOverview()
  const [chart,setChart]=useState<'trend'|'bands'>('trend')
  const data=result.data
  const summary=data?.summary
  const previous=summary?.previous_year?.year
  return <div className="public-desktop-overview">
    <section className="public-desktop-intro"><div><h1>Tổng quan rủi ro doanh nghiệp</h1>
      <p>RiskDesk kết nối dữ liệu tài chính và tín hiệu dự báo, giúp bạn nhìn rõ sức khỏe doanh nghiệp niêm yết Việt Nam.</p>
      <div className="public-data-context"><span><ShieldCheck size={15}/>Dữ liệu tổng hợp công khai</span>{summary?.year&&<span>Năm tài chính {summary.year}</span>}<span>HOSE & HNX</span></div>
    </div><aside><LockKey size={19}/><div><strong>Mở rộng góc nhìn của bạn</strong><p>Hồ sơ, dự báo và danh sách theo dõi dành cho thành viên.</p><a href="#/register">Tạo tài khoản RiskDesk <ArrowRight size={15}/></a></div></aside></section>
    {result.loading||result.error?<LoadState {...result}/>:data&&summary&&<>
      <KpiStrip label="Tổng hợp rủi ro thị trường" items={[
        {key:'coverage',label:'Doanh nghiệp có dự báo',value:count(summary.total_companies),detail:previous?`${count(summary.previous_year?.total_companies??0)} doanh nghiệp trong năm ${previous}`:'Phạm vi dữ liệu mô hình'},
        ...(['high','medium','low'] as const).map(level=>({key:level,label:{high:'Rủi ro cao',medium:'Rủi ro trung bình',low:'Rủi ro thấp'}[level],
          value:count(summary.risk_levels[level]?.count??0),detail:`${percent(summary.risk_levels[level]?.percent??0)} doanh nghiệp có dự báo`,tone:level})),
      ]}/>
      <div className="public-desktop-analytics">
        <Panel title={chart==='trend'?'Diễn biến rủi ro':'Cơ cấu rủi ro qua các năm'} description={chart==='trend'?'Tỷ lệ doanh nghiệp thuộc nhóm rủi ro cao theo kỳ báo cáo.':'Tỷ trọng ba mức rủi ro trong tập doanh nghiệp đã có dự báo.'}
          className="public-trend-panel" action={<Segmented label="Biểu đồ tổng quan" value={chart} onChange={setChart} options={[{value:'trend',label:'Xu hướng'},{value:'bands',label:'Cơ cấu'}]}/> }>
          {chart==='trend'?<HistoryChart label="Tỷ lệ doanh nghiệp rủi ro cao theo năm" points={data.trend.items.map(row=>({year:row.year,value:exposureRate(row.high_risk_count,row.total_companies),count:row.high_risk_count,total:row.total_companies}))}/>
            :<RiskBandStackedTrend rows={data.trend.items.map(row=>({year:row.year,low:row.low_risk_count,medium:row.medium_risk_count,high:row.high_risk_count,total:row.total_companies}))} mode="percent" selectedYear={summary.year??undefined}/>}
          <div className="public-chart-context"><span>Năm tài chính {data.trend.items.at(0)?.year??'—'}–{data.trend.items.at(-1)?.year??'—'}</span><span>{summary.delta?.risk_levels.high?.percentage_points!=null&&previous!=null?`${points(summary.delta.risk_levels.high.percentage_points).replace(' đpt',' điểm phần trăm')} so với ${previous}`:'Chuỗi dữ liệu theo báo cáo tài chính'}</span></div>
        </Panel>
        <Panel title="Phân bố mức rủi ro" description={'Năm tài chính '+(summary.year??'mới nhất')} className="public-distribution-panel">
          <div className="public-distribution-total"><strong>{count(summary.total_companies)}</strong><span>doanh nghiệp có dự báo</span></div>
          <ul>{(['low','medium','high'] as const).map(level=><li key={level}>
            <div><span><i className={'legend-dot '+level}/>{{low:'Thấp',medium:'Trung bình',high:'Cao'}[level]}</span><span><b>{count(summary.risk_levels[level]?.count??0)}</b><small>{percent(summary.risk_levels[level]?.percent??0)}</small></span></div>
            <Progress className={'risk-progress '+level} value={summary.risk_levels[level]?.percent??0} aria-label={'Tỷ lệ doanh nghiệp mức '+{low:'Thấp',medium:'Trung bình',high:'Cao'}[level]}/>
          </li>)}</ul>
          <p>Phân loại theo mô hình RiskDesk, không phải xác suất phá sản thực tế.</p>
        </Panel>
      </div>
    </>}
    <section className="public-member-tools" aria-labelledby="public-member-title"><header><div><h2 id="public-member-title">Từ bức tranh thị trường đến phân tích của bạn</h2><p>Đăng nhập để mở hồ sơ chi tiết và sử dụng không gian làm việc cá nhân.</p></div><a href="#/login">Vào không gian làm việc <ArrowRight size={16}/></a></header>
      <div>{tools.map(({path,title,description,icon:Icon})=><a key={path} href={'#'+path}><Icon size={21}/><span><strong>{title}</strong><small>{description}</small></span><CaretRight size={16}/></a>)}</div>
    </section>
    <p className="public-analysis-note">Điểm dự báo là tín hiệu phân tích theo kỳ báo cáo, chưa hiệu chuẩn xác suất vỡ nợ và không phải khuyến nghị đầu tư.</p>
  </div>
}
