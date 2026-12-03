"""人工复核领域服务：复核确认后最终类别回写关联预测，纠错触发标注更新。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class ReviewService(BaseModuleService):
    MODULE = "review"
    ENTITY = "人工复核"
    OPERATION_TERM = "确认复核"
    LIST_FIELDS = ["预测编号", "复核人员", "复核意见", "最终类别", "登记编号", "负责人", "附注"]
    REQUIRED_FIELDS = ["预测编号", "复核人员", "复核意见"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"确认复核": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def find_prediction(self, pred_id: str) -> dict[str, Any] | None:
        """按预测编号查找关联预测；兼容记录 id、登记编号和案例编号。

        同一个案例可能有多份不同模型版本的预测，所以优先精确匹配记录
        id 与登记编号，只有唯一的案例编号才回退到按案例匹配。
        """
        text = str(pred_id).strip()
        if not text:
            return None
        rows = store.rows("prediction")
        if text.isdigit():
            row = store.find("prediction", int(text))
            if row is not None:
                return row
        for row in rows:
            if text in {str(row.get("登记编号") or ""), str(row.get("案例编号") or "")}:
                return row
        return None

    def _run_action(self, entry_id: int, action: str, remark: str | None = None) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        if target == "已确认":
            pred = self.find_prediction(str(entry.get("预测编号", "")))
            if pred is None:
                return None, f"未找到预测编号 {entry.get('预测编号')} 的关联预测"
            # 人工复核同样走统一归因业务联：该案例已出具业务联时，
            # 只能确认业务联指向且资格有效的那份预测；没有业务联的历史
            # 记录仍按原流程确认关联预测。
            from app.services import SERVICES
            from app.services.attribution import AttributionService
            attribution = SERVICES["attribution"]
            assert isinstance(attribution, AttributionService)
            slip = attribution.find_slip(pred)
            if slip is None:
                slip = attribution.find_case_slip(pred)
            if slip is not None:
                if slip.get("_prediction_id") != pred.get("id"):
                    return None, (
                        f"案例 {pred.get('案例编号')} 的送审资格属于业务联 "
                        f"{slip.get('业务联编号')} 指向的预测记录 {slip.get('预测记录编号')}，"
                        "不能用当前最新结果替换已领取的候选"
                    )
                qualified, _slip, reason = attribution.is_qualified(pred.get("id"))
                if not qualified:
                    return None, reason
            with store.edit("prediction"):
                pred["status"] = "已确认"
        entry["status"] = target
        entry["pending"] = target not in ("已确认", self.STATUS_ORDER[-1])
        entry["abnormal"] = action in self.NEGATIVE_ACTIONS
        return entry, f"{self.ENTITY}已{action}"
