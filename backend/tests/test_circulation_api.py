"""样本查借/移库流转 API 集成测试：从可借阅检索到科研跟踪的完整链路。"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.circulation import reset_circulation


@pytest.fixture(autouse=True)
def _reset():
    reset_circulation()
    yield
    reset_circulation()


BASE = "/api/sample-circulation"


class TestAvailableSearch:
    def test_available_returns_on_shelf_only(self, client: TestClient):
        resp = client.get(f"{BASE}/available")
        assert resp.status_code == 200
        body = resp.json()
        assert body["ok"] is True
        ids = {item["id"] for item in body["items"]}
        assert ids == {3, 4, 5}
        assert all(item["实物状态"] == "在库" for item in body["items"])

    def test_q17_search_both_stations(self, client: TestClient):
        resp = client.get(f"{BASE}/available", params={"sample_no": "Q17"})
        body = resp.json()
        assert body["total"] == 2
        assert {item["归属站点"] for item in body["items"]} == {"甲站", "乙站"}

    def test_q17_station_filter(self, client: TestClient):
        resp = client.get(f"{BASE}/available", params={"sample_no": "Q17", "station": "乙站"})
        body = resp.json()
        assert body["total"] == 1
        assert body["items"][0]["id"] == 5

    def test_sample_detail_lookup(self, client: TestClient):
        resp = client.get(f"{BASE}/samples/4")
        assert resp.status_code == 200
        body = resp.json()
        assert body["sample"]["样本编号"] == "Q17"
        assert len(body["loans"]) == 1
        assert len(body["transfers"]) == 1
        assert body["保管轨迹"][0]["经办人"] == "保管员甲"

    def test_sample_detail_missing_404(self, client: TestClient):
        resp = client.get(f"{BASE}/samples/999")
        assert resp.status_code == 404


class TestLoanLifecycleDirectIssue:
    def test_accept_and_issue_at_station_a(self, client: TestClient):
        r1 = client.post(
            f"{BASE}/loans/1/accept", json={"station": "甲站", "custodian": "保管员甲"}
        )
        assert r1.status_code == 200
        assert r1.json()["loan"]["status"] == "已受理"

        r2 = client.post(
            f"{BASE}/loans/1/issue", json={"station": "甲站", "custodian": "保管员甲"}
        )
        assert r2.status_code == 200
        loan = r2.json()["loan"]
        assert loan["status"] == "已发放"
        assert loan["发放站点"] == "甲站"

        # 实物已借出，不再出现在可借阅检索中。
        avail = client.get(f"{BASE}/available", params={"sample_no": "Q17", "station": "甲站"})
        assert avail.json()["total"] == 0

    def test_unauthorized_custodian_rejected(self, client: TestClient):
        resp = client.post(
            f"{BASE}/loans/1/accept", json={"station": "甲站", "custodian": "外来人员"}
        )
        assert resp.status_code == 403

    def test_double_issue_rejected(self, client: TestClient):
        client.post(f"{BASE}/loans/1/accept", json={"station": "甲站", "custodian": "保管员甲"})
        client.post(f"{BASE}/loans/1/issue", json={"station": "甲站", "custodian": "保管员甲"})
        again = client.post(
            f"{BASE}/loans/1/issue", json={"station": "甲站", "custodian": "保管员甲"}
        )
        assert again.status_code == 400


class TestTransferThenRenew:
    def test_receive_then_renew_issue_and_track(self, client: TestClient):
        # 丙站先收库。
        rcv = client.post(
            f"{BASE}/transfers/1/receive", json={"station": "丙站", "custodian": "保管员丙"}
        )
        assert rcv.status_code == 200
        assert rcv.json()["transfer"]["status"] == "已签收"

        # 签收后先查跟踪：待补。
        track0 = client.get(f"{BASE}/research/4/track").json()
        assert track0["pending"] == [1]
        assert track0["items"][0]["仅有移库签收"] is True
        post0 = client.post(f"{BASE}/research/4/track").json()
        assert post0["adopted"] == []

        # 丙站凭原单受理并发放。
        client.post(
            f"{BASE}/loans/1/accept", json={"station": "丙站", "custodian": "保管员丙"}
        )
        issue = client.post(
            f"{BASE}/loans/1/issue", json={"station": "丙站", "custodian": "保管员丙"}
        )
        assert issue.status_code == 200
        loan = issue.json()["loan"]
        assert loan["申请站点"] == "甲站"
        assert loan["发放站点"] == "丙站"

        # 复查本期只采纳一次。
        t1 = client.post(f"{BASE}/research/4/track").json()
        assert t1["adopted"] == [1]
        assert t1["pending"] == []
        t2 = client.post(f"{BASE}/research/4/track").json()
        assert t2["confirmed"] == [1]
        assert len(t2["confirmed"]) == 1

    def test_station_a_cannot_issue_after_handover(self, client: TestClient):
        client.post(
            f"{BASE}/transfers/1/receive", json={"station": "丙站", "custodian": "保管员丙"}
        )
        client.post(
            f"{BASE}/loans/1/accept", json={"station": "丙站", "custodian": "保管员丙"}
        )
        resp = client.post(
            f"{BASE}/loans/1/issue", json={"station": "甲站", "custodian": "保管员甲"}
        )
        assert resp.status_code == 403

    def test_wrong_station_cannot_receive_transfer(self, client: TestClient):
        resp = client.post(
            f"{BASE}/transfers/1/receive", json={"station": "乙站", "custodian": "保管员乙"}
        )
        assert resp.status_code == 403


class TestLoanCreation:
    def test_create_loan_at_holding_station(self, client: TestClient):
        resp = client.post(
            f"{BASE}/loans",
            json={
                "sample_id": 5,
                "station": "乙站",
                "applicant": "科研员周琳",
                "project_id": 4,
                "remark": "乙站Q17查借",
            },
        )
        assert resp.status_code == 200
        loan = resp.json()["loan"]
        assert loan["申请站点"] == "乙站"
        assert loan["原属站点"] == "乙站"

    def test_create_loan_at_wrong_station_rejected(self, client: TestClient):
        resp = client.post(
            f"{BASE}/loans",
            json={"sample_id": 4, "station": "乙站", "applicant": "科研员周琳",
                  "project_id": 4},
        )
        assert resp.status_code == 400

    def test_loan_list_filter(self, client: TestClient):
        resp = client.get(f"{BASE}/loans", params={"station": "甲站", "status": "待受理"})
        assert resp.status_code == 200
        items = resp.json()["items"]
        assert len(items) == 1
        assert items[0]["id"] == 1


class TestTransferCreationAPI:
    def test_create_accept_receive_full_lifecycle(self, client: TestClient):
        created = client.post(
            f"{BASE}/transfers",
            json={
                "sample_id": 5,
                "from_station": "乙站",
                "to_station": "丙站",
                "custodian": "保管员乙",
            },
        )
        assert created.status_code == 200
        transfer_id = created.json()["transfer"]["id"]
        assert created.json()["transfer"]["status"] == "待受理"

        accepted = client.post(
            f"{BASE}/transfers/{transfer_id}/accept",
            json={"station": "乙站", "custodian": "保管员乙"},
        )
        assert accepted.status_code == 200
        assert accepted.json()["transfer"]["status"] == "已受理"

        received = client.post(
            f"{BASE}/transfers/{transfer_id}/receive",
            json={"station": "丙站", "custodian": "保管员丙"},
        )
        assert received.status_code == 200
        detail = client.get(f"{BASE}/samples/5").json()
        assert detail["sample"]["当前保管点"] == "丙站"
        assert detail["sample"]["归属站点"] == "乙站"

    def test_create_transfer_unauthorized(self, client: TestClient):
        resp = client.post(
            f"{BASE}/transfers",
            json={
                "sample_id": 5,
                "from_station": "乙站",
                "to_station": "丙站",
                "custodian": "外来人员",
            },
        )
        assert resp.status_code == 403

    def test_simultaneous_submission_single_checkout(self, client: TestClient):
        # 同一实物同时提交移库与查借。
        client.post(
            f"{BASE}/transfers",
            json={"sample_id": 5, "from_station": "乙站", "to_station": "丙站",
                  "custodian": "保管员乙"},
        )
        loan = client.post(
            f"{BASE}/loans",
            json={"sample_id": 5, "station": "乙站", "applicant": "科研员周琳",
                  "project_id": 4},
        ).json()["loan"]
        transfers = client.get(f"{BASE}/transfers", params={"status": "待受理"}).json()["items"]
        transfer_id = transfers[0]["id"]

        client.post(
            f"{BASE}/transfers/{transfer_id}/accept",
            json={"station": "乙站", "custodian": "保管员乙"},
        )
        client.post(
            f"{BASE}/loans/{loan['id']}/accept",
            json={"station": "乙站", "custodian": "保管员乙"},
        )
        issue = client.post(
            f"{BASE}/loans/{loan['id']}/issue",
            json={"station": "乙站", "custodian": "保管员乙"},
        )
        assert issue.status_code == 200
        # 实物签出后丙站无法再签收同一实物。
        blocked = client.post(
            f"{BASE}/transfers/{transfer_id}/receive",
            json={"station": "丙站", "custodian": "保管员丙"},
        )
        assert blocked.status_code == 400


class TestExistingModuleUnaffected:
    def test_overview_module_count_unchanged(self, client: TestClient):
        resp = client.get("/api/overview")
        assert resp.status_code == 200
        assert len(resp.json()["modules"]) == 20

    def test_generic_sample_list_includes_custody_fields(self, client: TestClient):
        resp = client.get("/api/sample", params={"样本编号": "Q17"})
        assert resp.status_code == 200
        items = resp.json()["items"]
        assert len(items) == 2
        assert all("归属站点" in item and "实物状态" in item for item in items)

    def test_generic_filter_by_holding_station(self, client: TestClient):
        resp = client.get("/api/sample", params={"当前保管点": "乙站"})
        items = resp.json()["items"]
        assert items and all(item["当前保管点"] == "乙站" for item in items)
