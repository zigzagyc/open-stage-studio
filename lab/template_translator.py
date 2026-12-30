#!/usr/bin/env python3
"""Multi-language Play Template parser & translator for OpenStage Prompter (Lab Prototype).

Supports:
  - Parsing Markdown/plain-text play scripts (`**SPEAKER**: line` or `[SPEAKER] line`)
    into a structured Play Template JSON.
  - Translating a Play Template from a source language into a target language
    (`zh-Hant`, `zh-Hans`, `en`, `es`, `ja`, `ko`).
  - Built-in offline glossary + sample template translations for zero-API-key lab testing,
    with optional LLM backend when GEMINI_API_KEY / OPENAI_API_KEY is configured.
"""

from __future__ import annotations

import copy
import json
import os
import re
from typing import Any

SUPPORTED_LANGUAGES: dict[str, str] = {
    "zh-Hant": "繁體中文",
    "zh-Hans": "简体中文",
    "en": "English",
    "es": "Español",
    "ja": "日本語",
    "ko": "한국어",
}

# Minimal Traditional <-> Simplified mapping for common theatrical/sample script terms
ZH_T2S_MAP = str.maketrans(
    "劇幕場衛絲義樂擔當應給與寫這張沒點嗎們開歡來願喜氣眾鼓掌謝"
    "國語說聽請問對錯讓給誰麼個這那裡邊點燈檯廣體親愛弟姊妹們",
    "剧幕场卫丝义乐担当应给与写这张没点吗们开欢来愿喜气众鼓掌谢"
    "国语说听请问对错让给谁么个这那里边点灯台广体亲爱弟姊妹们",
)

