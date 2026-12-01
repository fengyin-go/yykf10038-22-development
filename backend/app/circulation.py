"""样本查借与移库流转领域：同编号分站点定位、查借单/移库单办理、科研跟踪采纳。

设计要点
--------
- 样本实物按「归属站点（不可变）+ 当前保管点（随移库变化）」双线登记；
  同一编号在不同站点是不同实物，所有办理动作都以样本记录 id 定位，不能只按编号。
- 查借单与移库单各自独立成单。同一实物同一时刻只允许一个站点实际签出（发放）：
  发放要求实物仍在库、办理站就是当前保管点、且经办人是该站授权保管员。
- 保管轨迹只追加、不改写；保管方变化后历史签办人仍保留在原站点名下，
  样本的「归属站点」与查借单的「申请站点」都是历史快照，不随后续交接变更。
- 移库签收后查借单沿原申请续办，新保管点凭原单发放；科研合作「跟踪进度」
  只认查借单上的实际发放签字，仅有移库签收不算发放，同一查借单本期只采纳一次。

流转数据保存在独立的内存仓库 :class:`CirculationStore`，不注册为通用业务模块，
因此运营概览的模块数保持不变；样本档案本身仍存放在主仓库 ``sample`` 表中。
"""
from __future__ import annotations

import copy
from datetime import datetime
from typing import Any

from app.seed import SEED_ROWS
from app.store import store

# 各站点授权保管员名册：只有本单位授权的保管员才能为本站记录确认交接。
STATIONS: dict[str, list[str]] = {
    "甲站": ["保管员甲"],
    "乙站": ["保管员乙"],
    "丙站": ["保管员丙"],
}

# 查借单状态：待受理 → 已受理 → 已发放 → 已归还（中断后仍凭原单续办，不另开状态）。
LOAN_STATUSES = ["待受理", "已受理", "已发放", "已归还"]
# 移库单状态：待受理 → 已受理（在途）→ 已签收（交接完成）。
TRANSFER_STATUSES = ["待受理", "已受理", "已签收"]

ON_SHELF = "在库"
LENT_OUT = "借出"


class CirculationError(Exception):
    """流转业务规则违例；status_code 供路由层映射为 HTTP 状态。"""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _next_id(rows: list[dict[str, Any]]) -> int:
    return max((int(row.get("id", 0)) for row in rows), default=0) + 1


def _find_sample(sample_id: int) -> dict[str, Any]:
    sample = store.find("sample", sample_id)
    if sample is None:
        raise CirculationError(f"样本记录 {sample_id} 不存在或已归档", 404)
    return sample


def _authorize(station: str, custodian: str) -> None:
    """校验办理站存在且经办人是该站授权保管员。"""
    custodians = STATIONS.get(station)
    if custodians is None:
        raise CirculationError(f"站点「{station}」不在保管协作网络内", 403)
    if custodian not in custodians:
        raise CirculationError(
            f"{custodian}不是{station}授权保管员，无权为该站记录确认交接", 403
        )


def _append_history(sample: dict[str, Any], event: dict[str, Any]) -> None:
    """保管轨迹只追加，任何交接都不得改写既有签办记录。"""
    sample.setdefault("保管轨迹", []).append(event)


# 预置查借单：甲站 Q17（sample#4）的当场借出申请，与移库单共同构成两张待办单。
_SEED_LOANS: list[dict[str, Any]] = [
    {
        "id": 1,
        "sample_id": 4,
        "project_id": 4,
        "样本编号": "Q17",
        "申请人": "科研员周琳",
        "申请站点": "甲站",
        "原属站点": "甲站",
        "借用方式": "当场借出",
        "status": "待受理",
        "受理站点": None,
        "受理保管员": None,
        "受理时间": None,
        "发放站点": None,
        "发放保管员": None,
        "发放时间": None,
        "办理轨迹": [
            {
                "事件类型": "提交申请",
                "站点": "甲站",
                "经办人": "科研员周琳",
                "时间": "2026-11-28 09:12:00",
                "备注": "合作项目凭样本检索结果办理查借",
            }
        ],
        "备注说明": "科研员持较早的检索结果到甲站领取；若交接中断仍凭本单续办",
    },
]

