"""英语词典爬虫服务 — 用 Playwright 从有道/爱词霸/牛津等固定网站爬取单词信息（不依赖 AI）。"""

from app.english_crawler.router import router as english_crawler_router

__all__ = ["english_crawler_router"]
