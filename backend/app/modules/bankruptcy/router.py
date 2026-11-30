from fastapi import APIRouter,Depends,HTTPException,Request
from app.api.deps import get_current_user
from app.modules.audit.middleware import audit_action
from .schemas import BankruptcyInfo,BankruptcyRequest,BankruptcyResult
from .service import predict

router=APIRouter(prefix='/api/v1/bankruptcy',tags=['bankruptcy'],dependencies=[Depends(get_current_user)])


def get_release(request: Request):
    release=getattr(request.app.state,'bankruptcy_model',None)
    if release is None:
        raise HTTPException(503,'Mô hình phá sản chưa sẵn sàng. Các chức năng khác vẫn sử dụng được.')
    return release


@router.get('/model-info',response_model=BankruptcyInfo)
def model_info(request: Request):
    release=get_release(request)
    return {**release.metadata,**release.contract,'examples':release.examples,'metrics':release.metrics}


@router.post('/predict',response_model=BankruptcyResult)
@audit_action('bankruptcy.predict')
def predict_company(payload: BankruptcyRequest,request: Request):
    release=get_release(request)
    try:
        return predict(release,payload)
    except Exception:
        raise HTTPException(503,'Không thể chấm điểm hồ sơ. Vui lòng thử lại.') from None