# Built-in multi-language translations for the lab sample play & common stage phrases
PHRASE_BANK: dict[str, dict[str, str]] = {
    "第一幕 · 序曲": {
        "zh-Hant": "第一幕 · 序曲",
        "zh-Hans": "第一幕 · 序曲",
        "en": "Act I · Prologue",
        "es": "Acto I · Prólogo",
        "ja": "第一幕 · プロローグ",
        "ko": "제1막 · 서곡",
    },
    "第四幕 · 法庭交鋒": {
        "zh-Hant": "第四幕 · 法庭交鋒",
        "zh-Hans": "第四幕 · 法庭交锋",
        "en": "Act IV · The Courtroom",
        "es": "Acto IV · El Tribunal",
        "ja": "第四幕 · 法廷の対決",
        "ko": "제4막 · 법정 대결",
    },
    "謝幕": {
        "zh-Hant": "謝幕",
        "zh-Hans": "谢幕",
        "en": "Curtain Call",
        "es": "Saludo Final",
        "ja": "カーテンコール",
        "ko": "커튼콜",
    },
    "旁白": {"zh-Hant": "旁白", "zh-Hans": "旁白", "en": "Narrator", "es": "Narrador", "ja": "ナレーター", "ko": "내레이터"},
    "鮑西亞": {"zh-Hant": "鮑西亞", "zh-Hans": "鲍西亚", "en": "Portia", "es": "Porcia", "ja": "ポーシャ", "ko": "포샤"},
    "夏洛克": {"zh-Hant": "夏洛克", "zh-Hans": "夏洛克", "en": "Shylock", "es": "Shylock", "ja": "シャイロック", "ko": "샤일록"},
    "全體": {"zh-Hant": "全體", "zh-Hans": "全体", "en": "All Cast", "es": "Todos", "ja": "全員", "ko": "전체"},
    "各位弟兄姊妹平安，歡迎來到今晚的舞台劇演出。": {
        "zh-Hant": "各位弟兄姊妹平安，歡迎來到今晚的舞台劇演出。",
        "zh-Hans": "各位弟兄姊妹平安，欢迎来到今晚的舞台剧演出。",
        "en": "Peace be with you, brothers and sisters. Welcome to tonight's stage play.",
        "es": "Paz a todos, hermanos y hermanas. Bienvenidos a la obra de esta noche.",
        "ja": "皆さん、今夜の舞台劇へようこそお越しくださいました。",
        "ko": "형제자매 여러분 평안하세요. 오늘 밤 연극 공연에 오신 것을 환영합니다.",
    },
    "慈悲不是出於勉強，它像甘霖一樣從天降下。": {
        "zh-Hant": "慈悲不是出於勉強，它像甘霖一樣從天降下。",
        "zh-Hans": "慈悲不是出于勉强，它像甘霖一样从天降下。",
        "en": "The quality of mercy is not strained; it droppeth as the gentle rain from heaven.",
        "es": "La clemencia no es forzada; cae como la dulce lluvia del cielo.",
        "ja": "慈悲は強いられるものではなく、天から降り注ぐ優しい雨のようです。",
        "ko": "자비는 강요로 베푸는 것이 아니라 하늘에서 내리는 단비와 같습니다.",
    },
    "我的行為由我承擔！我只要法律，照約執行那一磅肉！": {
        "zh-Hant": "我的行為由我承擔！我只要法律，照約執行那一磅肉！",
        "zh-Hans": "我的行为由我承担！我只要法律，照约执行那一磅肉！",
        "en": "My deeds upon my head! I crave the law, the penalty and forfeit of my bond!",
        "es": "¡Mis actos sobre mi cabeza! ¡Exijo la ley y el cumplimiento de mi pagaré!",
        "ja": "私の行いは私が引き受ける！法律通り、契約の肉一ポンドを求める！",
        "ko": "내 행동은 내가 책임지겠소! 나는 법대로 계약서의 살 한 파운드를 요구하오!",
    },
    "等一等！這張借據上只寫著一磅肉，沒有寫一滴血。": {
        "zh-Hant": "等一等！這張借據上只寫著一磅肉，沒有寫一滴血。",
        "zh-Hans": "等一等！这张借据上只写着一磅肉，没有写一滴血。",
        "en": "Tarry a little! This bond doth give thee here no jot of blood—only a pound of flesh.",
        "es": "¡Espera un momento! Este pagaré no te concede ni una gota de sangre, solo una libra de carne.",
        "ja": "待ってください！この証文には肉一ポンドとしか書かれておらず、血一滴も許されていません。",
        "ko": "잠깐만요! 이 차용증에는 살 한 파운드만 적혀 있을 뿐, 피 한 방울도 적혀 있지 않소.",
    },
    "感謝大家的蒞臨，願平安與喜樂常與你們同在！": {
        "zh-Hant": "感謝大家的蒞臨，願平安與喜樂常與你們同在！",
        "zh-Hans": "感谢大家的莅临，愿平安与喜乐常与你们同在！",
        "en": "Thank you all for coming—may peace and joy always be with you!",
        "es": "¡Gracias a todos por venir! ¡Que la paz y la alegría estén siempre con ustedes!",
        "ja": "ご来場ありがとうございました。平安と喜びがいつも皆様と共にありますように！",
        "ko": "와주셔서 감사합니다. 평안과 기쁨이 늘 여러분과 함께하기를 바랍니다!",
    },
    "（全場鼓掌謝幕）": {
        "zh-Hant": "（全場鼓掌謝幕）",
        "zh-Hans": "（全场鼓掌谢幕）",
        "en": "(Applause & Curtain Call)",
        "es": "(Aplausos y saludo final)",
        "ja": "（拍手とカーテンコール）",
        "ko": "(박수와 커튼콜)",
    },
}


