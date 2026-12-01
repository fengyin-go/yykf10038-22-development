"""样本查借/移库流转 API：可借阅检索、查借单与移库单办理、科研跟踪采纳。

前缀 /api/sample-circulation 固定路径，须在通用资源路由之前注册，
否则会被 /api/{module} 动态路由抢先匹配（见 routers/__init__.py）。
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app import circulation as circ
from app.circulation import CirculationError

router = APIRouter(prefix="/api/sample-circulation", tags=["样本查借流转"])


class LoanCreate(BaseModel):
    sample_id: int
    station: str = Field(description="办理查借的站点，须与样本当前保管点一致")
    applicant: str
    project_id: int
    remark: str = ""


class TransferCreate(BaseModel):
    sample_id: int
    from_station: str = Field(description="调出站点，须为实物当前保管点")
    to_station: str = Field(description="调入站点，签收后获准发放")
    custodian: str = Field(description="调出站授权保管员")
    remark: str = ""


class StationAction(BaseModel):
    station: str = Field(description="实际办理站点")
    custodian: str = Field(description="办理站点的授权保管员")


def _handle(fn, *args):
    """统一捕获领域规则违例，转为带业务状态码的 HTTP 异常。"""
    try:
        return fn(*args)
    except CirculationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get("/available")
def get_available(sample_no: str = "", station: str = "") -> dict:
    """检索真正仍有实物、仍可借阅的样本；同编号样本按站点分别返回。"""
    items = circ.available_samples(sample_no=sample_no, station=station)
    return {
        "ok": True,
        "message": f"检索到 {len(items)} 份在库可借阅样本",
        "items": items,
        "total": len(items),
    }


@router.get("/samples/{sample_id}")
def get_sample_detail(sample_id: int) -> dict:
    """样本档案回查：当前/历史归属、只追加保管轨迹、关联查借单与移库单。"""
    detail = _handle(circ.sample_detail, sample_id)
    return {"ok": True, "message": "样本档案回查完成", **detail}


@router.get("/loans")
def get_loans(station: str = "", status: str = "") -> dict:
    """查借单回查：可按申请站点与状态筛选历史申请。"""
    items = circ.list_loans(station=station, status=status)
    return {"ok": True, "message": f"共 {len(items)} 张样本查借单", "items": items}


@router.post("/loans")
def post_loan(payload: LoanCreate) -> dict:
    """新增样本查借单：科研合作成员在记录当前所属站点办理。"""
    loan = _handle(
        circ.create_loan,
        payload.sample_id,
        payload.station,
        payload.applicant,
        payload.project_id,
        payload.remark,
    )
    return {"ok": True, "message": "样本查借单已登记", "loan": loan}


@router.post("/loans/{loan_id}/accept")
def post_accept_loan(loan_id: int, payload: StationAction) -> dict:
    """站点受理查借单。"""
    loan = _handle(circ.accept_loan, loan_id, payload.station, payload.custodian)
    return {"ok": True, "message": f"查借单#{loan_id}已受理", "loan": loan}


@router.post("/loans/{loan_id}/issue")
def post_issue_loan(loan_id: int, payload: StationAction) -> dict:
    """登记实际发放签字：同一实物只允许一个站点实际签出。"""
    loan = _handle(circ.issue_loan, loan_id, payload.station, payload.custodian)
    return {"ok": True, "message": f"查借单#{loan_id}实物已发放", "loan": loan}


@router.get("/transfers")
def get_transfers(status: str = "") -> dict:
    """移库单回查。"""
    items = circ.list_transfers(status=status)
    return {"ok": True, "message": f"共 {len(items)} 张移库单", "items": items}


@router.post("/transfers")
def post_transfer(payload: TransferCreate) -> dict:
    """登记移库单：调出站凭实物保管资格提交，与查借单可同时在办。"""
    transfer = _handle(
        circ.create_transfer,
        payload.sample_id,
        payload.from_station,
        payload.to_station,
        payload.custodian,
        payload.remark,
    )
    return {"ok": True, "message": f"移库单#{transfer['id']}已登记", "transfer": transfer}


@router.post("/transfers/{transfer_id}/accept")
def post_accept_transfer(transfer_id: int, payload: StationAction) -> dict:
    """调出站受理移库单。"""
    transfer = _handle(
        circ.accept_transfer, transfer_id, payload.station, payload.custodian
    )
    return {"ok": True, "message": f"移库单#{transfer_id}已受理", "transfer": transfer}


@router.post("/transfers/{transfer_id}/receive")
def post_receive_transfer(transfer_id: int, payload: StationAction) -> dict:
    """调入站签收移库：保管点变更、归属站点不变，签收后获准发放。"""
    transfer = _handle(
        circ.receive_transfer, transfer_id, payload.station, payload.custodian
    )
    return {"ok": True, "message": f"移库单#{transfer_id}已签收", "transfer": transfer}


@router.get("/research/{project_id}/track")
def get_research_track(project_id: int) -> dict:
    """只读回查跟踪进度：未发放或仅有移库签收的样本显示待补。"""
    result = _handle(circ.research_track, project_id)
    return {"ok": True, "message": "跟踪进度回查完成", **result}


@router.post("/research/{project_id}/track")
def post_research_track(project_id: int) -> dict:
    """执行「跟踪进度」：实际发放签字的样本采纳为本期成果，采纳一次幂等。"""
    result = _handle(circ.track_progress, project_id)
    return {"ok": True, "message": "跟踪进度已更新", **result}
