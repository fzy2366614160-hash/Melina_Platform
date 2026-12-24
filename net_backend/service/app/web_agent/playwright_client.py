"""网页 Playwright 自动化客户端 — 通用 DOM 对话抓取。"""

from __future__ import annotations

import base64
import json
import os
import random
import re
import time
from dataclasses import dataclass, field
from html import escape
from typing import Callable, Optional
from urllib.parse import urljoin, urlparse

try:
    from playwright.sync_api import BrowserContext, Page, Playwright, sync_playwright
except ImportError:  # 本地安装包不带浏览器自动化
    BrowserContext = Page = Playwright = object  # type: ignore[misc, assignment]
    sync_playwright = None

from app.web_agent.conversation_store import ChatMessage, ConversationStore, SessionStore

StreamCallback = Callable[[str, str], None]
StatusCallback = Callable[[str, str], None]  # phase, status_label

PHASE_LABELS = {
    "idle": "等待回复",
    "searching": "查找资料中",
    "generating": "生成中",
    "completed": "已完成",
}


@dataclass
class ReplyResult:
    text: str = ""
    html: str = ""
    images: list[str] = field(default_factory=list)
    error: Optional[str] = None

    @property
    def ok(self) -> bool:
        return self.error is None


_PAGE_HELPERS = """
function _visible(el) {
    if (!el) return false;
    const style = window.getComputedStyle(el);
    if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return false;
    const rect = el.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0;
}

function _getTextarea() {
    const selectors = [
        'textarea[data-testid="chat_input_input"]',
        '[data-testid="chat_input"] textarea',
        '.chat-input textarea',
        '.chat-input [contenteditable="true"]',
        'textarea.semi-input-textarea',
        'textarea[placeholder*="发消息"]',
        'textarea[placeholder*="消息"]',
        'textarea[placeholder*="输入"]',
        'footer textarea',
        '[contenteditable="true"][role="textbox"]',
        'div[contenteditable="true"]',
        'textarea',
    ];
    for (const sel of selectors) {
        const el = document.querySelector(sel);
        if (el && _visible(el)) return el;
    }
    return null;
}

function _className(el) {
    if (!el) return '';
    const c = el.className;
    if (typeof c === 'string') return c;
    if (c && c.baseVal) return c.baseVal;
    return '';
}

function _hasBlockingLoginModal() {
    const modals = [...document.querySelectorAll('div, section, dialog')].filter(el => {
        if (!_visible(el)) return false;
        const meta = (_className(el) + ' ' + (el.getAttribute('data-testid') || '')).toLowerCase();
        if (!/login|passport|captcha|verify|auth/.test(meta)) return false;
        const rect = el.getBoundingClientRect();
        return rect.width > 280 && rect.height > 180;
    });
    return modals.length > 0;
}

function _checkLoginUI() {
    if (_hasBlockingLoginModal()) {
        return { ready: false, reason: 'login_modal' };
    }

    const input = _getTextarea();
    if (!input) {
        return { ready: false, reason: 'no_input' };
    }

    const rect = input.getBoundingClientRect();
    if (rect.width < 40 || rect.height < 12) {
        return { ready: false, reason: 'input_hidden' };
    }

    const disabled = input.disabled || input.readOnly;
    const ariaDisabled = input.getAttribute('aria-disabled') === 'true';
    if (disabled || ariaDisabled) {
        return { ready: false, reason: 'input_disabled' };
    }

    const placeholder = (
        input.placeholder
        || input.getAttribute('data-placeholder')
        || input.getAttribute('aria-label')
        || ''
    ).toLowerCase();
    const isChatInput = (
        /消息|输入|问|chat|创作|发/.test(placeholder)
        || input.tagName === 'TEXTAREA'
        || input.isContentEditable
    );

    if (!isChatInput) {
        return { ready: false, reason: 'not_chat_input' };
    }

    return { ready: true, reason: 'ok' };
}

function _nodeMeta(el) {
    const cls = typeof el.className === 'string' ? el.className : '';
    const testId = el.getAttribute('data-testid') || '';
    const role = el.getAttribute('role') || '';
    return (cls + ' ' + testId + ' ' + role).toLowerCase();
}

function _isSuggestionNode(el) {
    if (!el || el.nodeType !== 1) return false;
    const meta = _nodeMeta(el);
    if (/suggest|recommend|follow.?up|related.?question|prompt.?list|question.?guide|message.?suggest|guide.?question|next.?question|chip|pill/.test(meta)) {
        return true;
    }
    let p = el.parentElement;
    for (let i = 0; i < 4 && p; i++) {
        const pm = _nodeMeta(p);
        if (/suggest|recommend|follow.?up|related.?question|prompt.?list|question.?guide|message.?suggest|guide.?question|next.?question/.test(pm)) {
            return true;
        }
        p = p.parentElement;
    }
    return false;
}

function _isSearchStatusText(text) {
    const t = (text || '').trim();
    if (!t) return false;
    if (/^(?:找到|已找到|参考|检索到|搜索到|查阅到)\s*\d+\s*篇(?:资料|内容|结果|来源|网页)?[。．.]?$/.test(t)) return true;
    if (/^(?:正在搜索|搜索中|查阅资料|资料搜索|正在查阅|查找资料|检索中|正在思考|思考中|正在分析|整理中|正在生成|生成中)[。．.]?$/.test(t)) return true;
    return false;
}

function _stripSearchStatusText(text) {
    const t = (text || '').trim();
    if (!t) return '';
    if (_isSearchStatusText(t)) return '';
    return t.replace(
        /^(?:找到|已找到|参考|检索到|搜索到|查阅到)\s*\d+\s*篇(?:资料|内容|结果|来源|网页)?[。．.]?\s*(?:\\n|$)/,
        ''
    ).trim();
}
function _isSuggestionText(text) {
    const t = (text || '').trim();
    if (!t) return true;
    // 仅匹配带箭头的推荐追问 chip，不能把普通问句回复当成推荐项
    if (t.endsWith('→') || t.endsWith('->')) return true;
    if (t.length <= 36 && /^(?:→|->)/.test(t)) return true;
    return false;
}

function _isActionBarNode(el) {
    const meta = _nodeMeta(el);
    return /action|toolbar|feedback|feed-back|message-action|operate|operation|copy|thumb|reference-bar/.test(meta);
}

function _cleanText(value) {
    return (value || '').replace(/\\u00a0/g, ' ').replace(/\\n{3,}/g, '\\n\\n').trim();
}

function _getMessageLists() {
    return [...document.querySelectorAll(
        '[class*="message-list-"], .container-PvPoAn, .scroll-view-OEiNXD, [data-testid="message-list"]'
    )].filter(_visible);
}

function _getTurnRole(root) {
    if (
        root.matches('[data-testid="send_message"], [class*="send-message"]')
        || root.querySelector('[data-testid="send_message"], [class*="send-message"]')
        || root.matches('[class*="bg-g-send-msg-bubble"]')
        || root.querySelector('[class*="bg-g-send-msg-bubble"]')
        || root.querySelector('[data-foundation-type="send-message-action-bar"]')
    ) return 'user';
    if (
        root.matches('[data-testid="receive_message"], [data-testid*="receive_message"], [class*="receive-message"]')
        || root.querySelector('[data-testid="receive_message"], [data-testid*="receive_message"], [class*="receive-message"]')
        || root.matches('[class*="bg-g-receive-msg-bubble"]')
        || root.querySelector('[class*="bg-g-receive-msg-bubble"]')
        || root.querySelector('[data-foundation-type="receive-message-action-bar"]')
    ) return 'assistant';
    if (
        (root.matches('[class*="inner-item-"], [class*="top-item-"]')
            || root.closest('[class*="inner-item-"], [class*="top-item-"]'))
        && (root.matches('.flow-markdown-body, .md-box-root, [class*="md-box-root"]')
            || root.querySelector('.flow-markdown-body, .md-box-root, [class*="md-box-root"]'))
        && !root.matches('[class*="bg-g-send-msg-bubble"]')
        && !root.querySelector('[class*="bg-g-send-msg-bubble"]')
    ) return 'assistant';
    return '';
}

function _findContentNode(root) {
    const selectors = [
        '.flow-markdown-body',
        '.md-box-root',
        '[class*="md-box-root"]',
        '[data-testid="message_text_content"]',
        '[data-testid="message_content"]',
        '[class*="bg-g-receive-msg-bubble"]',
        '[class*="bg-g-send-msg-bubble"]',
        '[class*="message-text"]',
        '[class*="message-content"]',
    ];
    for (const sel of selectors) {
        const node = root.matches(sel) ? root : root.querySelector(sel);
        if (node && _visible(node)) return node;
    }
    return root;
}

function _extractReceiveContent(receiveRoot) {
    const clone = _findContentNode(receiveRoot).cloneNode(true);

    clone.querySelectorAll(
        '[class*="suggest"], [class*="recommend"], [class*="follow"], [class*="related"], ' +
        '[class*="prompt"], [class*="question-guide"], [class*="message-suggest"], ' +
        '[class*="guide-question"], [class*="next-question"], [data-testid*="suggest"], ' +
        '[data-foundation-type="receive-message-action-bar"], [data-foundation-type="send-message-action-bar"]'
    ).forEach(n => n.remove());

    clone.querySelectorAll('button, [role="button"], a, div, span').forEach(el => {
        if (_isSuggestionNode(el) || _isActionBarNode(el)) {
            el.remove();
            return;
        }
        if (el.closest('.flow-markdown-body, .md-box-root, [class*="md-box-root"]')) {
            return;
        }
        const t = (el.innerText || '').trim();
        if (_isSuggestionText(t) && el.children.length === 0) el.remove();
    });

    clone.querySelectorAll('*').forEach(el => {
        const t = (el.innerText || '').trim();
        if (/^(?:参考|找到|已找到|检索到|搜索到|查阅到)\s*\d+\s*篇(?:资料|内容|结果|来源|网页)?/.test(t) && t.length < 40) {
            el.remove();
        }
    });

    return {
        text: _cleanText(clone.innerText || clone.textContent || ''),
        html: clone.innerHTML || '',
    };
}

function _getChatTurns() {
    const messageLists = _getMessageLists();
    if (!messageLists.length) return [];

    const itemSelectors = [
        '[class*="inner-item-"]',
        '[class*="top-item-"]',
        '[class*="item-kDun2N"]',
        '[data-testid="union_message"]',
        '[data-testid="message-block-container"]',
        '[data-message-id]',
        '[class*="bg-g-send-msg-bubble"]',
        '[class*="bg-g-receive-msg-bubble"]',
    ];

    const allRoots = [];
    const seen = new Set();
    for (const messageList of messageLists) {
        for (const sel of itemSelectors) {
            messageList.querySelectorAll(sel).forEach(el => {
                if (!seen.has(el)) {
                    seen.add(el);
                    allRoots.push(el);
                }
            });
        }
    }

    const roots = allRoots
        .filter(el => _visible(el))
        .filter((el, index, items) => !items.some((other, i) => i !== index && other.contains(el)));

    const turns = [];
    for (const el of roots) {
        const role = _getTurnRole(el);
        if (role !== 'user' && role !== 'assistant') continue;
        const content = _extractReceiveContent(el);
        if (!content.text) continue;
        // 助手正文即使以问号结尾也是有效回复，不能按推荐 chip 规则丢弃
        if (role === 'user' && _isSuggestionText(content.text)) continue;
        turns.push({ role, text: content.text, html: content.html, el });
    }

    turns.sort((a, b) => {
        if (!a.el || !b.el) return 0;
        const pos = a.el.compareDocumentPosition(b.el);
        return pos & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1;
    });

    const deduped = [];
    const keys = new Set();
    for (const turn of turns) {
        const key = turn.role + '::' + turn.text.slice(0, 120);
        if (keys.has(key)) continue;
        keys.add(key);
        deduped.push({ role: turn.role, text: turn.text, html: turn.html, el: turn.el });
    }
    return deduped;
}

function _getUserTurns() {
    return _getChatTurns().filter(t => t.role === 'user');
}

function _getAssistantTurns() {
    return _getChatTurns().filter(t => t.role === 'assistant');
}

function _getLastUserTurnIndex(turns) {
    turns = turns || _getChatTurns();
    for (let i = turns.length - 1; i >= 0; i--) {
        if (turns[i].role === 'user') return i;
    }
    return -1;
}

function _getAssistantTurnAfterLastUser(turns) {
    turns = turns || _getChatTurns();
    const lastUserIdx = _getLastUserTurnIndex(turns);
    for (let i = turns.length - 1; i > lastUserIdx; i--) {
        if (turns[i].role === 'assistant' && turns[i].text) return turns[i];
    }
    return null;
}

function _getLastAssistantElement() {
    const turns = _getChatTurns();
    for (let i = turns.length - 1; i >= 0; i--) {
        if (turns[i].role === 'assistant' && turns[i].el) return turns[i].el;
    }
    const markdowns = [...document.querySelectorAll(
        '.flow-markdown-body, .md-box-root, [class*="md-box-root"]'
    )].filter(el => _visible(el) && _getTurnRole(el) !== 'user');
    return markdowns.length ? markdowns[markdowns.length - 1] : null;
}

function _getLastReceiveElement() {
    return _getLastAssistantElement();
}

function _getLastUnionMessage() {
    const turns = _getChatTurns();
    if (turns.length) return turns[turns.length - 1].el;
    const lists = _getMessageLists();
    return lists.length ? lists[lists.length - 1] : null;
}

function _countReceiveMessages() {
    return _getAssistantTurns().length;
}

function _getRawAssistantSnapshot() {
    const turns = _getAssistantTurns();
    const last = turns.at(-1);
    if (last) {
        return {
            text: last.text,
            html: last.html,
            textLen: last.text.length,
            htmlLen: (last.html || '').length,
        };
    }
    const el = _getLastAssistantElement();
    if (!el) return { text: '', html: '', textLen: 0, htmlLen: 0 };
    const content = _extractReceiveContent(el);
    return {
        text: content.text,
        html: content.html,
        textLen: content.text.length,
        htmlLen: (content.html || '').length,
    };
}

function _captureReplyBaseline() {
    const snap = _getRawAssistantSnapshot();
    const assistantTurns = _getAssistantTurns();
    const userTurns = _getUserTurns();
    const lastAssistant = assistantTurns.length ? assistantTurns[assistantTurns.length - 1] : null;
    return {
        count: assistantTurns.length,
        assistantCount: assistantTurns.length,
        receiveCount: assistantTurns.length,
        userCount: userTurns.length,
        unionCount: _getChatTurns().length,
        text: lastAssistant ? lastAssistant.text : '',
        rawTextLen: snap.textLen,
        rawHtmlLen: snap.htmlLen,
        rawSnapshot: snap.text.slice(0, 300),
    };
}

function _hasStopButton() {
    const areas = [
        document.querySelector('footer'),
        document.querySelector('[class*="input"]'),
        document.querySelector('[class*="editor"]'),
        document.querySelector('[class*="chat-input"]'),
    ].filter(Boolean);
    const scope = areas.length ? areas : [document.body];
    for (const root of scope) {
        for (const btn of root.querySelectorAll('button, [role="button"]')) {
            const label = (btn.innerText || btn.getAttribute('aria-label') || '').trim();
            if (_visible(btn) && /^停止$|^Stop$|停止生成/.test(label)) return true;
        }
    }
    return false;
}

function _getShortStatusText(scope) {
    if (!scope) return '';
    const words = [
        '正在搜索', '搜索中', '查阅资料', '资料搜索', '正在查阅', '查找资料', '检索中',
        '正在思考', '思考中', '正在分析', '整理中', '正在生成', '生成中',
    ];
    for (const el of scope.querySelectorAll('span, div, p, label')) {
        if (!_visible(el)) continue;
        const t = (el.innerText || '').trim();
        if (t.length < 2 || t.length > 40) continue;
        if (words.some(w => t === w || t.startsWith(w))) return t;
        if (/^(?:找到|已找到|参考|检索到|搜索到|查阅到)\s*\d+\s*篇/.test(t)) return t;
    }
    return '';
}

function _hasSpinnerInScope(scope) {
    if (!scope) return false;
    const sels = [
        '[class*="loading"]', '[class*="spin"]', '[class*="thinking"]',
        '[class*="generating"]', '[class*="searching"]', '[aria-busy="true"]',
    ];
    for (const sel of sels) {
        for (const el of scope.querySelectorAll(sel)) {
            if (!_visible(el)) continue;
            const t = (el.innerText || '').trim();
            if (t.length > 80) continue;
            const rect = el.getBoundingClientRect();
            if (rect.width > 0 && rect.height > 0 && rect.width < 120 && rect.height < 120) return true;
        }
    }
    return false;
}

function _hasActiveStatusInLatestTurn(contentLen, contentText) {
    const meaningfulLen = _stripSearchStatusText(contentText || '').length;
    if (_isSearchStatusText(contentText || '')) return true;
    if (meaningfulLen > 0 && meaningfulLen <= 80) {
        // 已有实质正文时，不再因短状态卡住
    } else if (meaningfulLen === 0 && (contentText || '').trim()) {
        return true;
    }
    const lastUnion = _getLastUnionMessage();
    if (!lastUnion) return false;
    if (_getShortStatusText(lastUnion)) return true;
    if (meaningfulLen < 30 && _hasSpinnerInScope(lastUnion)) return true;
    return false;
}

function _isBaselineAssistantReply(baseline, text) {
    const body = (text || '').trim();
    const base = ((baseline && baseline.rawSnapshot) || (baseline && baseline.text) || '').trim();
    if (!body || !base) return false;
    if (body === base) return true;
    if (body.length <= base.length && base.startsWith(body)) return true;
    return false;
}

function _awaitingAssistantReply(baseline) {
    const turns = _getChatTurns();
    if (!turns.length) return false;
    const last = turns[turns.length - 1];
    if (last.role === 'user') return true;
    const baselineUserCount = (baseline && baseline.userCount) || 0;
    const baselineAssistantCount = (baseline && baseline.assistantCount) || (baseline && baseline.count) || 0;
    if (_getUserTurns().length > baselineUserCount
        && _getAssistantTurns().length <= baselineAssistantCount) {
        return true;
    }
    return false;
}

function _hasNewAssistantReply(baseline, snap) {
    const assistantTurns = _getAssistantTurns();
    const baselineAssistantCount = (baseline && baseline.assistantCount) || (baseline && baseline.count) || 0;
    const replyAfterUser = _getAssistantTurnAfterLastUser();
    if (replyAfterUser) {
        if (!_isBaselineAssistantReply(baseline, replyAfterUser.text)) return true;
    }
    if (assistantTurns.length > baselineAssistantCount) return true;
    if (snap.textLen > (baseline.rawTextLen || 0) + 2) return true;
    if (snap.htmlLen > (baseline.rawHtmlLen || 0) + 30) return true;
    if (snap.text && baseline.rawSnapshot && snap.text !== baseline.rawSnapshot && snap.textLen >= 2) {
        if (!_isBaselineAssistantReply(baseline, snap.text)) return true;
    }
    return false;
}

function _getReplyProgress(baseline) {
    baseline = baseline || _captureReplyBaseline();
    const assistantTurns = _getAssistantTurns();
    const last = assistantTurns.at(-1);
    const snap = _getRawAssistantSnapshot();
    const lastText = (last && last.text) || '';
    const lastHtml = (last && last.html) || '';
    const text = snap.text.length >= lastText.length ? snap.text : lastText;
    const html = (snap.html || '').length >= lastHtml.length ? snap.html : lastHtml;
    const contentLen = Math.max(text.length, snap.textLen);
    const hasStop = _hasStopButton();
    const lastUnion = _getLastUnionMessage();
    const statusLabel = _getShortStatusText(lastUnion);
    const awaiting = _awaitingAssistantReply(baseline);
    const hasNewAssistant = _hasNewAssistantReply(baseline, snap);
    const replyAfterUser = _getAssistantTurnAfterLastUser();
    const displayText = (replyAfterUser && replyAfterUser.text) || (hasNewAssistant ? text : '');
    const displayHtml = (replyAfterUser && replyAfterUser.html) || (hasNewAssistant ? html : '');
    const meaningfulText = _stripSearchStatusText(displayText);
    const displayLen = meaningfulText.length;
    const isSearchStatusOnly = _isSearchStatusText(displayText) || (displayText && displayLen < 2);
    const active = _hasActiveStatusInLatestTurn(displayLen || contentLen, displayText);

    const isSearchStatus = /搜索|查阅|检索|查找资料|分析|思考|整理|找到.*篇/.test(statusLabel);
    let phase = 'idle';

    if (awaiting || hasStop || active || isSearchStatusOnly) {
        phase = (isSearchStatus || isSearchStatusOnly || displayLen < 5) ? 'searching' : 'generating';
    } else if (hasNewAssistant && displayLen >= 2) {
        phase = 'completed';
    }

    return {
        phase,
        statusLabel: statusLabel || (isSearchStatusOnly ? displayText : ''),
        count: _getAssistantTurns().length,
        text: meaningfulText || (isSearchStatusOnly ? '' : displayText),
        html: displayHtml,
        rawText: snap.text,
        rawHtml: snap.html,
        rawTextLen: snap.textLen,
        rawHtmlLen: snap.htmlLen,
        hasStop,
        hasNew: hasNewAssistant,
        hasNewAssistant,
        awaiting,
        active,
        isSearchStatusOnly,
        contentLen: displayLen || contentLen,
        isBaseline: _isBaselineAssistantReply(baseline, meaningfulText || displayText || snap.text),
    };
}

function _packReplyTurn(turn) {
    if (!turn) return { text: '', html: '', images: [] };
    const tmp = document.createElement('div');
    tmp.innerHTML = turn.html || '';
    const images = [...tmp.querySelectorAll('img')]
        .map(img => img.currentSrc || img.src)
        .filter(Boolean);
    const text = _stripSearchStatusText(turn.text || '');
    return { text, html: turn.html || '', images };
}

function _extractLastReply() {
    const replyAfterUser = _getAssistantTurnAfterLastUser();
    if (replyAfterUser) return _packReplyTurn(replyAfterUser);

    const turns = _getAssistantTurns();
    const last = turns.at(-1);
    if (last) return _packReplyTurn(last);

    const el = _getLastAssistantElement();
    if (!el) return { text: '', html: '', images: [] };
    const content = _extractReceiveContent(el);
    const tmp = document.createElement('div');
    tmp.innerHTML = content.html || '';
    const images = [...tmp.querySelectorAll('img')]
        .map(img => img.currentSrc || img.src)
        .filter(Boolean);
    return { text: content.text || '', html: content.html || '', images };
}

function _startReplyWatcher(baseline) {
    if (window.__doubaoWatch && window.__doubaoWatch.observer) {
        window.__doubaoWatch.observer.disconnect();
    }
    const root = document.querySelector('[class*="message-list-"]')
        || document.querySelector('.container-PvPoAn')
        || document.querySelector('[class*="conversation"]')
        || document.querySelector('main')
        || document.body;

    const watch = {
        rev: 0,
        baseline: baseline || { count: 0, text: '' },
        phase: 'idle',
        statusLabel: '',
        text: '',
        html: '',
        hasStop: false,
        hasNew: false,
        active: false,
    };

    const tick = () => {
        const p = _getReplyProgress(watch.baseline);
        const changed = (
            p.phase !== watch.phase
            || p.text !== watch.text
            || p.rawText !== watch.rawText
            || p.rawHtmlLen !== watch.rawHtmlLen
            || p.statusLabel !== watch.statusLabel
            || p.hasStop !== watch.hasStop
            || p.awaiting !== watch.awaiting
            || p.hasNewAssistant !== watch.hasNewAssistant
            || p.isSearchStatusOnly !== watch.isSearchStatusOnly
        );
        if (changed) {
            watch.phase = p.phase;
            watch.statusLabel = p.statusLabel;
            watch.text = p.text;
            watch.html = p.html;
            watch.rawText = p.rawText;
            watch.rawHtml = p.rawHtml;
            watch.rawTextLen = p.rawTextLen;
            watch.rawHtmlLen = p.rawHtmlLen;
            watch.contentLen = p.contentLen;
            watch.hasStop = p.hasStop;
            watch.hasNew = p.hasNew;
            watch.hasNewAssistant = p.hasNewAssistant;
            watch.awaiting = p.awaiting;
            watch.active = p.active;
            watch.isSearchStatusOnly = p.isSearchStatusOnly;
            watch.isBaseline = p.isBaseline;
            watch.rev += 1;
        }
    };

    tick();
    const observer = new MutationObserver(() => tick());
    observer.observe(root, {
        childList: true,
        subtree: true,
        characterData: true,
        attributes: true,
        attributeFilter: ['class', 'style', 'aria-busy', 'aria-label'],
    });
    watch.observer = observer;
    watch.tick = tick;
    window.__doubaoWatch = watch;
}

function _stopReplyWatcher() {
    if (window.__doubaoWatch && window.__doubaoWatch.observer) {
        window.__doubaoWatch.observer.disconnect();
    }
    window.__doubaoWatch = null;
}

function _readReplyWatcher() {
    if (window.__doubaoWatch && window.__doubaoWatch.tick) {
        window.__doubaoWatch.tick();
    }
    return window.__doubaoWatch || {
        rev: 0, phase: 'idle', statusLabel: '', text: '', html: '',
        rawText: '', rawHtml: '', rawTextLen: 0, rawHtmlLen: 0, contentLen: 0,
        hasStop: false, hasNew: false, hasNewAssistant: false, awaiting: false,
        active: false, isBaseline: false, isSearchStatusOnly: false,
    };
}

function _getSidebarRoot() {
    const selectors = [
        '[class*="sidebar"]',
        '[class*="side-bar"]',
        '[class*="sider"]',
        '[data-testid*="sidebar"]',
        '[class*="conversation-list"]',
        'aside',
    ];
    for (const sel of selectors) {
        for (const el of document.querySelectorAll(sel)) {
            if (!_visible(el)) continue;
            const rect = el.getBoundingClientRect();
            if (rect.width > 80 && rect.width < 420 && rect.height > 200) {
                if (el.querySelector('button, [role="button"], a, li')) return el;
            }
        }
    }
    for (const el of document.querySelectorAll('button, [role="button"], div, span')) {
        const t = (el.innerText || '').trim();
        if (t === '新对话' && _visible(el)) {
            let p = el.parentElement;
            for (let i = 0; i < 10 && p; i++) {
                const rect = p.getBoundingClientRect();
                if (rect.width > 100 && rect.width < 450 && rect.left < 420) return p;
                p = p.parentElement;
            }
        }
    }
    return null;
}

function _findClickableWithText(root, text, exact) {
    root = root || document.body;
    const nodes = root.querySelectorAll('button, [role="button"], a, div, li, span');
    for (const el of nodes) {
        if (!_visible(el)) continue;
        const t = (el.innerText || el.textContent || '').trim().replace(/\\s+/g, ' ');
        if (exact ? t === text : t.includes(text)) {
            let clickEl = el;
            if (el.tagName === 'SPAN' && el.parentElement) {
                const parent = el.parentElement.closest('button, [role="button"], a, [class*="item"], li');
                if (parent) clickEl = parent;
            }
            return clickEl;
        }
    }
    return null;
}

function _getConversationItems(root) {
    root = root || _getSidebarRoot();
    if (!root) return [];
    const items = [];
    const seen = new Set();
    const selectors = [
        '[class*="conversation-item"]',
        '[class*="chat-item"]',
        '[class*="thread-item"]',
        '[class*="history-item"]',
        '[class*="session-item"]',
        '[data-testid*="conversation"]',
        '[class*="item-"]',
        'li',
        'a',
    ];
    for (const sel of selectors) {
        root.querySelectorAll(sel).forEach(el => {
            if (!el || seen.has(el)) return;
            const t = (el.innerText || '').trim().split('\\n')[0].trim();
            if (!t || t.length > 80) return;
            if (t === '新对话' || /^(设置|登录|帮助|反馈|下载)/.test(t)) return;
            const rect = el.getBoundingClientRect();
            if (rect.height < 10 || rect.width < 30) return;
            seen.add(el);
            items.push({ title: t, el });
        });
    }
    return items;
}

function _isTitleNoise(text) {
    const t = (text || '').trim();
    if (!t) return true;
    if (t === '新对话') return true;
    if (/^(设置|登录|帮助|反馈|下载|豆包|搜索)/.test(t)) return true;
    if (/^AI 生成/.test(t) || /请谨慎/.test(t)) return true;
    if (t.length > 80) return true;
    return false;
}

function _getMainChatRoot() {
    const selectors = [
        'main',
        '[class*="main-content"]',
        '[class*="chat-panel"]',
        '[class*="conversation-panel"]',
        '[class*="message-list-"]',
        '.container-PvPoAn',
    ];
    for (const sel of selectors) {
        const el = document.querySelector(sel);
        if (el && _visible(el)) {
            const rect = el.getBoundingClientRect();
            if (rect.width > 400 && rect.height > 200) return el;
        }
    }
    return document.body;
}

function _elementDepth(el) {
    let depth = 0;
    while (el && el.parentElement) {
        depth++;
        el = el.parentElement;
    }
    return depth;
}

function _getChatHeaderTitle() {
    const main = _getMainChatRoot();

    const titleSelectors = [
        '[class*="conversation-title"]',
        '[class*="chat-title"]',
        '[class*="thread-title"]',
        '[class*="header-title"]',
        '[class*="session-title"]',
        '[data-testid*="conversation-title"]',
        '[data-testid*="chat-title"]',
    ];
    for (const sel of titleSelectors) {
        for (const el of main.querySelectorAll(sel)) {
            if (!_visible(el)) continue;
            const t = (el.innerText || '').trim().split('\\n')[0].trim();
            if (!_isTitleNoise(t)) return t;
        }
    }

    // 标题通常在「AI 生成可能有误 请谨慎」上方
    for (const el of main.querySelectorAll('div, span, h1, h2, h3, p')) {
        if (!_visible(el)) continue;
        const full = (el.innerText || '').trim();
        if (!/AI 生成可能有误/.test(full)) continue;
        const parent = el.parentElement;
        if (!parent) continue;
        for (const child of parent.children) {
            if (child === el) continue;
            const ct = (child.innerText || '').trim().split('\\n')[0].trim();
            if (!_isTitleNoise(ct)) return ct;
        }
        const lines = full.split('\\n').map(s => s.trim()).filter(Boolean);
        for (const line of lines) {
            if (!_isTitleNoise(line) && !/AI 生成/.test(line)) return line;
        }
    }

    // 主区域顶部居中单行文本（截图红框位置）
    const mainRect = main.getBoundingClientRect();
    const topZone = mainRect.top + 140;
    const candidates = [];
    for (const el of main.querySelectorAll('div, span, h1, h2, h3')) {
        if (!_visible(el)) continue;
        const rect = el.getBoundingClientRect();
        if (rect.top > topZone || rect.height < 12 || rect.height > 72) continue;
        if (rect.width < 30) continue;
        const t = (el.innerText || '').trim().split('\\n')[0].trim();
        if (_isTitleNoise(t)) continue;
        const childCount = el.querySelectorAll('div, span, p').length;
        if (childCount > 6) continue;
        const centerX = rect.left + rect.width / 2;
        const mainCenterX = mainRect.left + mainRect.width / 2;
        if (Math.abs(centerX - mainCenterX) > mainRect.width * 0.38) continue;
        candidates.push({ t, depth: _elementDepth(el), top: rect.top });
    }
    if (candidates.length) {
        candidates.sort((a, b) => a.top - b.top || a.depth - b.depth);
        return candidates[0].t;
    }
    return '';
}

function _getSidebarActiveTitle() {
    const root = _getSidebarRoot();
    if (!root) return '';

    const activeSelectors = [
        '[aria-selected="true"]',
        '[aria-current="page"]',
        '[class*="active"]',
        '[class*="selected"]',
        '[class*="current"]',
    ];
    for (const sel of activeSelectors) {
        for (const el of root.querySelectorAll(sel)) {
            if (!_visible(el)) continue;
            const t = (el.innerText || '').trim().split('\\n')[0].trim();
            if (!_isTitleNoise(t)) return t;
        }
    }

    const items = _getConversationItems(root);
    for (const item of items) {
        const el = item.el;
        const meta = _className(el) + ' ' + (el.getAttribute('aria-selected') || '');
        if (/active|selected|current|highlight/.test(meta.toLowerCase()) || el.getAttribute('aria-selected') === 'true') {
            if (!_isTitleNoise(item.title)) return item.title;
        }
    }
    return '';
}

function _getActiveConversationTitle() {
    const headerTitle = _getChatHeaderTitle();
    if (headerTitle) return headerTitle;
    return _getSidebarActiveTitle();
}

function _clickNewConversation() {
    const root = _getSidebarRoot();
    const scope = root || document.body;
    const btn = _findClickableWithText(scope, '新对话', true);
    if (!btn) return { ok: false, reason: 'button_not_found' };
    btn.click();
    return { ok: true };
}

function _clickConversationByTitle(title) {
    const target = (title || '').trim();
    if (!target) return { ok: false, reason: 'empty_title' };
    const root = _getSidebarRoot();
    const scope = root || document.body;
    const items = _getConversationItems(scope);
    for (const item of items) {
        if (item.title === target) {
            item.el.click();
            return { ok: true, title: item.title };
        }
    }
    const btn = _findClickableWithText(scope, target, true);
    if (btn) {
        btn.click();
        return { ok: true, title: target };
    }
    return { ok: false, reason: 'not_found' };
}
"""


