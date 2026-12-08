import { CaretRight } from '@phosphor-icons/react'
import { RiskBadge, LoadState } from '@/components/common'
import { ScoreSparkline } from '@/components/charts'
import { isFinancialSector } from '@/components/company/helpers'
import { ScoreDelta } from '@/components/company/ScoreDelta'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { type Schema, query } from '@/lib/api'
import { useLoad } from '@/lib/async'
import { score } from '@/lib/format'
import { useSession } from '@/lib/session'

type Company = Schema<'CompanyDirectoryItem'>

export function MobileCompanyRows({items, selected, onCompare}: {items:Company[];selected?:string[];onCompare?:(ticker:string)=>void}) {
  return <div className="mobile-company-list">{!items.length?<p className="mobile-empty-result">Chưa có doanh nghiệp phù hợp với bộ lọc.</p>:items.map(row=><article className="mobile-company-entry" key={row.ticker}>
    <a className="mobile-company-row" href={'#/companies/'+encodeURIComponent(row.ticker)+query({year:row.latest_year})}>
      <span className="mobile-monogram" aria-hidden>{row.ticker.slice(0,2)}</span>
      <span className="mobile-company-info"><strong>{row.ticker}</strong><small>{row.name} · {row.exchange}</small>{row.latest_year!=null&&<small>Năm tài chính {row.latest_year}</small>}</span>
      <span className="mobile-company-value"><b>{score(row.latest_score)}</b>{isFinancialSector(row.entity_type)&&row.risk_level==null
        ? <Badge variant="outline" className="risk-badge unknown" title="Ngân hàng / Chứng khoán / Bảo hiểm — ngoài phạm vi mô hình phi tài chính">Ngoài phạm vi</Badge>
        : <RiskBadge level={row.risk_level}/>}</span>
    </a>
    {onCompare&&<div className="mobile-company-secondary"><ScoreSparkline points={row.recent_scores??[]} riskLevel={row.risk_level} ticker={row.ticker}/>
      <span className="mobile-company-delta"><small>Thay đổi YoY</small><ScoreDelta value={row.score_delta}/></span>
      <Button variant="outline" className="company-compare-btn" aria-label={(selected?.includes(row.ticker)?'Bỏ chọn ':'So sánh ')+row.ticker} aria-pressed={selected?.includes(row.ticker)??false}
        disabled={!selected?.includes(row.ticker)&&(selected?.length??0)>=4} onClick={()=>onCompare(row.ticker)}>{selected?.includes(row.ticker)?'Đã chọn':'+ So sánh'}</Button></div>}
  </article>)}</div>
}

export function MobileNotableCompanies() {
  const {api}=useSession()
  const result=useLoad('mobile-notable-companies',signal=>api<Schema<'CompanyList'>>('/api/v1/companies?page_size=3&sort_by=delta_desc',{signal}))
  return <section className="mobile-notable-companies"><header><h2>Doanh nghiệp đáng chú ý</h2><a href="#/companies">Xem tất cả <CaretRight size={14}/></a></header>
    {result.loading||result.error?<LoadState {...result}/>:<MobileCompanyRows items={result.data?.items??[]}/>}
  </section>
}
