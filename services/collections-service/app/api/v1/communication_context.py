"""Version 1 read-only contract for Communications. No case mutation or contact ownership."""
import uuid

from fastapi import APIRouter, Depends, Request
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from app.api.deps import bearer, get_app_ctx
from app.application import case_service, queries
from app.application.common import AppContext
from app.core.database import get_db
from app.core.exceptions import Forbidden, Unauthenticated, UpstreamUnavailable
from app.core.security import InvalidToken
from app.schemas.cases import PtpOut, case_out

router = APIRouter(tags=['Internal communications contract'])

@router.get('/internal/communication-context/{case_id}')
def context(case_id: uuid.UUID, request: Request, creds: HTTPAuthorizationCredentials | None = Depends(bearer),
            app: AppContext = Depends(get_app_ctx), db: Session = Depends(get_db)):
    if creds is None or request.app.state.tokens is None:
        raise Unauthenticated('Service authentication required')
    try:
        claims = request.app.state.tokens.verify(creds.credentials)
    except InvalidToken:
        raise Unauthenticated('Invalid service token') from None
    if claims['sub'] not in app.settings.communication_service_subjects:
        raise Forbidden('Communications service identity required')
    case = case_service.get_case(db, case_id)
    # Refresh only the returned financial view from the authoritative banking adapter.
    # No Collections records are changed by this contract.
    business_date = app.clock.business_date()
    snapshot = app.banking.get_account_snapshot(case.account_id, business_date)
    if snapshot is None:
        raise UpstreamUnavailable('Authoritative account context unavailable')
    result = case_out(case).model_dump(mode='json')
    result['financial'].update(dpd=snapshot.dpd, overdue_amount=str(snapshot.overdue_amount), bucket=snapshot.bucket,
                               financial_as_of=business_date.isoformat())
    result['call_interactions'] = [{'interaction_id': str(i.interaction_id), 'channel': i.channel}
        for i in queries.detail_parts(db, case)['interactions'] if i.channel in {'CALL_INBOUND', 'CALL_OUTBOUND'}]
    result['ptps'] = [PtpOut.model_validate(p).model_dump(mode='json') for p in queries.detail_parts(db, case)['ptps']]
    result['payment_due_date'] = snapshot.oldest_unpaid_due_date.isoformat() if snapshot.oldest_unpaid_due_date else None
    result['business_date'] = business_date.isoformat()
    result['schema_version'] = 1
    return result