class WebChatClient:
    AUTH_COOKIE_NAMES = frozenset({
        "sessionid", "sessionid_ss", "sid_tt", "sid_guard", "uid_tt", "uid_tt_ss",
    })

    STEALTH_SCRIPT = """
    Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
    window.chrome = window.chrome || { runtime: {} };
    Object.defineProperty(navigator, 'languages', { get: () => ['zh-CN', 'zh', 'en'] });
    Object.defineProperty(navigator, 'plugins', { get: () => [1, 2, 3, 4, 5] });
    """

    def __init__(self, chat_url: str, data_dir: str, home_url: str | None = None) -> None:
        self.chat_url = chat_url.strip()
        parsed = urlparse(self.chat_url)
        self.home_url = home_url or f"{parsed.scheme}://{parsed.netloc}"
        self.playwright: Optional[Playwright] = None
        self.context: Optional[BrowserContext] = None
        self.page: Optional[Page] = None
        self._warmed_up = False
        self.user_data_dir = os.path.join(data_dir, "profile")
        self.storage_file = os.path.join(data_dir, "storage.json")
        self._conv_path = os.path.join(data_dir, "conversations.json")
        self._store = ConversationStore.load(self._conv_path)
        self._active_conv_id = self._store.active_id
        self._session_store = SessionStore(self._conv_path)
        self._session = self._session_store.load()
        self._on_closed_callback: Optional[Callable[[], None]] = None
        self._closing = False

    @classmethod
    def has_saved_auth_cookies(cls, storage_file: str) -> bool:
        """从 storage.json 判断是否有登录 cookie（无需启动浏览器）。"""
        if not os.path.exists(storage_file):
            return False
        try:
            with open(storage_file, "r", encoding="utf-8") as f:
                state = json.load(f)
            cookies = state.get("cookies", [])
            return any(
                c.get("name") in cls.AUTH_COOKIE_NAMES and c.get("value")
                for c in cookies
            )
        except Exception:
            return False

    def launch(self, *, show_window: bool = True) -> bool:
        """启动浏览器。与 doubao_chat 一致始终 headless=False；后台模式仅最小化窗口。"""
        if sync_playwright is None:
            raise RuntimeError("这个安装包没有带网页自动化组件")
        os.makedirs(self.user_data_dir, exist_ok=True)
        os.makedirs(os.path.dirname(self._conv_path) or ".", exist_ok=True)

        launch_args = [
            "--disable-blink-features=AutomationControlled",
            "--no-sandbox",
            "--disable-dev-shm-usage",
        ]
        if not show_window:
            launch_args.extend(
                [
                    "--start-minimized",
                    "--window-position=-32000,-32000",
                ]
            )

        self.playwright = sync_playwright().start()
        self.context = self.playwright.chromium.launch_persistent_context(
            user_data_dir=self.user_data_dir,
            headless=False,
            slow_mo=30,
            viewport={"width": 1400, "height": 900},
            locale="zh-CN",
            timezone_id="Asia/Shanghai",
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
            args=launch_args,
            ignore_default_args=["--enable-automation"],
        )
        self.page = self.context.pages[0] if self.context.pages else self.context.new_page()
        self.page.add_init_script(self.STEALTH_SCRIPT)

        self._import_legacy_storage()
        self._navigate_to_chat()
        self._warm_up_page()

        if self._wait_for_login_ready():
            self._save_state()
            self._sync_session_from_page()
            return True
        return False

    def _import_legacy_storage(self) -> None:
        if not os.path.exists(self.storage_file):
            return
        marker = os.path.join(self.user_data_dir, ".storage_imported")
        if os.path.exists(marker):
            return
        try:
            with open(self.storage_file, "r", encoding="utf-8") as f:
                state = json.load(f)
            cookies = state.get("cookies", [])
            if cookies:
                self.context.add_cookies(cookies)
            with open(marker, "w", encoding="utf-8") as f:
                f.write("ok")
        except Exception:
            pass

    def _is_conversation_url(self, url: str) -> bool:
        return bool(re.search(r"/chat/[^/?#]+", url))

    def _navigate_to_chat(self) -> None:
        saved_url = self._session.conversation_url
        if saved_url and self._is_conversation_url(saved_url):
            self.page.goto(saved_url, wait_until="domcontentloaded", timeout=60000)
        else:
            self.page.goto(self.home_url, wait_until="domcontentloaded", timeout=60000)
            time.sleep(random.uniform(1.0, 2.0))
            self.page.goto(self.chat_url, wait_until="domcontentloaded", timeout=60000)

        try:
            self.page.wait_for_selector(
                "textarea, [contenteditable='true'][role='textbox'], div[contenteditable='true']",
                timeout=30000,
            )
        except Exception:
            pass
        time.sleep(random.uniform(1.5, 2.5))

    def bind_lifecycle_handlers(self, on_closed: Optional[Callable[[], None]] = None) -> None:
        """监听页面/上下文关闭，对齐 doubao_chat 的会话生命周期管理。"""
        self._on_closed_callback = on_closed

        def _notify(*_args: object) -> None:
            if self._closing:
                return
            if self._on_closed_callback:
                self._on_closed_callback()

        if self.page:
            self.page.on("close", _notify)
        if self.context:
            self.context.on("close", _notify)

    def is_page_alive(self) -> bool:
        if not self.page or not self.context:
            return False
        try:
            return not self.page.is_closed()
        except Exception:
            return False

    def _warm_up_page(self) -> None:
        if self._warmed_up:
            return
        try:
            self.page.mouse.wheel(0, random.randint(100, 300))
            time.sleep(random.uniform(0.3, 0.8))
            textarea = self._locate_textarea()
            if textarea.count() > 0:
                box = textarea.first.bounding_box()
                if box:
                    self.page.mouse.move(
                        box["x"] + box["width"] / 2,
                        box["y"] + box["height"] / 2,
                        steps=random.randint(8, 15),
                    )
        except Exception:
            pass
        self._warmed_up = True

    def _locate_textarea(self):
        return self.page.locator(
            "textarea[data-testid='chat_input_input'], "
            "[data-testid='chat_input'] textarea, "
            ".chat-input textarea, .chat-input [contenteditable='true'], "
            "textarea.semi-input-textarea, textarea[placeholder*='发消息'], "
            "textarea[placeholder*='消息'], textarea[placeholder*='输入'], "
            "footer textarea, [contenteditable='true'][role='textbox'], "
            "div[contenteditable='true'], textarea"
        )

    def _has_auth_cookies(self) -> bool:
        try:
            cookies = self.context.cookies()
            return any(
                c.get("name") in self.AUTH_COOKIE_NAMES and c.get("value")
                for c in cookies
            )
        except Exception:
            return False

    def _get_login_ui_state(self) -> dict:
        if not self.page:
            return {"ready": False, "reason": "no_page"}
        try:
            return self.page.evaluate(
                """
                () => {
                    %s
                    return _checkLoginUI();
                }
                """
                % _PAGE_HELPERS
            )
        except Exception as exc:
            return {"ready": False, "reason": f"evaluate_error:{exc}"}

    def is_logged_in(self) -> bool:
        if not self.page:
            return False

        has_cookies = self._has_auth_cookies()
        ui = self._get_login_ui_state()
        ui_ready = bool(ui.get("ready"))
        reason = ui.get("reason", "")

        if ui_ready:
            return True

        # 有登录 cookie 且无登录弹窗 → 视为已登录（避免误判）
        if has_cookies and reason not in ("login_modal", "input_disabled"):
            return True

        # 仅有 cookie，页面可能还在加载输入框
        if has_cookies and reason in ("no_input", "input_hidden", "not_chat_input"):
            return False

        return False

    def _wait_for_login_ready(self, timeout: float = 30.0) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.is_logged_in():
                return True
            time.sleep(1.0)
        return self.is_logged_in()

    def get_login_status(self) -> str:
        has_cookies = self._has_auth_cookies()
        ui = self._get_login_ui_state()
        return (
            f"cookie={'有' if has_cookies else '无'}, "
            f"输入框={'可用' if ui.get('ready') else '不可用'}, "
            f"原因={ui.get('reason', 'unknown')}"
        )

    def wait_for_manual_login(
        self,
        poll_interval: float = 2.0,
        on_poll: Optional[Callable[[str], None]] = None,
    ) -> bool:
        while True:
            if self.is_logged_in():
                self._save_state()
                self._sync_session_from_page()
                return True
            if on_poll:
                on_poll(self.get_login_status())
            time.sleep(poll_interval)

    def _save_state(self) -> None:
        try:
            self.context.storage_state(path=self.storage_file)
        except Exception:
            pass

    def load_history(self) -> list[ChatMessage]:
        turns = self._fetch_turns()
        messages = [
            ChatMessage(role=t["role"], text=t.get("text", ""), html=t.get("html", ""))
            for t in turns
        ]
        self._persist_session(messages)
        return messages

    def _fetch_turns(self) -> list[dict]:
        if not self.page:
            return []
        try:
            return self.page.evaluate(
                """
                () => {
                    %s
                    return _getChatTurns();
                }
                """
                % _PAGE_HELPERS
            )
        except Exception:
            return []

    def _capture_state(self) -> dict:
        return self.page.evaluate(
            """
            (baseline) => {
                %s
                return _getReplyProgress(baseline || { count: 0, text: '' });
            }
            """
            % _PAGE_HELPERS,
            {"count": 0, "text": ""},
        )

    def _start_reply_watcher(self, before: dict) -> None:
        self.page.evaluate(
            """
            (baseline) => {
                %s
                _startReplyWatcher(baseline);
            }
            """
            % _PAGE_HELPERS,
            before,
        )

    def _stop_reply_watcher(self) -> None:
        try:
            self.page.evaluate(
                """
                () => {
                    %s
                    _stopReplyWatcher();
                }
                """
                % _PAGE_HELPERS
            )
        except Exception:
            pass

    def _read_reply_watcher(self) -> dict:
        return self.page.evaluate(
            """
            () => {
                %s
                return _readReplyWatcher();
            }
            """
            % _PAGE_HELPERS
        )

    def set_active_conversation(self, conv_id: str) -> None:
        self._store = ConversationStore.load(self._conv_path)
        if self._store.set_active(conv_id):
            self._active_conv_id = conv_id
            self._session = self._session_store.load()

    def get_active_conversation_title(self) -> str:
        if not self.page:
            return ""
        try:
            return self.page.evaluate(
                """
                () => {
                    %s
                    return _getActiveConversationTitle();
                }
                """
                % _PAGE_HELPERS
            ) or ""
        except Exception:
            return ""

    def wait_for_conversation_title(
        self,
        previous_title: str = "",
        timeout: float = 15.0,
        poll_interval: float = 0.5,
    ) -> str:
        """等待豆包自动设置对话标题（如「问候」）。"""
        deadline = time.time() + timeout
        last = previous_title
        while time.time() < deadline:
            title = self.get_active_conversation_title()
            if title and title != "新对话":
                if not previous_title or title != previous_title:
                    return title
                last = title
            time.sleep(poll_interval)
        return last if last and last != "新对话" else self.get_active_conversation_title()

    def click_new_conversation(self) -> tuple[bool, str]:
        if not self.page:
            return False, "浏览器未启动"
        try:
            result = self.page.evaluate(
                """
                () => {
                    %s
                    return _clickNewConversation();
                }
                """
                % _PAGE_HELPERS
            )
            if result.get("ok"):
                time.sleep(random.uniform(0.8, 1.5))
                try:
                    self.page.wait_for_selector(
                        "textarea, [contenteditable='true'][role='textbox'], div[contenteditable='true']",
                        timeout=15000,
                    )
                except Exception:
                    pass
                return True, ""
            clicked = self._click_new_conversation_playwright()
            if clicked:
                time.sleep(random.uniform(0.8, 1.5))
                return True, ""
            return False, result.get("reason", "未找到「新对话」按钮")
        except Exception as exc:
            fallback = self._click_new_conversation_playwright()
            if fallback:
                return True, ""
            return False, str(exc)

    def _click_new_conversation_playwright(self) -> bool:
        if not self.page:
            return False
        try:
            btn = self.page.get_by_text("新对话", exact=True).first
            if btn.count() > 0 and btn.is_visible():
                btn.click()
                return True
        except Exception:
            pass
        return False

    def open_conversation_by_title(self, title: str) -> tuple[bool, str]:
        if not self.page:
            return False, "浏览器未启动"
        target = (title or "").strip()
        if not target:
            return False, "对话名称为空"
        try:
            result = self.page.evaluate(
                """
                (title) => {
                    %s
                    return _clickConversationByTitle(title);
                }
                """
                % _PAGE_HELPERS,
                target,
            )
            if result.get("ok"):
                time.sleep(random.uniform(0.8, 1.5))
                try:
                    self.page.wait_for_selector(
                        "textarea, [contenteditable='true'][role='textbox'], div[contenteditable='true']",
                        timeout=15000,
                    )
                except Exception:
                    pass
                return True, ""
            opened = self._open_conversation_playwright(target)
            if opened:
                time.sleep(random.uniform(0.8, 1.5))
                return True, ""
            return False, f"未在豆包侧栏找到对话「{target}」"
        except Exception as exc:
            if self._open_conversation_playwright(target):
                return True, ""
            return False, str(exc)

    def _open_conversation_playwright(self, title: str) -> bool:
        if not self.page:
            return False
        try:
            item = self.page.get_by_text(title, exact=True).first
            if item.count() > 0 and item.is_visible():
                item.click()
                return True
        except Exception:
            pass
        return False

    def _sync_session_from_page(self) -> None:
        url = self.page.url if self.page else ""
        messages = self.load_history()
        if not self._is_conversation_url(url):
            return
        self._store = ConversationStore.load(self._conv_path)
        if not self._active_conv_id:
            conv = self._store.create()
            self._active_conv_id = conv.id
        self._store.update_conversation(
            self._active_conv_id,
            conversation_url=url,
            messages=messages,
        )
        title = self.get_active_conversation_title()
        if title:
            self._store.rename_if_changed(self._active_conv_id, title)
        self._session = self._session_store.load()

    def _persist_session(self, messages: list[ChatMessage]) -> None:
        url = self.page.url if self.page else self._session.conversation_url
        if not self._is_conversation_url(url):
            return
        self._store = ConversationStore.load(self._conv_path)
        if not self._active_conv_id:
            conv = self._store.create()
            self._active_conv_id = conv.id
        self._store.update_conversation(
            self._active_conv_id,
            conversation_url=url,
            messages=messages,
        )
        self._session = self._session_store.load()

    def sync_conversation_title(self, previous_title: str = "") -> str:
        """发送消息后同步豆包自动生成的对话标题。"""
        title = self.wait_for_conversation_title(previous_title=previous_title)
        if title and self._active_conv_id:
            self._store = ConversationStore.load(self._conv_path)
            self._store.rename_if_changed(self._active_conv_id, title)
        return title

    def send_message(
        self,
        message: str,
        on_stream: Optional[StreamCallback] = None,
        on_status: Optional[StatusCallback] = None,
    ) -> ReplyResult:
        if not self.page:
            return ReplyResult(error="浏览器未启动")
        if not self.is_page_alive():
            return ReplyResult(error="浏览器已关闭，请重新连接")

        if not self.is_logged_in():
            return ReplyResult(error="未登录，请先在浏览器中完成登录")

        try:
            self._warm_up_page()

            textarea = self._locate_textarea().first
            textarea.scroll_into_view_if_needed()
            time.sleep(random.uniform(0.2, 0.5))

            box = textarea.bounding_box()
            if box:
                self.page.mouse.click(
                    box["x"] + box["width"] / 2,
                    box["y"] + box["height"] / 2,
                    delay=random.randint(50, 120),
                )
            else:
                textarea.click()

            time.sleep(random.uniform(0.15, 0.35))
            textarea.fill("")
            textarea.type(message, delay=random.randint(30, 80))
            time.sleep(random.uniform(0.2, 0.5))
            self.page.keyboard.press("Enter")

            # 发送后再采集 baseline，避免把上一条助手回复误判为本次结果
            before = self._wait_for_sent_baseline(message)
            reply = self._wait_for_reply(before, on_stream=on_stream, on_status=on_status)
            self._save_state()
            self._sync_session_from_page()
            if reply.ok:
                conv = self._store.get_by_id(self._active_conv_id) if self._active_conv_id else None
                prev_title = conv.title if conv else ""
                self.sync_conversation_title(previous_title=prev_title)
            return reply
        except Exception as exc:
            return ReplyResult(error=str(exc))

    def _wait_for_sent_baseline(self, message: str, timeout: float = 5.0) -> dict:
        """等待用户消息出现在页面后，再记录 baseline。"""
        deadline = time.time() + timeout
        snippet = message.strip()[:40]
        while time.time() < deadline:
            baseline = self.page.evaluate(
                """
                () => {
                    %s
                    return _captureReplyBaseline();
                }
                """
                % _PAGE_HELPERS
            )
            turns = self.page.evaluate(
                """
                (snippet) => {
                    %s
                    const turns = _getChatTurns();
                    const lastUser = turns.filter(t => t.role === 'user').at(-1);
                    return {
                        userCount: _getUserTurns().length,
                        lastUserText: lastUser ? lastUser.text : '',
                        lastRole: turns.length ? turns[turns.length - 1].role : '',
                    };
                }
                """
                % _PAGE_HELPERS,
                snippet,
            )
            last_user_text = turns.get("lastUserText", "")
            if turns.get("lastRole") == "user" and (
                not snippet or snippet in last_user_text or last_user_text in message
            ):
                return baseline
            time.sleep(0.15)

        return self.page.evaluate(
            """
            () => {
                %s
                return _captureReplyBaseline();
            }
            """
            % _PAGE_HELPERS
        )

    @staticmethod
    def _is_baseline_reply(text: str, before: dict) -> bool:
        baseline = (before.get("rawSnapshot") or before.get("text") or "").strip()
        body = (text or "").strip()
        if not body or not baseline:
            return False
        if body == baseline:
            return True
        return len(body) <= len(baseline) and baseline.startswith(body)

    @staticmethod
    def _is_search_status_text(text: str) -> bool:
        body = (text or "").strip()
        if not body:
            return False
        if re.match(
            r"^(?:找到|已找到|参考|检索到|搜索到|查阅到)\s*\d+\s*篇(?:资料|内容|结果|来源|网页)?[。．.]?$",
            body,
        ):
            return True
        if re.match(
            r"^(?:正在搜索|搜索中|查阅资料|资料搜索|正在查阅|查找资料|检索中|"
            r"正在思考|思考中|正在分析|整理中|正在生成|生成中)[。．.]?$",
            body,
        ):
            return True
        return False

    @staticmethod
    def _meaningful_reply_text(text: str) -> str:
        body = (text or "").strip()
        if WebChatClient._is_search_status_text(body):
            return ""
        return re.sub(
            r"^(?:找到|已找到|参考|检索到|搜索到|查阅到)\s*\d+\s*篇(?:资料|内容|结果|来源|网页)?[。．.]?\s*",
            "",
            body,
            count=1,
        ).strip()

    def _wait_for_reply(
        self,
        before: dict,
        max_wait: float = 300,
        on_stream: Optional[StreamCallback] = None,
        on_status: Optional[StatusCallback] = None,
    ) -> ReplyResult:
        self._start_reply_watcher(before)
        if on_status:
            on_status("idle", PHASE_LABELS["idle"])

        start = time.time()
        stable_since: Optional[float] = None
        last_text = ""
        seen_activity = False
        last_phase = "idle"

        def _finish() -> ReplyResult:
            result = self._extract_reply()
            meaningful = self._meaningful_reply_text(result.text)
            if result.text and self._is_baseline_reply(result.text, before):
                result = ReplyResult(error="获取到的仍是上一条回复，请重试")
            elif self._is_search_status_text(result.text) or (result.text and not meaningful):
                result = ReplyResult(error="仍在查阅资料，未获取到完整回复")
            elif not result.text and not result.html:
                result = ReplyResult(error="未能从页面提取到回复内容")
            elif on_stream and (result.text or result.html):
                on_stream(meaningful or result.text, result.html)
            if on_status and result.ok:
                on_status("completed", PHASE_LABELS["completed"])
            return result

        try:
            while time.time() - start < max_wait:
                watch = self._read_reply_watcher()
                phase = watch.get("phase", "idle")
                current_text = watch.get("text", "") or watch.get("rawText", "")
                current_html = watch.get("html", "") or watch.get("rawHtml", "")
                status_label = watch.get("statusLabel", "")
                has_new_assistant = watch.get("hasNewAssistant", watch.get("hasNew", False))
                has_stop = watch.get("hasStop", False)
                active = watch.get("active", False)
                awaiting = watch.get("awaiting", False)
                is_baseline = watch.get("isBaseline", False)
                is_search_status_only = watch.get("isSearchStatusOnly", False)
                meaningful_text = self._meaningful_reply_text(current_text)
                content_len = len(meaningful_text) or watch.get("contentLen", 0) or len(current_text)

                if phase != last_phase and on_status:
                    label = status_label or PHASE_LABELS.get(phase, phase)
                    on_status(phase, label)
                    last_phase = phase

                if (
                    meaningful_text
                    and meaningful_text != last_text
                    and on_stream
                    and has_new_assistant
                    and not is_baseline
                ):
                    on_stream(meaningful_text, current_html)

                if (
                    has_stop
                    or has_new_assistant
                    or awaiting
                    or is_search_status_only
                    or phase in ("searching", "generating")
                ):
                    seen_activity = True

                still_active = (
                    active
                    or awaiting
                    or has_stop
                    or is_search_status_only
                    or self._is_search_status_text(current_text)
                ) and not (
                    has_new_assistant and content_len >= 2 and not is_baseline
                )

                can_complete = (
                    has_new_assistant
                    and content_len >= 2
                    and not has_stop
                    and not awaiting
                    and not is_baseline
                    and not still_active
                    and not is_search_status_only
                    and not self._is_search_status_text(current_text)
                )

                if can_complete:
                    if meaningful_text == last_text:
                        if stable_since is None:
                            stable_since = time.time()
                        elif time.time() - stable_since >= 0.6:
                            return _finish()
                    else:
                        stable_since = None
                        last_text = meaningful_text

                time.sleep(0.1)

            # 超时前最后尝试：确认是新回复后再返回
            watch = self._read_reply_watcher()
            if (
                watch.get("hasNewAssistant", watch.get("hasNew", False))
                and not watch.get("awaiting", False)
                and not watch.get("isSearchStatusOnly", False)
            ):
                result = self._extract_reply()
                meaningful = self._meaningful_reply_text(result.text)
                if (
                    (meaningful or result.html)
                    and not self._is_baseline_reply(result.text, before)
                    and not self._is_search_status_text(result.text)
                ):
                    if on_stream:
                        on_stream(result.text, result.html)
                    if on_status:
                        on_status("completed", PHASE_LABELS["completed"])
                    return result

            return ReplyResult(error="等待回复超时")
        finally:
            self._stop_reply_watcher()

    def _extract_reply(self) -> ReplyResult:
        raw = self.page.evaluate(
            """
            () => {
                %s
                return _extractLastReply();
            }
            """
            % _PAGE_HELPERS
        )
        text = raw.get("text", "")
        html = raw.get("html", "")
        images = self._resolve_images(raw.get("images", []))
        html = self._inline_images_in_html(html, images)
        return ReplyResult(text=text, html=html, images=images)

    def _resolve_images(self, urls: list[str]) -> list[str]:
        resolved = []
        for url in urls:
            img = self._download_image(url)
            if img:
                resolved.append(img)
        return resolved

    def _download_image(self, url: str) -> Optional[str]:
        if not url or not self.page:
            return None
        try:
            full_url = urljoin(self.page.url, url)
            data = self.page.evaluate(
                """
                async (imgUrl) => {
                    const resp = await fetch(imgUrl, { credentials: 'include' });
                    if (!resp.ok) return null;
                    const blob = await resp.blob();
                    const buffer = await blob.arrayBuffer();
                    return Array.from(new Uint8Array(buffer));
                }
                """,
                full_url,
            )
            if not data:
                return None
            ext = "png"
            if ".jpg" in url or ".jpeg" in url:
                ext = "jpg"
            elif ".webp" in url:
                ext = "webp"
            elif ".gif" in url:
                ext = "gif"
            return f"data:image/{ext};base64,{base64.b64encode(bytes(data)).decode()}"
        except Exception:
            return None

    @staticmethod
    def _inline_images_in_html(html: str, images: list[str]) -> str:
        if not html or not images:
            return html
        idx = 0

        def replacer(match: re.Match) -> str:
            nonlocal idx
            if idx >= len(images):
                return match.group(0)
            src = images[idx]
            idx += 1
            return f'<img src="{src}" style="max-width:100%;">'

        return re.sub(r"<img[^>]*>", replacer, html, flags=re.IGNORECASE)

    @staticmethod
    def format_html_for_display(html: str, fallback_text: str = "") -> str:
        if not html.strip():
            return f"<pre style='white-space:pre-wrap;'>{escape(fallback_text)}</pre>"
        cleaned = re.sub(r"<script[^>]*>.*?</script>", "", html, flags=re.I | re.S)
        cleaned = re.sub(r"on\w+\s*=\s*['\"][^'\"]*['\"]", "", cleaned, flags=re.I)
        return cleaned

    def close(self, *, intentional: bool = False) -> None:
        self._closing = True
        if intentional:
            self._on_closed_callback = None
        try:
            if self.page and self.is_logged_in():
                self._sync_session_from_page()
        except Exception:
            pass
        try:
            if self.context:
                self._save_state()
                self.context.close()
        except Exception:
            pass
        try:
            if self.playwright:
                self.playwright.stop()
        except Exception:
            pass
        self.page = None
        self.context = None
        self.playwright = None
