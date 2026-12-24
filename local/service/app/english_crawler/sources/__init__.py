"""爬虫数据源适配器集合。"""

from app.english_crawler.sources.base_adapter import BaseDictAdapter
from app.english_crawler.sources.youdao_adapter import YoudaoAdapter
from app.english_crawler.sources.iciba_adapter import IcibaAdapter
from app.english_crawler.sources.oald_adapter import OaldAdapter

__all__ = ["BaseDictAdapter", "YoudaoAdapter", "IcibaAdapter", "OaldAdapter"]
