import { useEffect, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { confirmUpdate } from './update'

export function PwaStatus() {
  const [online,setOnline]=useState(navigator.onLine)
  const [waiting,setWaiting]=useState<ServiceWorker | null>(null)
  const [error,setError]=useState('')
  const reload=useRef(false)
  useEffect(()=>{
    const onOnline=()=>setOnline(navigator.onLine)
    window.addEventListener('online',onOnline);window.addEventListener('offline',onOnline)
    const onController=()=>{if(reload.current)location.reload()}
    let disposed=false
    let registration:ServiceWorkerRegistration|undefined
    const onUpdate=()=>{
      const worker=registration?.installing
      worker?.addEventListener('statechange',()=>{
        if(worker.state==='installed'&&navigator.serviceWorker.controller&&!disposed)setWaiting(registration?.waiting??worker)
      })
    }
    if(import.meta.env.PROD&&window.isSecureContext&&'serviceWorker' in navigator){
      navigator.serviceWorker.addEventListener('controllerchange',onController)
      void navigator.serviceWorker.register('/sw.js',{scope:'/',updateViaCache:'none'}).then(value=>{
        if(disposed)return
        registration=value
        if(value.waiting)setWaiting(value.waiting)
        value.addEventListener('updatefound',onUpdate)
        void value.update().catch(()=>{/* retry next visit */})
      }).catch(()=>{if(!disposed)setError('Chưa bật được chế độ mở lại khi mất mạng. Bạn vẫn có thể sử dụng trực tuyến.')})
    }
    return ()=>{
      disposed=true;window.removeEventListener('online',onOnline);window.removeEventListener('offline',onOnline)
      navigator.serviceWorker?.removeEventListener('controllerchange',onController)
      registration?.removeEventListener('updatefound',onUpdate)
    }
  },[])
  return <>{!online&&<div className="pwa-notice" role="status">Bạn đang ngoại tuyến. Cần kết nối mạng để tải dữ liệu và lưu thay đổi.</div>}{error&&<div className="pwa-notice" role="status">{error}<Button variant="ghost" onClick={()=>setError('')}>Đóng</Button></div>}{waiting&&<div className="pwa-notice" role="status">Có phiên bản RiskDesk mới.<Button variant="outline" onClick={()=>{
    confirmUpdate(waiting,()=>window.confirm('Cập nhật sẽ tải lại ứng dụng và có thể mất nội dung chưa lưu, bao gồm dữ liệu CSV đã nhập. Bạn đã lưu công việc và muốn cập nhật?'),()=>{reload.current=true})
  }}>Cập nhật ngay</Button><Button variant="ghost" onClick={()=>setWaiting(null)}>Để sau</Button></div>}</>
}
