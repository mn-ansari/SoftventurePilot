"""Optional local suggestions. No credentials, media, remote account IDs or tools."""

import json
import os
import re
import sqlite3

import httpx


def units(text: str, platform: str) -> int:
    return len(text.encode("utf-16-le")) // 2 + (text.count("\n") if platform == "Instagram" else 0)


def generate(brief: str, language: str, link: str, accounts: list[sqlite3.Row]) -> dict[str, str]:
    model = os.getenv("OLLAMA_MODEL", "").strip()
    if (
        not brief.strip()
        or os.getenv("CAPTION_PROVIDER") != "ollama"
        or not model
        or "cloud" in model.lower()
    ):
        return {}
    limits = {
        a["id"]: {
            "platform": a["platform"],
            "limit": json.loads(a["capabilities_json"])["caption_limit"],
        }
        for a in accounts
    }
    prompt = {
        "language": "Roman Urdu" if language == "ur-Latn" else "English",
        "brief": brief,
        "contact": link,
        "destinations": limits,
    }
    try:
        with httpx.Client(timeout=30, trust_env=False, follow_redirects=False) as client:
            response = client.post(
                "http://127.0.0.1:11434/api/generate",
                json={
                    "model": model,
                    "format": "json",
                    "stream": False,
                    "options": {"num_predict": 1400},
                    "system": "Write one short caption per destination in the requested language. Use only the brief. Never claim you saw media or invent prices, promises or facts. Keep names and URLs exact. Use at most one call to action. Return a JSON object keyed by destination ID, with caption and hashtags (array of #tags) fields. Return {} when facts are insufficient.",
                    "prompt": json.dumps(prompt, ensure_ascii=False),
                },
            )
            response.raise_for_status()
            data = json.loads(response.json()["response"])
        if not isinstance(data, dict) or data.keys() != limits.keys():
            return {}
        result = {}
        for aid, entry in data.items():
            caption, tags = entry["caption"], entry["hashtags"]
            if (
                not isinstance(caption, str)
                or not caption.strip()
                or not isinstance(tags, list)
                or not all(isinstance(t, str) and re.fullmatch(r"#\w+", t) for t in tags)
            ):
                return {}
            text = " ".join([caption.strip(), *tags])
            if units(text, limits[aid]["platform"]) > limits[aid]["limit"] or (
                link and link not in text
            ):
                return {}
            if any(
                url not in (brief + " " + link).split() for url in re.findall(r"https?://\S+", text)
            ):
                return {}
            result[aid] = text
        return result
    except (httpx.HTTPError, TypeError, ValueError, KeyError, AttributeError):
        return {}
