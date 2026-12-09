/** Presentation only. Never render untrusted transport/exception details directly. */
const technical = /https?:\/\/|file:\/\/|[A-Z]:\\|\/(?:api|opt|home|usr|var|tmp)\/|localhost|máy chủ|cơ sở dữ liệu|bộ nhớ đệm|\b(?:API|endpoint|backend|frontend|server|database|SQL|Redis|Vercel|Git|commit|staging|production|cache|debug|TODO|traceback|stack trace|service.?worker|TypeError|SyntaxError|ReferenceError)\b|[a-z]+_[a-z_]+|\b(?:body|query|path)\./i
const fallback = 'Chưa thể hoàn tất thao tác. Hãy thử lại; nếu vẫn gặp lỗi, liên hệ quản trị viên.'

export function userErrorText(message: unknown, alternative = fallback): string {
  if (typeof message !== 'string') return alternative
  const text=message.trim()
  return text && text.length<=600 && /[À-ỹĐđ]/.test(text) && !technical.test(text) ? text : alternative
}

const statuses: Record<number,string> = {
  0:'Không thể kết nối. Kiểm tra Wi-Fi hoặc dữ liệu di động rồi thử lại.',
  400:'Chưa thể xử lý thông tin này. Kiểm tra dữ liệu đã nhập rồi thử lại.',
  401:'Phiên đăng nhập không hợp lệ hoặc đã hết hạn. Hãy đăng nhập lại.',
  403:'Tài khoản của bạn chưa có quyền thực hiện thao tác này. Liên hệ quản trị viên nếu cần hỗ trợ.',
  404:'Không tìm thấy nội dung này. Quay lại danh sách hoặc kiểm tra lựa chọn của bạn.',
  409:'Thông tin đã thay đổi hoặc bị trùng. Tải lại danh sách và kiểm tra trước khi thử lại.',
  422:'Có thông tin chưa hợp lệ. Kiểm tra các trường đã nhập rồi thử lại.',
  429:'Bạn thao tác quá nhanh. Vui lòng thử lại sau ít phút.',
  500:'Đang có sự cố, thao tác chưa hoàn tất. Hãy thử lại sau ít phút.',
  502:'Kết nối đang gián đoạn. Hãy thử lại sau ít phút.',
  503:'Tạm thời chưa thể phục vụ yêu cầu. Hãy thử lại sau ít phút.',
  504:'Thao tác mất nhiều thời gian hơn dự kiến. Kiểm tra kết quả trước khi thử lại.',
}
const known:Record<string,string>={
  'New password must differ from current password':'Mật khẩu mới phải khác mật khẩu hiện tại.',
  'Current password is incorrect':'Mật khẩu hiện tại không đúng. Hãy kiểm tra và nhập lại.',
  'Invalid or expired activation token':'Liên kết kích hoạt không hợp lệ hoặc đã hết hạn. Hãy yêu cầu quản trị viên cấp lại.',
  'Invalid or expired password reset token':'Liên kết đặt lại mật khẩu không hợp lệ hoặc đã hết hạn. Hãy gửi lại yêu cầu đặt lại mật khẩu.',
  'Another account change is in progress':'Tài khoản đang được cập nhật. Vui lòng chờ một lát rồi thử lại.',
}
const fieldNames:Record<string,string>={
  email:'Email',password:'Mật khẩu',current_password:'Mật khẩu hiện tại',new_password:'Mật khẩu mới',
  confirm_password:'Xác nhận mật khẩu',full_name:'Họ và tên',name:'Tên',ticker:'Mã doanh nghiệp',tickers:'Các mã doanh nghiệp',
  year:'Năm tài chính',fiscal_year:'Năm tài chính',report_year:'Năm báo cáo',features:'Các chỉ tiêu tài chính',ratios:'Các tỷ số tài chính',
  current:'Số liệu năm hiện tại',previous:'Số liệu năm trước',threshold:'Ngưỡng cảnh báo',exchange:'Sàn giao dịch',
  risk_level:'Mức rủi ro',filters:'Bộ lọc',conditions:'Điều kiện lọc',page:'Trang',page_size:'Số dòng mỗi trang',
}
function validationText(issue:unknown):string {
  if(typeof issue==='string')return userErrorText(issue,'')
  if(!issue||typeof issue!=='object')return ''
  const row=issue as {loc?:unknown;location?:unknown;type?:unknown;msg?:unknown;message?:unknown}
  const loc=Array.isArray(row.loc)?row.loc:Array.isArray(row.location)?row.location:[]
  const field=[...loc].reverse().map(String).map(key=>fieldNames[key]).find(Boolean)
  if(field)return row.type==='missing'?`Vui lòng nhập ${field.toLowerCase()}.`:`Kiểm tra thông tin ở mục “${field}”.`
  return userErrorText(row.msg??row.message,'')
}
export function httpErrorText(status:number,detail:unknown,retryAfter:string|null=null):string {
  const base=statuses[status]??fallback
  if(status===429&&retryAfter&&/^\d{1,7}$/.test(retryAfter.trim()))return `Bạn thao tác quá nhanh. Vui lòng thử lại sau ${retryAfter.trim()} giây.`
  if(typeof detail==='string'&&known[detail])return known[detail]
  // Authentication and infrastructure errors must not expose account existence or diagnostics.
  if([401,403,404].includes(status)||status>=500)return base
  const hint=Array.isArray(detail)?detail.slice(0,3).map(validationText).filter(Boolean).join(' '):userErrorText(detail,'')
  return hint?base+' '+hint:base
}

export const passwordHint='Ít nhất 8 ký tự và 2 ký tự khác nhau. Ký tự có dấu hoặc biểu tượng có thể làm giới hạn độ dài ngắn hơn.'
