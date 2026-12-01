"""样本查借/移库流转领域测试。

覆盖业务叙事：同编号 Q17 甲乙两站分别登记、在库可借阅检索、查借单与移库单
同时在办时同一实物只能一个站点签出、移库后沿原申请续办、科研跟踪只认实际
发放且本期只采纳一次、保管方变化后历史签办人与归属站点不可改写。
"""
from __future__ import annotations

import pytest

from app.circulation import (
    CirculationError,
    accept_loan,
    accept_transfer,
    available_samples,
    create_loan,
    create_transfer,
    issue_loan,
    list_loans,
    list_transfers,
    receive_transfer,
    repo,
    research_track,
    reset_circulation,
    sample_detail,
    track_progress,
)
from app.store import store


@pytest.fixture(autouse=True)
def _reset():
    """每个用例前后都恢复种子状态，保证用例间互不污染。"""
    reset_circulation()
    yield
    reset_circulation()


class TestSameNumberDifferentStations:
    """同编号不同站的样本须分别定位，检索只返回真正仍有实物的档案。"""

    def test_two_q17_records_registered_separately(self):
        rows = store.find_by_field("sample", "样本编号", "Q17")
        assert len(rows) == 2
        stations = {row["归属站点"] for row in rows}
        assert stations == {"甲站", "乙站"}
        assert {row["当前保管点"] for row in rows} == {"甲站", "乙站"}
        assert all(row["实物状态"] == "在库" for row in rows)

    def test_available_only_returns_physical_on_shelf(self):
        # 历史送检/归档样本（id 1、2）实物不在库，不得出现在可借阅结果中。
        items = available_samples()
        assert {row["id"] for row in items} == {3, 4, 5}
        assert all(row["实物状态"] == "在库" for row in items)

    def test_search_q17_returns_both_stations(self):
        items = available_samples(sample_no="Q17")
        assert len(items) == 2
        assert {row["归属站点"] for row in items} == {"甲站", "乙站"}

    def test_search_q17_scoped_to_station(self):
        items = available_samples(sample_no="Q17", station="乙站")
        assert len(items) == 1
        assert items[0]["id"] == 5
        assert items[0]["归属站点"] == "乙站"

    def test_loans_for_two_stations_are_independent(self):
        # 乙站也可开立自己的 Q17 查借单，与甲站实物互不影响。
        loan = create_loan(5, "乙站", "科研员周琳", 4, remark="乙站Q17查借")
        assert loan["申请站点"] == "乙站"
        assert loan["原属站点"] == "乙站"
        assert len(available_samples("Q17", "乙站")) == 1  # 乙站实物仍在库（未发放）
        # 甲站档案不受乙站开单影响。
        assert store.find("sample", 4)["当前保管点"] == "甲站"


class TestSeedTodoAndAuthorization:
    """甲站 Q17 同时挂着移库单与查借单两张待办，实物仍在甲库。"""

    def test_seed_has_two_pending_documents(self):
        loans = list_loans()
        transfers = list_transfers()
        assert any(row["sample_id"] == 4 and row["status"] == "待受理" for row in loans)
        assert any(row["sample_id"] == 4 and row["status"] == "已受理" for row in transfers)

    def test_sample_physically_remains_at_station_a(self):
        sample = store.find("sample", 4)
        assert sample["当前保管点"] == "甲站"
        assert sample["实物状态"] == "在库"

    def test_only_local_authorized_custodian_can_accept(self):
        # 非保管站点无权受理（业务规则违例）。
        with pytest.raises(CirculationError):
            accept_loan(1, "乙站", "保管员乙")
        # 本单位未授权人员不能确认交接（权限违例 403）。
        with pytest.raises(CirculationError) as exc:
            accept_loan(1, "甲站", "外来人员")
        assert exc.value.status_code == 403
        # 授权保管员可正常受理。
        loan = accept_loan(1, "甲站", "保管员甲")
        assert loan["status"] == "已受理"
        assert loan["受理保管员"] == "保管员甲"


