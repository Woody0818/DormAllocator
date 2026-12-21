"""可替换的策略接口。两阶段、公平评价与局部调整已有实际模块。"""
from typing import Protocol
class AllocationStrategy(Protocol):
    def solve(self, people, config, seconds: float): ...