# 预置移库单：调往丙站，已受理但实物尚未交接，丙站签收后获准发放。
_SEED_TRANSFERS: list[dict[str, Any]] = [
    {
        "id": 1,
        "sample_id": 4,
        "样本编号": "Q17",
        "调出站点": "甲站",
        "调入站点": "丙站",
        "status": "已受理",
        "受理时间": "2026-11-29 10:00:00",
        "签收站点": None,
        "签收保管员": None,
        "签收时间": None,
        "签收后可发放": True,
        "备注说明": "移库单已受理，丙站签收后可凭原查借单向科研员发放",
    },
]


class CirculationStore:
    """查借单、移库单与科研采纳台账的内存仓库。"""

    def __init__(self) -> None:
        self.loans: list[dict[str, Any]] = copy.deepcopy(_SEED_LOANS)
        self.transfers: list[dict[str, Any]] = copy.deepcopy(_SEED_TRANSFERS)
        # 采纳台账：(项目id, 查借单id) 唯一，保证本期只采纳一次。
        self.adoptions: list[dict[str, Any]] = []

    def find_loan(self, loan_id: int) -> dict[str, Any] | None:
        return next((row for row in self.loans if int(row.get("id", 0)) == loan_id), None)

    def find_transfer(self, transfer_id: int) -> dict[str, Any] | None:
        return next(
            (row for row in self.transfers if int(row.get("id", 0)) == transfer_id), None
        )

    def is_adopted(self, project_id: int, loan_id: int) -> bool:
        return any(
            row["project_id"] == project_id and row["loan_id"] == loan_id
            for row in self.adoptions
        )

    def reset(self) -> None:
        self.loans = copy.deepcopy(_SEED_LOANS)
        self.transfers = copy.deepcopy(_SEED_TRANSFERS)
        self.adoptions = []


repo = CirculationStore()


def reset_circulation() -> None:
    """把样本档案与流转单据恢复到种子状态，供测试隔离使用。"""
    for module, entry_id in (("sample", 4), ("sample", 5), ("research", 4)):
        target = store.find(module, entry_id)
        source = next(row for row in SEED_ROWS[module] if int(row["id"]) == entry_id)
        target.clear()
        target.update(copy.deepcopy(source))
    repo.reset()


# ---------------------------------------------------------------------------
# 检索：找出历史记录中真正仍有实物、仍可借阅的样本
# ---------------------------------------------------------------------------

def available_samples(sample_no: str = "", station: str = "") -> list[dict[str, Any]]:
    """返回实物仍在库可借阅的样本；同编号不同站分别返回，由站点字段区分。"""
    rows = [row for row in store.rows("sample") if row.get("实物状态") == ON_SHELF]
    keyword = sample_no.strip().casefold()
    if keyword:
        rows = [row for row in rows if keyword in str(row.get("样本编号", "")).casefold()]
    site = station.strip()
    if site:
        # 站点筛选匹配当前保管点：科研员要知道现在该到哪个站领取实物。
        rows = [row for row in rows if row.get("当前保管点") == site]
    return rows


def sample_detail(sample_id: int) -> dict[str, Any]:
    """样本档案回查：含只追加的保管轨迹、关联查借单与移库单，保留历史归属。"""
    sample = _find_sample(sample_id)
    loans = [row for row in repo.loans if row["sample_id"] == sample_id]
    transfers = [row for row in repo.transfers if row["sample_id"] == sample_id]
    return {
        "sample": sample,
        "保管轨迹": sample.get("保管轨迹", []),
        "loans": loans,
        "transfers": transfers,
    }