def parse_script_text(script_text: str, title: str = "Custom Play", source_lang: str = "zh-Hant") -> dict[str, Any]:
    """Parse simple Markdown/text play script into a Play Template JSON."""
    cues: list[dict[str, Any]] = []
    current_scene = "Scene 1"
    palette = ["#93C5FD", "#FFD166", "#FCA5A5", "#6EE7B7", "#C4B5FD"]
    speaker_colors: dict[str, str] = {}

    for raw_line in script_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#"):
            current_scene = line.lstrip("# ").strip() or current_scene
            continue

        # Match `**SPEAKER**: text` or `[SPEAKER] text` or `SPEAKER: text`
        m = re.match(r"^(?:\*\*(.+?)\*\*|\[(.+?)\]|([^:：]{1,24}))\s*[:：]\s*(.+)$", line)
        if m:
            speaker = (m.group(1) or m.group(2) or m.group(3)).strip()
            text = m.group(4).strip()
        else:
            speaker = "Narrator"
            text = line

        if speaker not in speaker_colors:
            speaker_colors[speaker] = palette[len(speaker_colors) % len(palette)]

        cues.append(
            {
                "scene": current_scene,
                "speaker": speaker,
                "speaker_color": speaker_colors[speaker],
                "line": text,
            }
        )

    for i, c in enumerate(cues):
        if i + 1 < len(cues):
            c["next_speaker"] = cues[i + 1]["speaker"]
            c["next_line"] = cues[i + 1]["line"]
        else:
            c["next_speaker"] = ""
            c["next_line"] = ""

    return {"title": title, "source_lang": source_lang, "cues": cues}


def _translate_text_offline(text: str, target_lang: str) -> str:
    if not text:
        return ""
    if text in PHRASE_BANK and target_lang in PHRASE_BANK[text]:
        return PHRASE_BANK[text][target_lang]
    # Reverse lookup if source was already translated from a known phrase
    for variants in PHRASE_BANK.values():
        if text in variants.values() and target_lang in variants:
            return variants[target_lang]
    if target_lang == "zh-Hans":
        return text.translate(ZH_T2S_MAP)
    return f"[{target_lang}] {text}"


async def _translate_with_openai_compatible(
    template: dict[str, Any], target_lang: str
) -> dict[str, Any] | None:
    """Optional live LLM translation when OPENAI_API_KEY is set."""
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        return None
    import aiohttp

    lang_name = SUPPORTED_LANGUAGES.get(target_lang, target_lang)
    prompt = (
        f"Translate this stage play template JSON into {lang_name} ({target_lang}). "
        "Preserve JSON keys, speaker_color, and stage directions in parentheses. "
        "Return ONLY valid JSON.\n\n" + json.dumps(template, ensure_ascii=False)
    )
    endpoint = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1") + "/chat/completions"
    model = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")

    async with aiohttp.ClientSession() as session:
        async with session.post(
            endpoint,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.2,
            },
            timeout=aiohttp.ClientTimeout(total=30),
        ) as resp:
            if resp.status != 200:
                return None
            data = await resp.json()
            content = data["choices"][0]["message"]["content"].strip()
            content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content)
            parsed = json.loads(content)
            parsed["source_lang"] = template.get("source_lang", "auto")
            parsed["target_lang"] = target_lang
            return parsed


async def translate_template(
    template: dict[str, Any], target_lang: str, use_llm: bool = True
) -> dict[str, Any]:
    """Translate a Play Template JSON into `target_lang`."""
    if target_lang not in SUPPORTED_LANGUAGES:
        raise ValueError(f"Unsupported target language: {target_lang}")

    if use_llm:
        try:
            llm_result = await _translate_with_openai_compatible(template, target_lang)
            if llm_result is not None:
                return llm_result
        except Exception:
            pass

    out = copy.deepcopy(template)
    out["target_lang"] = target_lang
    cues = out.get("cues", [])

    for cue in cues:
        cue["scene"] = _translate_text_offline(cue.get("scene", ""), target_lang)
        cue["speaker"] = _translate_text_offline(cue.get("speaker", ""), target_lang)
        cue["line"] = _translate_text_offline(cue.get("line", ""), target_lang)
        if cue.get("next_speaker"):
            cue["next_speaker"] = _translate_text_offline(cue["next_speaker"], target_lang)
        if cue.get("next_line"):
            cue["next_line"] = _translate_text_offline(cue["next_line"], target_lang)

    return out