class TestDirectIssueAtStationA:
    """甲站仍持有实物与发放资格时，可直接发放，科研跟踪据此采纳。"""

    def test_issue_requires_on_shelf_and_holding_station(self):
        accept_loan(1, "甲站", "保管员甲")
        # 丙站既不持有实物也非保管点，不能发放。
        with pytest.raises(CirculationError) as exc:
            issue_loan(1, "丙站", "保管员丙")
        assert exc.value.status_code == 403
        # 甲站发放成功。
        loan = issue_loan(1, "甲站", "保管员甲")
        assert loan["status"] == "已发放"
        assert loan["发放站点"] == "甲站"
        assert loan["发放保管员"] == "保管员甲"
        sample = store.find("sample", 4)
        assert sample["实物状态"] == "借出"
        assert sample["当前保管点"] == "甲站"

    def test_double_checkout_blocked_for_same_physical(self):
        accept_loan(1, "甲站", "保管员甲")
        issue_loan(1, "甲站", "保管员甲")
        with pytest.raises(CirculationError) as exc:
            issue_loan(1, "甲站", "保管员甲")
        assert "重复签出" in exc.value.message
        # 实物已借出，移库交接也不能完成。
        with pytest.raises(CirculationError) as exc:
            receive_transfer(1, "丙站", "保管员丙")
        assert "查借签出" in exc.value.message

    def test_research_track_adopts_only_after_actual_issue(self):
        accept_loan(1, "甲站", "保管员甲")
        # 发放前跟踪：待补。
        track = research_track(4)
        assert track["pending"] == [1]
        assert track["adopted"] == []
        assert track["items"][0]["本期结论"] == "待补"
        issue_loan(1, "甲站", "保管员甲")
        result = track_progress(4)
        assert result["adopted"] == [1]
        assert result["pending"] == []
        assert result["items"][0]["本期结论"] == "本期采纳"
        assert "Q17" in store.find("research", 4)["阶段成果"]
        # 复查幂等：本期只采纳一次。
        again = track_progress(4)
        assert len(repo.adoptions) == 1
        assert again["confirmed"] == [1]


class TestTransferFirstThenRenew:
    """丙站先收库：签收时成果仍待补，丙站凭原单发放后才采纳。"""

    def test_transfer_receive_keeps_origin_and_appends_history(self):
        transfer = receive_transfer(1, "丙站", "保管员丙")
        assert transfer["status"] == "已签收"
        sample = store.find("sample", 4)
        assert sample["当前保管点"] == "丙站"
        assert sample["归属站点"] == "甲站"  # 归属站点不变
        assert sample["实物状态"] == "在库"
        events = [event["事件类型"] for event in sample["保管轨迹"]]
        assert events == ["入库登记", "移库签收"]
        # 历史签办人仍是甲站保管员，不能被改写为丙站。
        first = sample["保管轨迹"][0]
        assert first["站点"] == "甲站"
        assert first["经办人"] == "保管员甲"

    def test_wrong_station_cannot_sign_transfer(self):
        with pytest.raises(CirculationError) as exc:
            receive_transfer(1, "乙站", "保管员乙")
        assert exc.value.status_code == 403

    def test_transfer_receipt_alone_is_not_adoption(self):
        receive_transfer(1, "丙站", "保管员丙")
        track = research_track(4)
        assert track["items"][0]["仅有移库签收"] is True
        assert track["pending"] == [1]
        result = track_progress(4)
        assert result["adopted"] == []  # 只有移库签收，留作待补
        assert repo.adoptions == []

    def test_station_c_issues_against_original_loan(self):
        receive_transfer(1, "丙站", "保管员丙")
        accept_loan(1, "丙站", "保管员丙")  # 丙站受理同一张原查借单
        loan = issue_loan(1, "丙站", "保管员丙")
        assert loan["status"] == "已发放"
        assert loan["申请站点"] == "甲站"  # 原申请站点快照保留
        assert loan["发放站点"] == "丙站"  # 实际发放发生在新保管点
        assert loan["原属站点"] == "甲站"
        result = track_progress(4)
        assert result["adopted"] == [1]
        assert result["pending"] == []
        # 续办轨迹可回查。
        events = [event["事件类型"] for event in loan["办理轨迹"]]
        assert "实际发放" in events
        # 再跟踪一次仍只采纳一次。
        track_progress(4)
        assert len(repo.adoptions) == 1

    def test_station_a_loses_issue_qualification_after_handover(self):
        receive_transfer(1, "丙站", "保管员丙")
        accept_loan(1, "丙站", "保管员丙")
        with pytest.raises(CirculationError) as exc:
            issue_loan(1, "甲站", "保管员甲")
        assert "无发放资格" in exc.value.message


