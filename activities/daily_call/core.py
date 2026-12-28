"""APP打电话领话费 · 页面模型（零依赖）。

只描述活动页 `userInfo` 的语义：格子定奖品、按钮状态、打卡/发奖判定。
拨号与通话判定在手机端由原生完成，本包不做模拟。
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import NamedTuple

GEAR_DAYS = {3: "gear_3", 8: "gear_8", 14: "gear_14", 23: "gear_23"}
CATALOG = {                                     # desc -> (格上名称, 面额)
    "daily": ("0.2元话费券", 0.2),
    "gear_3": ("1元话费兑换券", 1.0),
    "gear_8": ("1.5元话费兑换券", 1.5),
    "gear_14": ("3元话费兑换券", 3.0),
    "gear_23": ("5元话费兑换券", 5.0),
}
BTN_TEXT = {"1": "我要参与得话费", "2": "升级APP再打电话", "3": "立即打电话",
            "4": "今日已完成", "5": "今日奖品已抢光"}


class ButtonState(str, Enum):
    JOIN, UPDATE, CALL, DONE, CLEAN = "1", "2", "3", "4", "5"

    @property
    def label(self) -> str:
        return BTN_TEXT[self.value]


class ClaimStatus(str, Enum):
    WAITING, PENDING, ISSUED, SOLD_OUT = "待打卡", "待领取", "已到账", "已抢光"


class Spec(NamedTuple):
    name: str
    amount: float
    is_gear: bool


@dataclass
class Cell:
    """日历上的一格 = fiveDays[]：未打卡时 dayStr/finish/reward 均为 None，但 desc 已定。"""

    num: int
    desc: str = "daily"
    day_str: str | None = None
    finish_status: str | None = None
    reward_status: str | None = None

    @property
    def prize(self) -> Spec:
        return Spec(*CATALOG.get(self.desc, CATALOG['daily']), self.desc.startswith("gear"))

    @property
    def prize_name(self) -> str:
        return self.prize.name

    @property
    def amount(self) -> float:
        return self.prize.amount

    @property
    def checked_in(self) -> bool:
        return self.finish_status == "1"

    @property
    def claim_status(self) -> ClaimStatus:
        if not self.checked_in:
            return ClaimStatus.WAITING
        return {"1": ClaimStatus.ISSUED, "3": ClaimStatus.SOLD_OUT}.get(
            self.reward_status, ClaimStatus.PENDING)


@dataclass
class UserInfo:
    today_str: str
    home_btn_status: str
    join_status: str
    five_days: list[Cell] = field(default_factory=list)

    @property
    def button(self) -> ButtonState:
        try:
            return ButtonState(self.home_btn_status)
        except ValueError:
            return ButtonState.CALL

    @property
    def calendar(self) -> list[Cell]:
        return sorted(self.five_days, key=lambda c: c.num)

    @property
    def month(self) -> str:
        return self.today_str[:6]

    def date_label(self, cell: Cell) -> str:
        """格子日期：月份取自页面 todayStr，日号即 num。"""
        return cell.day_str or f"{self.month}{cell.num:02d}"

    def today_record(self) -> Cell | None:
        return next((c for c in self.five_days if c.day_str == self.today_str), None)
