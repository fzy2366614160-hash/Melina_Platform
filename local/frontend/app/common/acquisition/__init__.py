"""Information acquisition contract — RSS registry, mappers, backend client."""

from app.common.acquisition.contracts import AcquiredItem, FeedSourceSpec, FetchResult
from app.common.acquisition.registry import FeedRegistry, subscriptions_file_path
from app.common.acquisition.rss_client import RssAcquisitionClient

__all__ = [
    "AcquiredItem",
    "FeedRegistry",
    "FeedSourceSpec",
    "FetchResult",
    "RssAcquisitionClient",
    "subscriptions_file_path",
]