class TestTransferCreationAndSimultaneousSubmission:
    """用甲站记录同时提交实物移库和查借，只允许一个站点实际签出同一实物。"""

    def test_create_transfer_requires_holding_station_authorization(self):
        # 非保管站点不能调出。
        with pytest.raises(CirculationError):
            create_transfer(5, "甲站", "丙站", "保管员甲")
        # 未授权人员不能登记。
        with pytest.raises(CirculationError) as exc:
            create_transfer(5, "乙站", "丙站", "外来人员")
        assert exc.value.status_code == 403
        transfer = create_transfer(5, "乙站", "丙站", "保管员乙", remark="乙站Q17调丙")
        assert transfer["status"] == "待受理"
        assert transfer["调出站点"] == "乙站"
        assert transfer["调入站点"] == "丙站"
        # 登记移库不改变实物保管点，实物仍在原库。
        assert store.find("sample", 5)["当前保管点"] == "乙站"

    def test_accept_then_receive_moves_custody(self):
        transfer = create_transfer(5, "乙站", "丙站", "保管员乙")
        accepted = accept_transfer(transfer["id"], "乙站", "保管员乙")
        assert accepted["status"] == "已受理"
        # 受理后、签收前保管点仍在乙站。
        assert store.find("sample", 5)["当前保管点"] == "乙站"
        with pytest.raises(CirculationError) as exc:
            accept_transfer(transfer["id"], "乙站", "保管员乙")
        assert "重复受理" in exc.value.message
        receive_transfer(transfer["id"], "丙站", "保管员丙")
        sample = store.find("sample", 5)
        assert sample["当前保管点"] == "丙站"
        assert sample["归属站点"] == "乙站"

    def test_simultaneous_loan_and_transfer_only_one_checkout(self):
        # 同一实物同时提交查借与移库两张单。
        loan = create_loan(5, "乙站", "科研员周琳", 4)
        transfer = create_transfer(5, "乙站", "丙站", "保管员乙")
        accept_loan(loan["id"], "乙站", "保管员乙")
        accept_transfer(transfer["id"], "乙站", "保管员乙")
        # 实物一旦由乙站发放，移库交接即被阻断。
        issue_loan(loan["id"], "乙站", "保管员乙")
        with pytest.raises(CirculationError) as exc:
            receive_transfer(transfer["id"], "丙站", "保管员丙")
        assert "查借签出" in exc.value.message

    def test_create_transfer_blocked_when_lent_out(self):
        accept_loan(1, "甲站", "保管员甲")
        issue_loan(1, "甲站", "保管员甲")
        with pytest.raises(CirculationError) as exc:
            create_transfer(4, "甲站", "丙站", "保管员甲")
        assert "查借签出" in exc.value.message

    def test_receive_requires_prior_acceptance(self):
        transfer = create_transfer(5, "乙站", "丙站", "保管员乙")
        with pytest.raises(CirculationError) as exc:
            receive_transfer(transfer["id"], "丙站", "保管员丙")
        assert "尚未受理" in exc.value.message


class TestHistoryAndLookupIntegrity:
    """筛选结果与旧查借单可回查当时归属，保管方变化不改历史签办人。"""

    def test_sample_detail_returns_trace_and_documents(self):
        detail = sample_detail(4)
        assert detail["sample"]["样本编号"] == "Q17"
        assert len(detail["保管轨迹"]) >= 1
        assert any(loan["id"] == 1 for loan in detail["loans"])
        assert any(tr["id"] == 1 for tr in detail["transfers"])

    def test_loan_application_station_immutable_after_renew(self):
        receive_transfer(1, "丙站", "保管员丙")
        accept_loan(1, "丙站", "保管员丙")
        issue_loan(1, "丙站", "保管员丙")
        loan = repo.find_loan(1)
        assert loan["申请站点"] == "甲站"
        assert loan["原属站点"] == "甲站"
        assert loan["发放站点"] == "丙站"

    def test_two_q17_remain_separately_queryable_with_their_own_signers(self):
        receive_transfer(1, "丙站", "保管员丙")
        accept_loan(1, "丙站", "保管员丙")
        issue_loan(1, "丙站", "保管员丙")
        detail_a = sample_detail(4)
        detail_b = sample_detail(5)
        assert detail_a["sample"]["归属站点"] == "甲站"
        assert detail_b["sample"]["归属站点"] == "乙站"
        # 乙站档案及其甲/乙签办人不受甲站流转影响。
        assert detail_b["sample"]["当前保管点"] == "乙站"
        assert detail_b["保管轨迹"][0]["经办人"] == "保管员乙"

    def test_create_loan_must_use_current_holding_station(self):
        # 科研员拿旧检索结果到已不再持有实物的站点办理，应被拒绝。
        receive_transfer(1, "丙站", "保管员丙")
        with pytest.raises(CirculationError) as exc:
            create_loan(4, "甲站", "科研员周琳", 4)
        assert "丙站" in exc.value.message