def list_loans(station: str = "", status: str = "") -> list[dict[str, Any]]:
    rows = list(repo.loans)
    if station.strip():
        rows = [row for row in rows if row.get("申请站点") == station.strip()]
    if status.strip():
        rows = [row for row in rows if row.get("status") == status.strip()]
    return rows


def list_transfers(status: str = "") -> list[dict[str, Any]]:
    rows = list(repo.transfers)
    if status.strip():
        rows = [row for row in rows if row.get("status") == status.strip()]
    return rows


# ---------------------------------------------------------------------------
# 查借单办理
# ---------------------------------------------------------------------------

def create_loan(
    sample_id: int,
    station: str,
    applicant: str,
    project_id: int,
    remark: str = "",
) -> dict[str, Any]:
    """科研合作成员在记录当前所属站点办理查借；申请站点作为历史快照固化。"""
    sample = _find_sample(sample_id)
    if not applicant.strip():
        raise CirculationError("查借申请必须填写申请人")
    if store.find("research", project_id) is None:
        raise CirculationError(f"合作项目 {project_id} 不存在", 404)
    holding_site = sample.get("当前保管点")
    if station != holding_site:
        raise CirculationError(
            f"样本「{sample.get('样本编号')}」实物现保管于{holding_site}，"
            f"请到{holding_site}办理查借；同编号样本须按站点分别定位"
        )
    loan = {
        "id": _next_id(repo.loans),
        "sample_id": sample_id,
        "project_id": project_id,
        "样本编号": sample.get("样本编号"),
        "申请人": applicant.strip(),
        "申请站点": station,
        "原属站点": sample.get("归属站点"),
        "借用方式": "当场借出",
        "status": "待受理",
        "受理站点": None,
        "受理保管员": None,
        "受理时间": None,
        "发放站点": None,
        "发放保管员": None,
        "发放时间": None,
        "办理轨迹": [
            {"事件类型": "提交申请", "站点": station, "经办人": applicant.strip(),
             "时间": _now(), "备注": remark or "合作项目查借"}
        ],
        "备注说明": remark,
    }
    repo.loans.append(loan)
    return loan


def accept_loan(loan_id: int, station: str, custodian: str) -> dict[str, Any]:
    """站点受理查借单：只做受理登记，实际发放以发放签字为准。"""
    _authorize(station, custodian)
    loan = repo.find_loan(loan_id)
    if loan is None:
        raise CirculationError(f"查借单 {loan_id} 不存在", 404)
    if loan["status"] != "待受理":
        raise CirculationError(f"查借单当前为「{loan['status']}」，不能重复受理")
    sample = _find_sample(loan["sample_id"])
    if sample.get("当前保管点") != station:
        raise CirculationError(
            f"实物现保管于{sample.get('当前保管点')}，{station}无法受理该查借单"
        )
    loan["status"] = "已受理"
    loan["受理站点"] = station
    loan["受理保管员"] = custodian
    loan["受理时间"] = _now()
    loan["办理轨迹"].append(
        {"事件类型": "受理", "站点": station, "经办人": custodian,
         "时间": loan["受理时间"], "备注": "站点受理查借申请"}
    )
    return loan


