import io

path = r"e:/Python/pythonProjectAI/LLM/pyside/app/apps/english_learning/model.py"
src = open(path, encoding="utf-8").read()

# 1) 辅助函数 + 写作应用默认结构，插入到 collect_all_word_cards 之前
helper = '''
def _default_writing_app() -> Dict[str, Any]:
    return {
        "home": {"title": "写作", "free_title": "", "free_text": "", "body": "", "blocks": []},
        "collections": [],   # 一级节点（场景类），每个含 title/body/blocks/children
        "exams": [],         # 考核记录
    }


def _collect_from_writing_collections(ws: Dict[str, Any], card_type: str) -> List[Dict[str, Any]]:
    """从写作文集（一级→二级树）收集指定类型卡片，深度优先、主页之后。"""
    out: List[Dict[str, Any]] = []
    for node in (ws.get("writing", {}).get("collections") or []):
        if not isinstance(node, dict):
            continue
        label = str(node.get("title", "") or "写作文集")
        for nd in [node] + list(node.get("children") or []):
            if not isinstance(nd, dict):
                continue
            for b in (nd.get("blocks") or []):
                if not isinstance(b, dict):
                    continue
                cards = []
                if b.get("type") == card_type:
                    cards.append(b)
                elif b.get("type") == "card_block":
                    for c in (b.get("cards") or []):
                        if isinstance(c, dict) and c.get("type") == card_type:
                            cards.append(c)
                for c in cards:
                    out.append({"card": c, "source_label": label,
                               "source_id": str(nd.get("id", "")), "source_kind": "writing"})
    return out


'''

anchor = "def collect_all_word_cards"
assert anchor in src, "anchor not found"
if "_collect_from_writing_collections" not in src:
    src = src.replace(anchor, helper + anchor, 1)

# 2) 三个 collect 函数在口语场景段之前插入 collections 遍历
for fname, ctype in (("collect_all_word_cards", "word_card"),
                      ("collect_all_sentence_cards", "sentence_card"),
                      ("collect_all_knowledge", "knowledge_card")):
    start = src.index("def " + fname + "(")
    end = src.find("\ndef ", start + 10)
    if end == -1:
        end = len(src)
    seg = src[start:end]
    marker = "# 3) 口语场景（深度优先）"
    idx = seg.find(marker)
    assert idx != -1, fname
    ins = ('    # 2.5) 写作文集 collections 树（深度优先，主页之后）\n'
           '    out.extend(_collect_from_writing_collections(ws, "%s"))\n\n' % ctype)
    seg2 = seg[:idx] + ins + seg[idx:]
    src = src[:start] + seg2 + src[end:]

# 3) ensure_workspace_shape 初始化 writing
old = '    d.setdefault("spoken_scenes", [])        # 口语二级场景（category → title）'
new = (old + '\n    # 写作应用（七、写作）：首页 / 文集（一级→二级树）/ 考核\n'
       '    if not isinstance(d.get("writing"), dict):\n'
       '        d["writing"] = _default_writing_app()')
assert old in src, "ensure anchor not found"
src = src.replace(old, new, 1)

open(path, "w", encoding="utf-8").write(src)
print("model patched OK")
