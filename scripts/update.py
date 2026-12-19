"""저널별 최신 논문을 OpenAlex(+Crossref 보충)에서 가져와 data/papers.json 에 누적 저장하고,
새 논문의 제목·초록을 무료 번역(Google, deep-translator)으로 한국어로 번역해 둡니다."""
import datetime as dt
import html
import json
import os
import re
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
CFG = json.loads((ROOT / "journals.json").read_text(encoding="utf-8"))
OUT = ROOT / "data" / "papers.json"
MAILTO = os.environ.get("CONTACT_EMAIL", "")
OA_KEY = os.environ.get("OPENALEX_API_KEY", "")
HEADERS = {"User-Agent": f"journal-feed (mailto:{MAILTO})" if MAILTO else "journal-feed"}
TAG = re.compile(r"<[^>]+>")


def clean(text):
    if not text:
        return ""
    text = html.unescape(TAG.sub("", text))
    return re.sub(r"\s+", " ", text).strip()


def rebuild_abstract(inv):
    """OpenAlex abstract_inverted_index -> 평문 초록"""
    if not inv:
        return ""
    pos = {}
    for word, idxs in inv.items():
        for i in idxs:
            pos[i] = word
    return " ".join(pos[i] for i in sorted(pos))


def clean_abstract(text):
    text = clean(text)
    return re.sub(r"^(abstract|summary)[:.\s]+", "", text, flags=re.I)


def fetch_openalex(issns, since):
    params = {
        "filter": f"primary_location.source.issn:{'|'.join(issns)},from_publication_date:{since},type:article",
        "sort": "publication_date:desc",
        "per_page": 100,
        "select": "id,doi,title,publication_date,authorships,abstract_inverted_index",
    }
    if MAILTO:
        params["mailto"] = MAILTO
    if OA_KEY:
        params["api_key"] = OA_KEY
    r = requests.get("https://api.openalex.org/works", params=params, headers=HEADERS, timeout=60)
    r.raise_for_status()
    return r.json().get("results", [])


def crossref_abstract(doi):
    try:
        r = requests.get(f"https://api.crossref.org/works/{doi}", headers=HEADERS, timeout=30)
        if r.ok:
            return clean_abstract(r.json()["message"].get("abstract", ""))
    except Exception as e:  # noqa: BLE001
        print("  crossref fallback failed:", doi, e)
    return ""


def to_paper(w, jkey):
    doi = (w.get("doi") or "").replace("https://doi.org/", "")
    authors = [a["author"]["display_name"] for a in w.get("authorships", []) if a.get("author", {}).get("display_name")]
    return {
        "id": doi or w["id"],
        "journal": jkey,
        "title": clean(w.get("title")),
        "authors": authors,
        "date": w.get("publication_date"),
        "doi": doi,
        "url": f"https://doi.org/{doi}" if doi else w["id"],
        "abstract": clean_abstract(rebuild_abstract(w.get("abstract_inverted_index"))),
    }


def chunks(text, limit=4000):
    parts, cur = [], ""
    for sent in re.split(r"(?<=[.!?])\s+", text):
        if len(cur) + len(sent) + 1 > limit and cur:
            parts.append(cur)
            cur = ""
        cur = f"{cur} {sent}".strip()
    if cur:
        parts.append(cur)
    return parts


class Translator:
    def __init__(self, budget):
        self.budget, self.fails = budget, 0
        try:
            from deep_translator import GoogleTranslator
            self.t = GoogleTranslator(source="en", target="ko")
        except Exception as e:  # noqa: BLE001
            print("translator unavailable:", e)
            self.t = None

    def ok(self):
        return self.t is not None and self.budget > 0 and self.fails < 5

    def tr(self, text):
        if not text or not self.ok():
            return None
        try:
            out = " ".join(self.t.translate(c) for c in chunks(text))
            self.fails = 0
            time.sleep(0.4)
            return out
        except Exception as e:  # noqa: BLE001
            self.fails += 1
            print("  translate failed:", e)
            return None


def merge(old_list, new_list):
    old = {p["id"]: p for p in old_list}
    today = dt.date.today().isoformat()
    for p in new_list:
        o = old.get(p["id"])
        if o:
            if p["abstract"] and p["abstract"] != o.get("abstract"):
                o["abstract"], o["ko_abstract"] = p["abstract"], None
            if p["title"] and p["title"] != o.get("title"):
                o["title"], o["ko_title"] = p["title"], None
            o["authors"] = p["authors"] or o.get("authors", [])
            o["date"] = p["date"] or o.get("date")
        else:
            p.update(ko_title=None, ko_abstract=None, first_seen=today)
            old[p["id"]] = p
    return list(old.values())


def main():
    existing = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {"papers": []}
    papers = existing.get("papers", [])
    initial = dt.date.today() - dt.timedelta(days=CFG["initial_days"])
    errors = 0
    crossref_budget = 60
    for j in CFG["journals"]:
        have = [p for p in papers if p["journal"] == j["key"]]
        since = initial
        if have:  # 이미 있으면 최근 30일만 다시 확인 (초록 보충·수정 반영)
            latest = max(p["date"] for p in have if p.get("date"))
            since = min(dt.date.fromisoformat(latest) - dt.timedelta(days=30), dt.date.today())
        print(f"[{j['short']}] since {since}")
        try:
            works = fetch_openalex(j["issn"], since.isoformat())
        except Exception as e:  # noqa: BLE001
            print("  fetch failed:", e)
            errors += 1
            continue
        new = [to_paper(w, j["key"]) for w in works]
        for p in new:
            if not p["abstract"] and p["doi"] and crossref_budget > 0:
                crossref_budget -= 1
                p["abstract"] = crossref_abstract(p["doi"])
        print(f"  {len(new)} works fetched")
        papers = [p for p in papers if p["journal"] != j["key"]] + merge(have, new)

    tr = Translator(CFG["max_new_translations_per_run"])
    for p in sorted(papers, key=lambda x: x.get("date") or "", reverse=True):
        if not tr.ok():
            break
        if p.get("title") and not p.get("ko_title"):
            p["ko_title"] = tr.tr(p["title"])
        if p.get("abstract") and not p.get("ko_abstract"):
            p["ko_abstract"] = tr.tr(p["abstract"])
            tr.budget -= 1

    final = []
    for j in CFG["journals"]:
        mine = sorted((p for p in papers if p["journal"] == j["key"]), key=lambda x: x.get("date") or "", reverse=True)
        final += mine[: CFG["keep_per_journal"]]
    out = {
        "updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "journals": [{k: j[k] for k in ("key", "short", "name")} for j in CFG["journals"]],
        "papers": final,
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"saved {len(final)} papers")
    if errors == len(CFG["journals"]):
        sys.exit(1)


if __name__ == "__main__":
    main()