def issue_loan(loan_id: int, station: str, custodian: str) -> dict[str, Any]:
    """实际发放：同一实物只允许一个站点签出，移库后由新保管点凭原单续办。"""
    _authorize(station, custodian)
    loan = repo.find_loan(loan_id)
    if loan is None:
        raise CirculationError(f"查借单 {loan_id} 不存在", 404)
    if loan["status"] in ("已发放", "已归还"):
        raise CirculationError(f"查借单已{loan['status']}，实物不能重复签出")
    sample = _find_sample(loan["sample_id"])
    holding_site = sample.get("当前保管点")
    if holding_site != station:
        raise CirculationError(
            f"实物现保管于{holding_site}，{station}无发放资格；"
            f"应由{holding_site}凭原查借单续办",
            403,
        )
    if sample.get("实物状态") != ON_SHELF:
        raise CirculationError(
            f"实物当前为「{sample.get('实物状态')}」，同一实物只允许一个站点实际签出"
        )
    # 满足全部前置条件，登记实际发放签字。
    loan["status"] = "已发放"
    loan["发放站点"] = station
    loan["发放保管员"] = custodian
    loan["发放时间"] = _now()
    renewed = loan["申请站点"] != station
    loan["办理轨迹"].append(
        {
            "事件类型": "实际发放",
            "站点": station,
            "经办人": custodian,
            "时间": loan["发放时间"],
            "备注": "移库后续办，沿原申请发放" if renewed else "实物在保管点当场发放",
        }
    )
    sample["实物状态"] = LENT_OUT
    _append_history(
        sample,
        {
            "事件类型": "查借发放",
            "站点": station,
            "经办人": custodian,
            "时间": loan["发放时间"],
            "关联单据": f"查借单#{loan_id}",
            "备注": "移库后沿原查借单续办" if renewed else "凭查借单发放实物",
        },
    )
    loan["续办提示"] = (
        f"实物已移交{station}，沿原查借单#{loan_id}续办发放" if renewed else ""
    )
    return loan


# ---------------------------------------------------------------------------
# 移库单办理
# ---------------------------------------------------------------------------

def create_transfer(
    sample_id: int,
    from_station: str,
    to_station: str,
    custodian: str,
    remark: str = "",
) -> dict[str, Any]:
    """调出站登记移库单：调出站必须是实物当前保管点且经办人经授权。"""
    _authorize(from_station, custodian)
    sample = _find_sample(sample_id)
    if to_station not in STATIONS:
        raise CirculationError(f"调入站点「{to_station}」不在保管协作网络内")
    if to_station == from_station:
        raise CirculationError("调入站点不能与调出站点相同")
    if sample.get("当前保管点") != from_station:
        raise CirculationError(
            f"实物现保管于{sample.get('当前保管点')}，{from_station}无权调出"
        )
    if sample.get("实物状态") == LENT_OUT:
        raise CirculationError("实物已被查借签出，须归还后才能登记移库")
    transfer = {
        "id": _next_id(repo.transfers),
        "sample_id": sample_id,
        "样本编号": sample.get("样本编号"),
        "调出站点": from_station,
        "调入站点": to_station,
        "status": "待受理",
        "受理时间": None,
        "签收站点": None,
        "签收保管员": None,
        "签收时间": None,
        "签收后可发放": True,
        "备注说明": remark,
    }
    repo.transfers.append(transfer)
    return transfer


def accept_transfer(transfer_id: int, station: str, custodian: str) -> dict[str, Any]:
    """调出站受理移库单：受理后实物在途，调入站签收前保管点不变。"""
    _authorize(station, custodian)
    transfer = repo.find_transfer(transfer_id)
    if transfer is None:
        raise CirculationError(f"移库单 {transfer_id} 不存在", 404)
    if transfer["status"] != "待受理":
        raise CirculationError(f"移库单当前为「{transfer['status']}」，不能重复受理")
    if transfer["调出站点"] != station:
        raise CirculationError(
            f"移库单由{transfer['调出站点']}调出，{station}无权受理", 403
        )
    transfer["status"] = "已受理"
    transfer["受理时间"] = _now()
    return transfer


