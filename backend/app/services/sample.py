"""__NAME__领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class SampleService(BaseModuleService):
    MODULE = "sample"
    ENTITY = "样本"
    OPERATION_TERM = "审批送检"
    LIST_FIELDS = ["样本编号", "样本类型", "采集地点", "采集时间", "采集人员", "送检单位",
                   "样本状态", "归属站点", "当前保管点", "实物状态", "备注说明"]
    REQUIRED_FIELDS = ["样本编号", "样本类型", "采集地点"]
    STATUS_ORDER = ["草稿", "待审批", "已送检", "结果已出"]
    ACTION_RULES = {"审批送检": "已送检", "退回重采": "草稿", "登记结果": "结果已出"}
    NEGATIVE_ACTIONS = []
