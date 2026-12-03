"""统一归因业务联：领用预测、材料下载和送审共用同一套归属核验。

业务联是复核员从预测详情领用案件后生成的凭证。它在领用时冻结
“案例编号 / 模型版本 / 原类别 / 预测记录编号”，之后同一案例再出现
新的模型版本（例如 v4）只会成为“后到候选”，不会替换已领用的预测。
预测详情与预测结果 CSV 仍由通用资源路由负责，字段保持不变；本模块
只在自己的记录里保存业务联，不往预测记录里追加任何字段。
"""
from __future__ import annotations

import csv
import io
from typing import Any

from app.services.base import BaseModuleService
from app.store import store

SLIP_MODULE = "_attribution"
SLIP_FIELDS = [
    "业务联编号", "预测记录编号", "案例编号", "模型版本", "原类别",
    "复核人员", "材料编号", "附注",
]
STATUS_PENDING_CLAIM = "待领用"
STATUS_PENDING_REVIEW = "待送审"
STATUS_NEED_BASIS = "待补依据"
STATUS_SUBMITTED = "已送审"
STATUS_WITHDRAWN = "已撤回"


def _as_text(value: Any) -> str:
    return "" if value is None else str(value)


class AttributionService(BaseModuleService):
    MODULE = SLIP_MODULE
    ENTITY = "归因业务联"
    OPERATION_TERM = "确认送审"
    LIST_FIELDS = SLIP_FIELDS
    REQUIRED_FIELDS = ["案例编号", "模型版本", "原类别"]
    STATUS_ORDER = [
        STATUS_PENDING_CLAIM, STATUS_PENDING_REVIEW, STATUS_NEED_BASIS,
        STATUS_SUBMITTED, STATUS_WITHDRAWN,
    ]
    ACTION_RULES = {
        "登记待补依据": STATUS_NEED_BASIS,
        "提交送审": STATUS_PENDING_REVIEW,
        "办结送审": STATUS_SUBMITTED,
        "确认送审": STATUS_SUBMITTED,
        "撤回记录": STATUS_WITHDRAWN,
    }
    NEGATIVE_ACTIONS = ["撤回记录"]

    # ------------------------------------------------------------------
    # 记录读取
    # ------------------------------------------------------------------
    def _public(self, slip: dict[str, Any] | None) -> dict[str, Any] | None:
        """返回业务联的公开字段，内部快照和材料流水不对外。"""
        if slip is None:
            return None
        result = {key: value for key, value in slip.items() if not key.startswith("_")}
        if slip.get("_original_prediction"):
            # 补领/恢复后仍按最初领用的预测列候选。
            prediction = store.find("prediction", int(slip["_original_prediction"]))
        else:
            prediction = store.find("prediction", int(slip.get("_prediction_id") or 0))
        if prediction is not None:
            result["候选"] = self.candidates(prediction, slip)
        qualified, _slip, _reason = self.is_qualified(slip.get("业务联编号"))
        result["送审资格"] = "已取得" if qualified else "未取得"
        return result

    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        return self._public(store.find(self.MODULE, entry_id))

    def get_raw(self, entry_id: int) -> dict[str, Any] | None:
        """内部使用：带快照和材料流水的业务联记录。"""
        return store.find(self.MODULE, entry_id)

    def list_entries(self, *, filters=None, keyword=None, status=None, page=1, size=20):
        items, total = super().list_entries(
            filters=filters, keyword=keyword, status=status, page=page, size=size)
        return [self._public(item) for item in items], total

    def find_slip(self, prediction: dict[str, Any]) -> dict[str, Any] | None:
        """查找仍有效（未撤回）且指向该预测的业务联。"""
        for slip in store.rows(self.MODULE):
            if slip.get("status") == STATUS_WITHDRAWN:
                continue
            if slip.get("_prediction_id") == prediction.get("id"):
                return slip
        return None

    def find_case_slip(self, prediction: dict[str, Any]) -> dict[str, Any] | None:
        """同案例下已出具、仍有效的业务联，不论指向哪一份预测。"""
        for slip in store.rows(self.MODULE):
            if slip.get("status") == STATUS_WITHDRAWN:
                continue
            if _as_text(slip.get("案例编号")) == _as_text(prediction.get("案例编号")):
                return slip
        return None

    def find_slip_by_reference(self, reference: Any) -> dict[str, Any] | None:
        """按业务联编号或预测记录编号找到送审资格来源，不做跨案例匹配。"""
        text = _as_text(reference).strip()
        if not text:
            return None
        for slip in store.rows(self.MODULE):
            if slip.get("status") == STATUS_WITHDRAWN:
                continue
            if text in {
                _as_text(slip.get("业务联编号")),
                _as_text(slip.get("预测记录编号")),
            }:
                return slip
        return None

    def is_qualified(self, reference: Any) -> tuple[bool, dict[str, Any] | None, str]:
        """判断某次送审是否已取得业务联资格。"""
        slip = self.find_slip_by_reference(reference)
        if slip is None:
            return False, None, "该预测尚未取得归因业务联，不能送审"
        if slip.get("status") in (STATUS_NEED_BASIS, STATUS_WITHDRAWN):
            return False, slip, f"业务联 {slip.get('业务联编号')} 资格{slip.get('status')}，需补齐依据"
        if not slip.get("_prediction_id"):
            return False, slip, "业务联未指向具体预测，资格无法核实"
        return True, slip, ""

    # ------------------------------------------------------------------
    # 候选与材料
    # ------------------------------------------------------------------
    def candidates(self, prediction: dict[str, Any], slip: dict[str, Any] | None) -> list[dict[str, Any]]:
        """同一案例下的所有预测候选，标明哪一份是业务联已领用的原候选。"""
        case_no = _as_text(prediction.get("案例编号"))
        claimed_id = (slip or {}).get("_original_prediction") or (slip or {}).get("_prediction_id")
        result = []
        for row in store.rows("prediction"):
            if _as_text(row.get("案例编号")) != case_no:
                continue
            claimed = row.get("id") == claimed_id
            result.append({
                "预测记录编号": row.get("id"),
                "案例编号": row.get("案例编号"),
                "模型版本": row.get("模型版本"),
                "预测类别": row.get("预测类别"),
                "置信度": row.get("置信度"),
                "status": row.get("status"),
                "候选状态": "已领取" if claimed else "后到未领取",
                "业务联编号": (slip or {}).get("业务联编号") if claimed else "",
                "送审依据": claimed,
            })
        return result

    # ------------------------------------------------------------------
    # 领用（出具业务联）
    # ------------------------------------------------------------------
    def claim(
        self,
        prediction_id: int,
        *,
        reviewer: str = "",
        remark: str = "",
        case_no: str | None = None,
        model_version: str | None = None,
    ) -> dict[str, Any]:
        with store.edit(self.MODULE):
            prediction = store.find("prediction", int(prediction_id))
            if prediction is None:
                return {
                    "ok": False,
                    "message": f"预测记录 {prediction_id} 不存在，资格无法核实；可登记待补依据",
                    "entry": None,
                    "claim": None,
                    "candidates": [],
                }
            existing = self.find_slip(prediction)
            if existing is not None:
                return {
                    "ok": True,
                    "message": (
                        f"业务联 {existing.get('业务联编号')} 已指向预测记录 "
                        f"{prediction.get('id')}（{prediction.get('模型版本')}），按原候选使用"
                    ),
                    "entry": self._public(existing),
                    "claim": self._public(existing),
                    "candidates": self.candidates(prediction, existing),
                }
            # 同一案例若已有指向另一份预测的业务联，补领必须指向原预测。
            other = self._other_case_slip(prediction)
            if other is not None:
                return {
                    "ok": False,
                    "message": (
                        f"案例 {prediction.get('案例编号')} 已有业务联 {other.get('业务联编号')} "
                        f"指向预测记录 {other.get('预测记录编号')}（{other.get('模型版本')}），"
                        "补领材料须指向原预测"
                    ),
                    "entry": self._public(other),
                    "claim": self._public(other),
                    "candidates": self.candidates(prediction, other),
                }
            slip = self._issue(
                prediction,
                reviewer=reviewer,
                remark=remark,
                case_no=case_no,
                model_version=model_version,
            )
            if remark:
                slip["附注"] = remark
            return {
                "ok": True,
                "message": f"已出具业务联 {slip['业务联编号']}，指向预测记录 {prediction.get('id')}",
                "entry": self._public(slip),
                "claim": self._public(slip),
                "candidates": self.candidates(prediction, slip),
            }

    def find_case_reference(self, reference: Any) -> dict[str, Any] | None:
        """按案例编号找业务联，用于从业务联办结送审。"""
        text = _as_text(reference).strip()
        for slip in store.rows(self.MODULE):
            if slip.get("status") == STATUS_WITHDRAWN:
                continue
            if text in {_as_text(slip.get("案例编号")), _as_text(slip.get("业务联编号"))}:
                return slip
        return None

    def claim_reference(
        self,
        reference: Any,
        *,
        reviewer: str = "",
        remark: str = "",
        case_no: str | None = None,
        model_version: str | None = None,
        prediction_category: str | None = None,
    ) -> dict[str, Any]:
        """按预测编号（记录 id 或登记编号）领用；无法核实资格时登记待补依据。"""
        text = _as_text(reference).strip()
        prediction = None
        if text.isdigit():
            prediction = store.find("prediction", int(text))
        if prediction is None and text:
            prediction = next(
                (row for row in store.rows("prediction")
                 if text in {_as_text(row.get("登记编号")), _as_text(row.get("id"))}),
                None,
            )
        if prediction is None:
            slip = self.create_pending_basis(
                reference=text or f"未知预测 {text}",
                case_no=case_no,
                model_version=model_version,
                category=prediction_category,
                reviewer=reviewer,
                basis=remark or f"无法核实预测 {text} 的作答材料，登记待补依据",
            )
            return {
                "ok": False,
                "message": slip.get("待补依据"),
                "entry": self._public(slip),
                "claim": self._public(slip),
                "candidates": [],
            }
        return self.claim(
            int(prediction.get("id")),
            reviewer=reviewer,
            remark=remark,
            case_no=case_no,
            model_version=model_version,
        )

    def create_pending_basis(
        self,
        *,
        reference: str,
        case_no: str | None = None,
        model_version: str | None = None,
        category: str | None = None,
        reviewer: str = "",
        basis: str = "",
    ) -> dict[str, Any]:
        """资格无法核实时，先留一张指向申报材料的业务联并登记待补依据。"""
        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            slip = {
                "id": max((int(row.get("id", 0)) for row in rows), default=0) + 1,
                "业务联编号": f"ATTR-{len(rows) + 1:04d}",
                "预测记录编号": reference,
                "案例编号": case_no or "",
                "模型版本": model_version or "",
                "原类别": category or "",
                "复核人员": reviewer,
                "材料编号": f"MAT-{len(rows) + 1:04d}",
                "附注": "",
                "status": STATUS_NEED_BASIS,
                "pending": True,
                "abnormal": True,
                "待补依据": basis or "送审资格无法核实，登记待补依据",
                "送审时间": "",
                "_prediction_id": None,
                "_snapshot": {},
                "_material": None,
            }
            rows.append(slip)
            return slip

    def _other_case_slip(self, prediction: dict[str, Any]) -> dict[str, Any] | None:
        for slip in store.rows(self.MODULE):
            if slip.get("status") == STATUS_WITHDRAWN:
                continue
            if slip.get("_prediction_id") == prediction.get("id"):
                continue
            if _as_text(slip.get("案例编号")) == _as_text(prediction.get("案例编号")):
                return slip
        return None

    def _issue(self, prediction: dict[str, Any], *, reviewer: str, remark: str,
               case_no: str | None = None,
               model_version: str | None = None) -> dict[str, Any]:
        rows = store.rows(self.MODULE)
        slip = {
            "id": max((int(row.get("id", 0)) for row in rows), default=0) + 1,
            "业务联编号": f"ATTR-{len(rows) + 1:04d}",
            "预测记录编号": prediction.get("id"),
            "案例编号": case_no or prediction.get("案例编号"),
            "模型版本": model_version or prediction.get("模型版本"),
            "原类别": prediction.get("预测类别"),
            "复核人员": reviewer or prediction.get("负责人", ""),
            "材料编号": f"MAT-{len(rows) + 1:04d}",
            "附注": remark,
            "status": STATUS_PENDING_REVIEW,
            "pending": True,
            "abnormal": False,
            "待补依据": "",
            "送审时间": "",
            "_prediction_id": prediction.get("id"),
            "_original_prediction": prediction.get("id"),
            "_snapshot": {
                "案例编号": prediction.get("案例编号"),
                "模型版本": prediction.get("模型版本"),
                "预测类别": prediction.get("预测类别"),
                "置信度": prediction.get("置信度"),
            },
            "_material": None,
        }
        # 领用时声明的案例/版本如与实际预测不符，资格无法核实，登记待补依据；
        # 一致时业务联始终以实际预测的模型版本、原类别和记录编号为准。
        mismatches = []
        if case_no and _as_text(case_no) != _as_text(prediction.get("案例编号")):
            mismatches.append(f"案例编号 {case_no} 与预测记录 {prediction.get('案例编号')} 不一致")
        if model_version and _as_text(model_version) != _as_text(prediction.get("模型版本")):
            mismatches.append(f"模型版本 {model_version} 与预测记录 {prediction.get('模型版本')} 不一致")
        slip["案例编号"] = prediction.get("案例编号")
        slip["模型版本"] = prediction.get("模型版本")
        slip["原类别"] = prediction.get("预测类别")
        if mismatches:
            slip["status"] = STATUS_NEED_BASIS
            slip["待补依据"] = "；".join(mismatches)
        rows.append(slip)
        return slip

    def _create_entry(self, values):
        """通用登记入口也走领用逻辑；没有预测记录时只能登记待补依据。"""
        candidate = values.get("预测记录编号") or values.get("预测编号")
        if candidate is None or not str(candidate).strip():
            return None, ["预测记录编号"]
        with store.edit(self.MODULE):
            claim = self.claim_reference(
                str(candidate).strip(),
                reviewer=str(values.get("复核人员") or ""),
                remark=str(values.get("附注") or ""),
                case_no=str(values.get("案例编号") or ""),
                model_version=str(values.get("模型版本") or ""),
                prediction_category=str(values.get("原类别") or ""),
            )
        return claim.get("entry"), ([] if claim.get("ok") else [])

    def register_pending_basis(self, slip_id: int, basis: str) -> tuple[dict[str, Any] | None, str]:
        with store.edit(self.MODULE):
            slip = store.find(self.MODULE, slip_id)
            if slip is None:
                return None, f"业务联 {slip_id} 不存在或已归档"
            slip["status"] = STATUS_NEED_BASIS
            slip["pending"] = True
            slip["abnormal"] = True
            slip["待补依据"] = basis or "送审资格无法核实，登记待补依据"
            return self._public(slip), f"业务联 {slip.get('业务联编号')} 已登记待补依据"

    def supplement_claim(self, slip_id: int, prediction_id: Any, remark: str = "") -> dict[str, Any]:
        """补领材料：必须指向业务联原来的预测，否则转为待补依据。"""
        with store.edit(self.MODULE):
            slip = store.find(self.MODULE, slip_id)
            if slip is None:
                return {"ok": False, "message": f"业务联 {slip_id} 不存在或已归档", "entry": None}
            original = slip.get("_prediction_id")
            requested = _as_text(prediction_id).strip()
            if original is None and requested.isdigit():
                # 待补依据的业务联补上具体预测后，直接绑定该预测再核对资格。
                prediction = store.find("prediction", int(requested))
                if prediction is not None:
                    same_case = self._other_case_slip(prediction)
                    if same_case is not None and same_case.get("id") != slip.get("id"):
                        slip["待补依据"] = (
                            f"案例 {prediction.get('案例编号')} 已由业务联 "
                            f"{same_case.get('业务联编号')} 指向预测记录 "
                            f"{same_case.get('预测记录编号')}，补领材料须指向原预测"
                        )
                        return {
                            "ok": False,
                            "message": slip["待补依据"],
                            "entry": self._public(slip),
                        }
                    slip["_prediction_id"] = prediction.get("id")
                    slip["_original_prediction"] = prediction.get("id")
                    slip["预测记录编号"] = prediction.get("id")
                    slip["案例编号"] = prediction.get("案例编号")
                    slip["模型版本"] = prediction.get("模型版本")
                    slip["原类别"] = prediction.get("预测类别")
                    slip["_snapshot"] = {
                        "案例编号": prediction.get("案例编号"),
                        "模型版本": prediction.get("模型版本"),
                        "预测类别": prediction.get("预测类别"),
                        "置信度": prediction.get("置信度"),
                    }
                    original = prediction.get("id")
                else:
                    slip["待补依据"] = f"预测记录 {requested} 不存在，资格无法核实"
                    return {"ok": False, "message": slip["待补依据"], "entry": self._public(slip)}
            if requested and original is not None and requested not in ("", _as_text(original)):
                slip["status"] = STATUS_NEED_BASIS
                slip["abnormal"] = True
                slip["待补依据"] = (
                    f"补领指向预测记录 {requested}，与原预测记录 {original} 不一致，资格无法核实"
                )
                return {
                    "ok": False,
                    "message": slip["待补依据"],
                    "entry": self._public(slip),
                }
            previous = slip.get("_material") or {}
            if previous:
                previous["status"] = "已补领"
                slip["_material"] = previous
            slip["附注"] = remark or slip.get("附注", "")
            # 补领回原预测即恢复送审资格，待补依据同时清空。
            slip["待补依据"] = ""
            slip["abnormal"] = False
            if slip.get("status") == STATUS_NEED_BASIS:
                slip["status"] = STATUS_PENDING_REVIEW
                slip["pending"] = True
            return {
                "ok": True,
                "message": f"补领材料仍指向原预测记录 {original}",
                "entry": self._public(slip),
            }

    # ------------------------------------------------------------------
    # 材料下载
    # ------------------------------------------------------------------
    def material_rows(self, slip: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """原件行固定为领用时的预测；同案例其他版本只作为后到结果。"""
        original: list[dict[str, Any]] = []
        later: list[dict[str, Any]] = []
        snapshot = slip.get("_snapshot") or {}
        claimed_id = slip.get("_original_prediction") or slip.get("_prediction_id")
        original.append({
            "材料编号": slip.get("材料编号") or "",
            "业务联编号": slip.get("业务联编号"),
            "预测记录编号": claimed_id,
            "案例编号": snapshot.get("案例编号") or slip.get("案例编号"),
            "模型版本": snapshot.get("模型版本") or slip.get("模型版本"),
            "原类别": snapshot.get("预测类别") or slip.get("原类别"),
            "置信度": snapshot.get("置信度"),
            "来源": "原件",
            "送审依据": "是",
        })
        for row in store.rows("prediction"):
            if row.get("id") == claimed_id:
                continue
            if _as_text(row.get("案例编号")) != _as_text(slip.get("案例编号")):
                continue
            later.append({
                "材料编号": slip.get("材料编号") or "",
                "业务联编号": slip.get("业务联编号"),
                "预测记录编号": row.get("id"),
                "案例编号": row.get("案例编号"),
                "模型版本": row.get("模型版本"),
                "原类别": row.get("预测类别"),
                "置信度": row.get("置信度"),
                "来源": "后到",
                "送审依据": "否",
            })
        return original, later

    def accept_material(self, slip_id: int) -> dict[str, Any]:
        """受理下载：只登记材料编号和受理状态，不改变已领用预测。"""
        with store.edit(self.MODULE):
            slip = store.find(self.MODULE, slip_id)
            if slip is None:
                return {"ok": False, "message": f"业务联 {slip_id} 不存在或已归档"}
            material = slip.get("_material") or {}
            if not slip.get("材料编号"):
                material["material_no"] = f"MAT-{slip.get('id'):04d}"
                slip["材料编号"] = material["material_no"]
            material.setdefault("material_no", slip["材料编号"])
            material["status"] = "已受理"
            material["resume_token"] = material["material_no"]
            slip["_material"] = material
            return {
                "ok": True,
                "message": f"材料 {slip['材料编号']} 已受理，下载可从原预测继续",
                "材料编号": slip["材料编号"],
                "material_no": slip["材料编号"],
                "resume_token": material["resume_token"],
                "status": "已受理",
                "预测记录编号": slip.get("预测记录编号"),
                "模型版本": slip.get("模型版本"),
                "原类别": slip.get("原类别"),
                "entry": self._public(slip),
            }

    def material_for_resume(self, slip: dict[str, Any], status: str) -> list[dict[str, Any]]:
        original, later = self.material_rows(slip)
        with store.edit(self.MODULE):
            slip = store.find(self.MODULE, slip.get("id"))
            if slip is None:
                return original + later
            if not slip.get("材料编号"):
                slip["材料编号"] = f"MAT-{slip.get('id'):04d}"
            material = slip.get("_material") or {}
            material["material_no"] = slip["材料编号"]
            material["resume_token"] = slip["材料编号"]
            material["status"] = status
            slip["_material"] = material
            original, later = self.material_rows(slip)
        return original + later

    def find_material_slip(self, material_no: str) -> dict[str, Any] | None:
        for slip in store.rows(self.MODULE):
            if not slip.get("材料编号"):
                continue
            if material_no in {
                _as_text(slip.get("材料编号")),
                _as_text((slip.get("_material") or {}).get("resume_token")),
                _as_text((slip.get("_material") or {}).get("material_no")),
            }:
                return slip
        return None

    # ------------------------------------------------------------------
    # 动作
    # ------------------------------------------------------------------
    def _run_action(self, entry_id: int, action: str, remark: str | None = None):
        if action == "登记待补依据":
            return self.register_pending_basis(entry_id, remark or "")
        slip = store.find(self.MODULE, entry_id)
        if slip is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        if target == STATUS_SUBMITTED:
            return self._submit(slip)
        slip["status"] = target
        slip["pending"] = target in (STATUS_PENDING_CLAIM, STATUS_PENDING_REVIEW, STATUS_NEED_BASIS)
        slip["abnormal"] = action in self.NEGATIVE_ACTIONS
        if target == STATUS_WITHDRAWN:
            slip["送审资格"] = "已撤回"
        if remark:
            slip["附注"] = remark
        return self._public(slip), f"{self.ENTITY}已{action}"

    def submit_by_case(self, reference: Any) -> tuple[dict[str, Any] | None, str]:
        """从业务联办结送审：reference 可为业务联编号、案例编号或预测编号。"""
        # 业务联编号优先，其次案例编号，最后才按具体预测记录核对。
        slip = self.find_case_reference(reference)
        if slip is None:
            slip = self.find_slip_by_reference(reference)
        if slip is None:
            return None, "未取得该案例的归因业务联，不能送审"
        qualified, _slip, reason = self.is_qualified(slip.get("业务联编号"))
        if not qualified:
            return self._public(slip), reason
        with store.edit(self.MODULE):
            return self._submit(slip)

    def _submit(self, slip: dict[str, Any]):
        """办结送审：只确认业务联指向的那一份预测，同案例后到结果不动。"""
        prediction_id = slip.get("_prediction_id")
        if not prediction_id:
            slip["status"] = STATUS_NEED_BASIS
            slip["abnormal"] = True
            slip["待补依据"] = "业务联未指向具体预测，送审资格无法核实"
            return self._public(slip), slip["待补依据"]
        prediction = store.find("prediction", int(prediction_id))
        if prediction is None:
            slip["status"] = STATUS_NEED_BASIS
            slip["abnormal"] = True
            slip["待补依据"] = f"预测记录 {prediction_id} 不存在，送审资格无法核实"
            return self._public(slip), slip["待补依据"]
        snapshot = slip.get("_snapshot") or {}
        if (_as_text(prediction.get("模型版本")) != _as_text(snapshot.get("模型版本")
                or slip.get("模型版本"))):
            slip["status"] = STATUS_NEED_BASIS
            slip["abnormal"] = True
            slip["待补依据"] = "实际模型版本与业务联不一致，资格无法核实"
            return self._public(slip), slip["待补依据"]
        if (_as_text(prediction.get("预测类别")) != _as_text(snapshot.get("预测类别")
                or slip.get("原类别"))):
            slip["status"] = STATUS_NEED_BASIS
            slip["abnormal"] = True
            slip["待补依据"] = "实际类别与业务联原类别不一致，资格无法核实"
            return self._public(slip), slip["待补依据"]
        with store.edit("prediction"):
            # 只把业务联指向的原预测置为已确认，同案例其他版本保持不变。
            prediction["status"] = "已确认"
            prediction["pending"] = False
        slip["status"] = STATUS_SUBMITTED
        slip["pending"] = False
        slip["abnormal"] = False
        slip["送审时间"] = "刚刚"
        return self._public(slip), f"业务联 {slip.get('业务联编号')} 已办结送审"




def material_csv(rows: list[dict[str, Any]]) -> str:
    columns = [
        "材料编号", "业务联编号", "预测记录编号", "案例编号", "模型版本",
        "原类别", "置信度", "来源", "送审依据",
    ]
    output = io.StringIO()
    output.write("﻿")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(columns)
    for row in rows:
        values = [row.get(column, "") for column in columns]
        writer.writerow([
            "'" + str(value) if str(value or "").startswith(("=", "+", "-", "@")) else value
            for value in values
        ])
    return output.getvalue()
