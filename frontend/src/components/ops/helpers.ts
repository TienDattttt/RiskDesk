import type { Schema } from '../../lib/api.ts'
import { count, deltaScore, labels, metricLabel, number as formatNumber, score } from '../../lib/format.ts'
import { riskLabels, type RiskLevel } from '../../lib/risk.ts'

type JsonRecord = Record<string, unknown>
export type RiskTransition = 'low->high' | 'medium->high' | 'low->medium'
export const DEFAULT_RISK_TRANSITIONS: RiskTransition[] = ['low->high', 'medium->high']
export const ALL_RISK_TRANSITIONS: ReadonlyArray<{ value: RiskTransition; label: string }> = [
  { value: 'low->high', label: 'Thấp → Cao' },
  { value: 'medium->high', label: 'Trung bình → Cao' },
  { value: 'low->medium', label: 'Thấp → Trung bình' },
]

function asRecord(value: unknown): JsonRecord | null {
  return value && typeof value === 'object' && !Array.isArray(value) ? (value as JsonRecord) : null
}

function asFinite(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

export function formatAlertEvidence(payload: unknown): string {
  const rec = asRecord(payload)
  if (!rec) return '—'

  const ruleType = typeof rec.rule_type === 'string' ? rec.rule_type : ''
  const fiscalYear = asFinite(rec.fiscal_year)
  const currentScore = asFinite(rec.score)
  const prevScore = asFinite(rec.previous_score)
  const rawDelta = asFinite(rec.score_delta)
  const threshold = asFinite(rec.threshold)
  const prevLevel = typeof rec.previous_risk_level === 'string' ? (rec.previous_risk_level as RiskLevel) : null
  const nextLevel = typeof rec.risk_level === 'string' ? (rec.risk_level as RiskLevel) : null

  const computedDelta = rawDelta ?? (currentScore != null && prevScore != null ? currentScore - prevScore : null)
  const parts: string[] = []

  if (ruleType === 'missing_data' || (rec.score === null && currentScore == null)) {
    parts.push('Thiếu điểm')
  } else if (currentScore != null) {
    let scoreText = score(currentScore)
    if (prevLevel && nextLevel) {
      scoreText += ` (${riskLabels[prevLevel] ?? prevLevel} → ${riskLabels[nextLevel] ?? nextLevel})`
    } else if (computedDelta != null) {
      scoreText += ` (${deltaScore(computedDelta)})`
    }
    parts.push(scoreText)
  }

  if (threshold != null) {
    parts.push(ruleType === 'score_change' ? 'Ngưỡng biến động ±' + score(threshold) : 'Ngưỡng ' + score(threshold))
  }
  if (fiscalYear != null) {
    parts.push('Năm ' + fiscalYear)
  }

  return parts.length ? parts.join(' · ') : '—'
}

const TRANSITION_LABELS: Record<string, string> = {
  'low->high': 'Thấp → Cao',
  'medium->high': 'TB → Cao',
  'low->medium': 'Thấp → TB',
}

export function formatRuleCondition(rule: Pick<Schema<'RuleResponse'>, 'rule_type' | 'config'>): string {
  const cfg = asRecord(rule.config) ?? {}
  const threshold = asFinite(cfg.threshold)
  const direction = cfg.direction === 'increase' ? 'Tăng' : 'Thay đổi'

  switch (rule.rule_type) {
    case 'score_threshold':
      return threshold != null ? `Điểm > ${score(threshold)}` : 'Điểm vượt ngưỡng'
    case 'score_change':
      return threshold != null ? `${direction} > ${score(threshold)}` : 'Điểm thay đổi'
    case 'risk_level_change': {
      const transitions = Array.isArray(cfg.transitions)
        ? cfg.transitions.filter((t): t is string => typeof t === 'string').map(t => TRANSITION_LABELS[t] ?? t)
        : []
      return transitions.length ? `Chuyển bậc (${transitions.join(', ')})` : 'Mức rủi ro tăng lên cao'
    }
    case 'missing_data':
      return 'Thiếu điểm trong danh sách'
    default:
      return rule.rule_type
  }
}

export type ExtractedModelMetrics = {
  ap: number | null
  rocAuc: number | null
  precision: number | null
  recall: number | null
  f1: number | null
  f2: number | null
  n: number | null
  positives: number | null
}

export function extractModelMetrics(metrics: unknown): ExtractedModelMetrics {
  const rec = asRecord(metrics)
  if (!rec) {
    return { ap: null, rocAuc: null, precision: null, recall: null, f1: null, f2: null, n: null, positives: null }
  }
  return {
    ap: asFinite(rec.AP ?? rec.average_precision),
    rocAuc: asFinite(rec.ROC_AUC ?? rec.roc_auc),
    precision: asFinite(rec.precision),
    recall: asFinite(rec.recall),
    f1: asFinite(rec.F1 ?? rec.f1),
    f2: asFinite(rec.F2 ?? rec.f2),
    n: asFinite(rec.n),
    positives: asFinite(rec.positives),
  }
}

export function featureCountFromModel(featureNames: unknown): number | null {
  if (Array.isArray(featureNames)) return featureNames.length
  return null
}

export function isRuleType(value: unknown): value is Schema<'RuleType'> {
  return value === 'score_threshold'
    || value === 'score_change'
    || value === 'risk_level_change'
    || value === 'missing_data'
}

export function parseRuleType(value: unknown, fallback: Schema<'RuleType'> = 'score_threshold'): Schema<'RuleType'> {
  return isRuleType(value) ? value : fallback
}

export function isSeverity(value: unknown): value is Schema<'Severity'> {
  return value === 'info' || value === 'warning' || value === 'critical'
}

export function isRiskTransition(value: unknown): value is RiskTransition {
  return value === 'low->high' || value === 'medium->high' || value === 'low->medium'
}

export type ExtractedRuleConfig = {
  threshold: number | null
  severity: Schema<'Severity'>
  direction: 'absolute' | 'increase'
  transitions: RiskTransition[]
}

export function extractRuleConfig(config: unknown): ExtractedRuleConfig {
  const rec = asRecord(config)
  const threshold = asFinite(rec?.threshold)
  const severity = isSeverity(rec?.severity) ? rec.severity : 'warning'
  const direction = rec?.direction === 'increase' ? 'increase' : 'absolute'
  const rawTransitions = Array.isArray(rec?.transitions) ? rec.transitions.filter(isRiskTransition) : []
  const transitions = rawTransitions.length ? [...new Set(rawTransitions)] : [...DEFAULT_RISK_TRANSITIONS]
  return { threshold, severity, direction, transitions }
}

export type BatchJobResult = {
  runPurpose: string | null
  modelVersion: string | null
  year: number | null
  totalCompanies: number | null
  scored: number | null
  skipped: number | null
  ineligibleEntity: number | null
  errors: number | null
  alertsCreated: number | null
}

function asStringOrNull(value: unknown): string | null {
  return typeof value === 'string' && value.trim() ? value : null
}

export function extractBatchJobResult(result: unknown): BatchJobResult | null {
  const rec = asRecord(result)
  if (!rec) return null
  return {
    runPurpose: asStringOrNull(rec.run_purpose),
    modelVersion: asStringOrNull(rec.model_version),
    year: asFinite(rec.year),
    totalCompanies: asFinite(rec.total_companies),
    scored: asFinite(rec.scored),
    skipped: asFinite(rec.skipped),
    ineligibleEntity: asFinite(rec.ineligible_entity),
    errors: asFinite(rec.errors),
    alertsCreated: asFinite(rec.alerts_created),
  }
}

export const AUDIT_ACTION_LABELS: Record<string, string> = {
  // Auth & Users
  login: 'Đăng nhập',
  register: 'Đăng ký tài khoản',
  'auth.logout': 'Đăng xuất',
  'auth.change_password': 'Đổi mật khẩu',
  'auth.activate_invite': 'Kích hoạt tài khoản qua liên kết mời',
  'auth.forgot_password': 'Yêu cầu đặt lại mật khẩu',
  'auth.reset_password': 'Đặt lại mật khẩu',
  'user.update_profile': 'Cập nhật hồ sơ cá nhân',
  'user.list_assignable': 'Xem danh sách nhân sự phân công',
  // Admin: Users, Audit, Models, Jobs
  'admin.user.list': 'Xem danh sách tài khoản',
  'admin.user.create': 'Tạo tài khoản',
  'admin.user.reissue_invite': 'Cấp lại liên kết kích hoạt',
  'admin.user.reset_link': 'Yêu cầu khôi phục mật khẩu',
  'admin.user.update': 'Cập nhật tài khoản',
  'admin.user.delete': 'Vô hiệu hóa tài khoản',
  'admin.user.reactivate': 'Kích hoạt lại tài khoản',
  'admin.user.provision': 'Khởi tạo quản trị viên',
  'cli.user.reset_password': 'Đặt lại mật khẩu bởi quản trị viên',
  'admin.audit_log.list': 'Tra cứu nhật ký hệ thống',
  'admin.model_version.list': 'Xem phiên bản mô hình',
  'admin.model_version.promote': 'Sử dụng phiên bản mô hình',
  'admin.model_version.rollback': 'Hoàn tác phiên bản mô hình',
  'admin.job.batch_scoring': 'Gửi tác vụ chấm điểm theo lô',
  'admin.job.status': 'Tra trạng thái tác vụ',
  batch_scoring: 'Hoàn tất chấm điểm theo lô',
  // Watchlist
  'watchlist.create': 'Tạo danh sách theo dõi',
  'watchlist.update': 'Cập nhật danh sách theo dõi',
  'watchlist.delete': 'Xóa danh sách theo dõi',
  'watchlist_item.create': 'Thêm mã vào danh sách theo dõi',
  'watchlist_item.update': 'Cập nhật mã theo dõi',
  'watchlist_item.delete': 'Xóa mã khỏi danh sách theo dõi',
  'watchlist.create_watchlist': 'Tạo danh sách theo dõi (lỗi)',
  'watchlist.list_watchlists': 'Xem danh sách theo dõi (lỗi)',
  'watchlist.list_assigned': 'Xem mục được phân công (lỗi)',
  'watchlist.get_watchlist': 'Xem chi tiết danh sách theo dõi (lỗi)',
  'watchlist.ack_view': 'Đánh dấu đã xem danh sách (lỗi)',
  'watchlist.update_watchlist': 'Cập nhật danh sách theo dõi (lỗi)',
  'watchlist.delete_watchlist': 'Xóa danh sách theo dõi (lỗi)',
  'watchlist.add_watchlist_item': 'Thêm mã theo dõi (lỗi)',
  'watchlist.update_watchlist_item': 'Cập nhật mã theo dõi (lỗi)',
  'watchlist.delete_watchlist_item': 'Xóa mã theo dõi (lỗi)',
  'watchlist.get_watchlist_changes': 'Xem thay đổi danh sách (lỗi)',
  // Alerts & Rules
  'rule.create': 'Tạo quy tắc cảnh báo',
  'rule.update': 'Cập nhật quy tắc cảnh báo',
  'rule.delete': 'Xóa quy tắc cảnh báo',
  'alert.read': 'Đánh dấu đã đọc cảnh báo',
  'alert.ack': 'Xác nhận xử lý cảnh báo',
  'alert.assign': 'Phân công cảnh báo',
  'alert.create_rule': 'Tạo quy tắc cảnh báo (lỗi)',
  'alert.list_rules': 'Xem quy tắc cảnh báo (lỗi)',
  'alert.patch_rule': 'Cập nhật quy tắc cảnh báo (lỗi)',
  'alert.delete_rule': 'Xóa quy tắc cảnh báo (lỗi)',
  'alert.summary': 'Xem tổng quan cảnh báo (lỗi)',
  'alert.inbox': 'Xem hộp thư cảnh báo (lỗi)',
  'alert.acknowledge': 'Xác nhận cảnh báo (lỗi)',
  'alert.mark_read': 'Đánh dấu đọc cảnh báo (lỗi)',
  // Screening views
  'view.create': 'Lưu bộ lọc sàng lọc',
  'view.update': 'Cập nhật bộ lọc sàng lọc',
  'view.delete': 'Xóa bộ lọc sàng lọc',
  'screening.options': 'Lấy tùy chọn sàng lọc (lỗi)',
  'screening.ranking': 'Xem xếp hạng sàng lọc (lỗi)',
  'screening.filter': 'Lọc doanh nghiệp (lỗi)',
  'screening.create_view': 'Lưu bộ lọc (lỗi)',
  'screening.list_views': 'Xem bộ lọc đã lưu (lỗi)',
  'screening.update_view': 'Cập nhật bộ lọc (lỗi)',
  'screening.run_view': 'Chạy bộ lọc đã lưu (lỗi)',
  'screening.delete_view': 'Xóa bộ lọc (lỗi)',
  // Reports
  'report.create': 'Tạo báo cáo',
  'report.download': 'Tải tệp báo cáo',
  'report.delete': 'Xóa báo cáo',
  'report.company_report': 'Xuất PDF doanh nghiệp (lỗi)',
  'report.watchlist_report': 'Xuất Excel danh sách theo dõi (lỗi)',
  'report.screening_report': 'Xuất Excel sàng lọc (lỗi)',
  'report.bankruptcy_report': 'Xuất PDF phá sản US (lỗi)',
  'report.list_reports': 'Xem danh sách báo cáo (lỗi)',
  'report.download_report': 'Tải tệp báo cáo (lỗi)',
  'report.delete_report': 'Xóa báo cáo (lỗi)',
  // Inference & Bankruptcy
  predict: 'Chấm điểm rủi ro VN',
  'bankruptcy.predict': 'Chấm điểm phá sản US',
  'bankruptcy.predict_batch': 'Chấm điểm phá sản US theo lô',
  'bankruptcy.list_assessments': 'Xem lịch sử phá sản US',
  'bankruptcy.get_assessment': 'Xem chi tiết hồ sơ phá sản US',
  'bankruptcy.delete_assessment': 'Xóa hồ sơ phá sản US',
}

export const AUDIT_ACTION_OPTIONS: ReadonlyArray<{ value: string; label: string }> = [
  'login',
  'register',
  'auth.logout',
  'auth.change_password',
  'auth.activate_invite',
  'auth.forgot_password',
  'auth.reset_password',
  'user.update_profile',
  'admin.user.create',
  'admin.user.reissue_invite',
  'admin.user.reset_link',
  'admin.user.update',
  'admin.user.delete',
  'admin.user.reactivate',
  'admin.user.list',
  'admin.audit_log.list',
  'admin.model_version.list',
  'admin.model_version.promote',
  'admin.model_version.rollback',
  'admin.job.batch_scoring',
  'admin.job.status',
  'batch_scoring',
  'watchlist.create',
  'watchlist.update',
  'watchlist.delete',
  'watchlist_item.create',
  'watchlist_item.update',
  'watchlist_item.delete',
  'rule.create',
  'rule.update',
  'rule.delete',
  'alert.read',
  'alert.ack',
  'alert.assign',
  'view.create',
  'view.update',
  'view.delete',
  'report.create',
  'report.download',
  'report.delete',
  'predict',
  'bankruptcy.predict',
  'bankruptcy.predict_batch',
  'bankruptcy.delete_assessment',
].map(value => ({ value, label: AUDIT_ACTION_LABELS[value] ?? value }))

const AUDIT_ENTITY_LABELS: Record<string, string> = {
  user: 'Tài khoản',
  model_version: 'Phiên bản mô hình',
  watchlist: 'Danh sách theo dõi',
  watchlist_item: 'Mã theo dõi',
  alert: 'Cảnh báo',
  alert_rule: 'Quy tắc cảnh báo',
  report: 'Báo cáo',
  screening_view: 'Bộ lọc lưu',
  audit_log: 'Nhật ký',
  job: 'Tác vụ nền',
  endpoint: 'Điểm truy cập API',
}

const AUDIT_KEY_LABELS: Record<string, string> = {
  id: 'Mã bản ghi',
  email: 'Email',
  full_name: 'Họ tên',
  role: 'Vai trò',
  is_active: 'Đang hoạt động',
  created_at: 'Ngày tạo',
  version: 'Phiên bản',
  model_version: 'Phiên bản mô hình',
  model_family: 'Họ mô hình',
  stage: 'Giai đoạn',
  from_stage: 'Từ giai đoạn',
  to_stage: 'Sang giai đoạn',
  rolled_back_from: 'Hoàn tác từ bản',
  artifact_sha256: 'Mã băm SHA-256',
  name: 'Tên',
  description: 'Mô tả',
  ticker: 'Mã chứng khoán',
  status: 'Trạng thái',
  note: 'Ghi chú',
  assigned_to: 'Phụ trách',
  rule_type: 'Loại quy tắc',
  scope: 'Phạm vi',
  threshold: 'Ngưỡng',
  severity: 'Mức độ',
  direction: 'Chiều thay đổi',
  year: 'Năm tài chính',
  fiscal_year: 'Năm tài chính',
  overwrite: 'Ghi đè điểm cũ',
  run_purpose: 'Chế độ chạy',
  total_companies: 'Tổng doanh nghiệp',
  scored: 'Đã chấm điểm',
  skipped: 'Bỏ qua',
  ineligible_entity: 'Ngoài phạm vi',
  errors: 'Số lỗi',
  alerts_created: 'Cảnh báo mới',
  task_id: 'Mã tác vụ',
  result_count: 'Số kết quả',
  snapshot_id: 'Mã ảnh chụp',
  filters: 'Bộ lọc áp dụng',conditions:'Điều kiện',operator:'Phép so sánh',value:'Giá trị',values:'Các giá trị',min:'Tối thiểu',max:'Tối đa',match:'Cách khớp',exchange:'Sàn giao dịch',transitions:'Chuyển mức rủi ro',risk_levels:'Các mức rủi ro',
  method: 'Phương thức',
  endpoint: 'Đường dẫn',
  status_code: 'Mã phản hồi',
  duration_ms: 'Thời gian xử lý (ms)',
  client_ip: 'Địa chỉ IP',
  report_type: 'Loại báo cáo',
  report_id: 'Mã báo cáo',
  watchlist_id: 'Mã danh sách',
  company_id: 'Mã doanh nghiệp',
}

export function formatAuditAction(action: string): string {
  return AUDIT_ACTION_LABELS[action] ?? 'Thao tác khác'
}

export function formatAuditEntity(entityType: string): string {
  return AUDIT_ENTITY_LABELS[entityType] ?? 'Đối tượng khác'
}

function formatAuditKeyLabel(key: string): string {
  return AUDIT_KEY_LABELS[key] ?? labels[key] ?? 'Thông tin bổ sung'
}

export type AuditFormattedRow = {
  sourceKey: string
  key: string
  value: string
}

const auditValues:Record<string,string>={
  gt:'Lớn hơn',gte:'Lớn hơn hoặc bằng',lt:'Nhỏ hơn',lte:'Nhỏ hơn hoặc bằng',eq:'Bằng',
  between:'Trong khoảng',in:'Thuộc danh sách',and:'Tất cả điều kiện',or:'Bất kỳ điều kiện',
  production:'Đang sử dụng',staging:'Chạy thử',archived:'Lưu trữ',shadow:'Chạy đối chiếu',
  SUCCESS:'Hoàn tất',FAILURE:'Không hoàn tất',PENDING:'Đang chờ',STARTED:'Đang thực hiện',
}
function formatAuditValue(value: unknown): string {
  if (value === null || value === undefined) return '—'
  if (typeof value === 'boolean') return value ? 'Có' : 'Không'
  if (typeof value === 'number') return Number.isInteger(value) ? count(value) : formatNumber(value)
  if (typeof value === 'string') return (Object.hasOwn(auditValues,value) ? auditValues[value] : undefined) ?? (Object.hasOwn(labels,value) ? labels[value] : undefined) ?? (value || '—')
  if (Array.isArray(value)) return value.map(formatAuditValue).join(' · ')
  return Object.entries(value as JsonRecord).map(([key,item])=>formatAuditKeyLabel(key)+': '+formatAuditValue(item)).join(' · ')
}

export function formatAuditPayloadEntries(payload: unknown): AuditFormattedRow[] {
  const rec = asRecord(payload)
  if (!rec) return []

  const rows: AuditFormattedRow[] = []
  const before = asRecord(rec.before)
  const after = asRecord(rec.after)

  if (before || after) {
    const keys = [...new Set([...Object.keys(before ?? {}), ...Object.keys(after ?? {})])]
    for (const key of keys) {
      const prev = before?.[key]
      const next = after?.[key]
      const label = formatAuditKeyLabel(key)
      if (before && after) {
        const changed = JSON.stringify(prev) !== JSON.stringify(next)
        rows.push({
          sourceKey: key,
          key: label,
          value: changed ? `${formatAuditValue(prev)} → ${formatAuditValue(next)}` : formatAuditValue(next),
        })
      } else {
        rows.push({ sourceKey: key, key: label, value: formatAuditValue(after ? next : prev) })
      }
    }
    for (const [key, val] of Object.entries(rec)) {
      if (key !== 'before' && key !== 'after') {
        rows.push({ sourceKey: key, key: formatAuditKeyLabel(key), value: formatAuditValue(val) })
      }
    }
    return rows
  }

  for (const [key, val] of Object.entries(rec)) {
    rows.push({ sourceKey: key, key: formatAuditKeyLabel(key), value: formatAuditValue(val) })
  }
  return rows
}
