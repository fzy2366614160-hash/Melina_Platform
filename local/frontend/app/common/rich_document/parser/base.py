"""Rich Parser 抽象基类。"""

from __future__ import annotations

from abc import ABC, abstractmethod

from app.common.rich_document.ast import DocumentAST
from app.common.rich_document.preprocess import PreprocessResult


class RichParser(ABC):
    @abstractmethod
    def parse(self, text: str, *, preprocess: PreprocessResult) -> DocumentAST:
        raise NotImplementedError