def receive_transfer(transfer_id: int, station: str, custodian: str) -> dict[str, Any]:
    """调入站签收移库：只转移保管点，不改归属站点；借出未还的实物不能签收。"""
    _authorize(station, custodian)
    transfer = repo.find_transfer(transfer_id)
    if transfer is None:
        raise CirculationError(f"移库单 {transfer_id} 不存在", 404)
    if transfer["status"] == "已签收":
        raise CirculationError("移库单已签收，不能重复交接")
    if transfer["status"] != "已受理":
        raise CirculationError("移库单尚未受理，须先由调出站受理后再签收")
    if transfer["调入站点"] != station:
        raise CirculationError(
            f"移库单调入方为{transfer['调入站点']}，{station}无权签收", 403
        )
    sample = _find_sample(transfer["sample_id"])
    if sample.get("实物状态") == LENT_OUT:
        raise CirculationError("实物已被查借签出，须归还后才能完成移库交接")
    transfer["status"] = "已签收"
    transfer["签收站点"] = station
    transfer["签收保管员"] = custodian
    transfer["签收时间"] = _now()
    # 保管点变更，归属站点保持不变；历史轨迹只追加。
    sample["当前保管点"] = station
    sample["实物状态"] = ON_SHELF
    _append_history(
        sample,
        {
            "事件类型": "移库签收",
            "站点": station,
            "经办人": custodian,
            "时间": transfer["签收时间"],
            "关联单据": f"移库单#{transfer_id}",
            "备注": f"由{transfer['调出站点']}调入，归属站点仍为{sample.get('归属站点')}",
        },
    )
    return transfer


# ---------------------------------------------------------------------------
# 科研合作「跟踪进度」：发放签字后才采纳，本期一次幂等
# ---------------------------------------------------------------------------

def _track_items(project_id: int) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for loan in repo.loans:
        if loan["project_id"] != project_id:
            continue
        sample = store.find("sample", loan["sample_id"])
        transfer_signed = any(
            row["sample_id"] == loan["sample_id"] and row["status"] == "已签收"
            for row in repo.transfers
        )
        issued = loan["status"] == "已发放"
        items.append(
            {
                "loan_id": loan["id"],
                "sample_id": loan["sample_id"],
                "样本编号": loan["样本编号"],
                "申请站点": loan["申请站点"],
                "原属站点": loan["原属站点"],
                "当前保管点": sample.get("当前保管点") if sample else None,
                "查借单状态": loan["status"],
                "发放站点": loan.get("发放站点"),
                "发放保管员": loan.get("发放保管员"),
                "仅有移库签收": bool(transfer_signed and not issued),
                "本期结论": "本期采纳" if issued else "待补",
                "已确认采纳": repo.is_adopted(project_id, loan["id"]),
            }
        )
    return items


def research_track(project_id: int) -> dict[str, Any]:
    """只读回查跟踪进度：未发放或只有移库签收的样本一律显示待补。"""
    project = store.find("research", project_id)
    if project is None:
        raise CirculationError(f"合作项目 {project_id} 不存在", 404)
    items = _track_items(project_id)
    return {
        "project": project,
        "items": items,
        "adopted": [item["loan_id"] for item in items if item["本期结论"] == "本期采纳"],
        "pending": [item["loan_id"] for item in items if item["本期结论"] == "待补"],
        "confirmed": [
            item["loan_id"] for item in items if item["已确认采纳"]
        ],
    }


def track_progress(project_id: int) -> dict[str, Any]:
    """跟踪进度动作：把已实际发放的样本采纳为本期阶段成果，未发放的留作待补。"""
    project = store.find("research", project_id)
    if project is None:
        raise CirculationError(f"合作项目 {project_id} 不存在", 404)
    adopted_lines: list[str] = []
    for loan in repo.loans:
        if loan["project_id"] != project_id or loan["status"] != "已发放":
            continue
        if repo.is_adopted(project_id, loan["id"]):
            continue  # 复查时本期只采纳一次
        entry = {
            "project_id": project_id,
            "loan_id": loan["id"],
            "sample_id": loan["sample_id"],
            "样本编号": loan["样本编号"],
            "发放站点": loan["发放站点"],
            "发放保管员": loan["发放保管员"],
            "采纳时间": _now(),
        }
        repo.adoptions.append(entry)
        adopted_lines.append(
            f"本期采纳：样本{loan['样本编号']}（查借单#{loan['id']}，"
            f"{loan['发放站点']}·{loan['发放保管员']}实际发放签字）"
        )
    if adopted_lines:
        base = str(project.get("阶段成果") or "").strip("； ")
        project["阶段成果"] = "；".join([base, *adopted_lines]).strip("；")
    return research_track(project_id)
