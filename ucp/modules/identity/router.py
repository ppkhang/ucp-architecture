import uuid

from fastapi import APIRouter, Depends, Header, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

from ucp.common.errors import ErrorCode, UCPError
from ucp.modules.gateway.limiter import limiter
from ucp.modules.identity import service

router = APIRouter()


def current_agent(authorization: str | None = Header(None)) -> str:
    agent_id = service.authenticate(authorization)
    limiter.check_rate(agent_id)
    return agent_id


def own_agent(agent_id: uuid.UUID, me: str = Depends(current_agent)) -> str:
    if str(agent_id) != me:
        raise UCPError(ErrorCode.FORBIDDEN, "token belongs to another agent")
    return me


class AgentIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(None, max_length=2000)


class TokenIn(BaseModel):
    grant_type: str = Field(pattern="^api_key$")


class LinkIn(BaseModel):
    platform_id: str


@router.post("/v1/agents", status_code=201)
def register(body: AgentIn) -> dict:
    return service.register_agent(body.name, body.description)


@router.post("/v1/auth/token")
def token(body: TokenIn, request: Request, x_api_key: str | None = Header(None)):
    try:
        return service.issue_token(x_api_key)
    except UCPError as e:
        decoy = service.decoy_id(x_api_key) if e.code == ErrorCode.UNAUTHORIZED else None
        if not decoy:
            raise
        # A honeytoken answers exactly like a wrong key (ADR-012). The alert is written after the answer has gone out,
        # and the response is returned, not raised: a raised error would drop the task. The source is the connection's
        # address, never X-Forwarded-For (anyone can forge it); trusted proxies belong with the deploy step.
        response = JSONResponse(e.body(), status_code=e.status)
        response.background = BackgroundTask(service.record_hit, decoy, request.client.host if request.client else None)
        return response


@router.get("/v1/agents/{agent_id}/permissions")
def permissions(me: str = Depends(own_agent)) -> dict:
    return {"permissions": service.permissions(me)}


@router.post("/v1/agents/{agent_id}/links", status_code=201)
def create_link(body: LinkIn, me: str = Depends(own_agent)) -> dict:
    return service.start_link(me, body.platform_id)


@router.delete("/v1/agents/{agent_id}/links/{link_id}", status_code=204)
def delete_link(link_id: uuid.UUID, me: str = Depends(own_agent)) -> Response:
    service.unlink(me, str(link_id))
    return Response(status_code=204)
