"""英语学习模块 UI 组件集合。"""

from app.apps.english_learning.widgets.word_search_bar import WordSearchBar
from app.apps.english_learning.widgets.mini_dict_popup import MiniDictPopup
from app.apps.english_learning.widgets.home_dashboard import HomeDashboard
from app.apps.english_learning.widgets.settings_panel import SettingsPanel
from app.apps.english_learning.widgets.unified_search_bar import UnifiedSearchBar
from app.apps.english_learning.widgets.word_detail_panel import WordDetailPanel
from app.apps.english_learning.widgets.phrase_panel import (
    PhraseLeftPanel,
    PhraseDetailPanel,
    PhraseDependencyDialog,
    PhraseCard,
)
from app.apps.english_learning.widgets.sentence_panel import (
    SentenceTreePanel,
    SentenceListPanel,
    SentenceDetailPanel,
    SentenceDependencyDialog,
)
from app.apps.english_learning.widgets.import_dialog import (
    ImportWordsDialog,
    ImportPhrasesDialog,
    ImportSentencesDialog,
)

__all__ = [
    "WordSearchBar",
    "MiniDictPopup",
    "HomeDashboard",
    "SettingsPanel",
    "UnifiedSearchBar",
    "WordDetailPanel",
    "PhraseLeftPanel",
    "PhraseDetailPanel",
    "PhraseDependencyDialog",
    "PhraseCard",
    "SentenceTreePanel",
    "SentenceListPanel",
    "SentenceDetailPanel",
    "SentenceDependencyDialog",
    "ImportWordsDialog",
    "ImportPhrasesDialog",
    "ImportSentencesDialog",
]

