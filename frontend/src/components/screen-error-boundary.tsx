import { Component, type ReactNode } from 'react'
import { Button } from '@/components/ui/button'

export class ScreenErrorBoundary extends Component<{children:ReactNode},{failed:boolean}> {
  state={failed:false}
  static getDerivedStateFromError(){return {failed:true}}
  componentDidCatch(error:Error){
    // Diagnostics stay in the developer console, without props, account data or request bodies.
    console.error('RiskDesk screen could not render',error)
  }
  render(){
    if(!this.state.failed)return this.props.children
    return <main className="screen-recovery" role="alert"><h1>Chưa thể hiển thị màn hình này</h1>
      <p>Hãy tải lại để thử mở RiskDesk. Nếu vẫn gặp lỗi, vui lòng liên hệ quản trị viên.</p>
      <p className="muted">Nội dung chưa lưu có thể bị mất khi tải lại.</p>
      <Button className="desk-button" onClick={()=>window.location.reload()}>Tải lại RiskDesk</Button>
    </main>
  }
}
