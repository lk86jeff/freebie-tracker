#!/usr/bin/env python3
"""Small AI pre-filter for freebie-tracker diffs (public data only).

Reads one diff JSON (new/changed entries), asks a model to keep or drop each
entry for the owner's interests, and writes the result next to the raw data.
The raw diff is never modified. Standard library only.

AI_FILTER_PROVIDER picks the model side: "openrouter" (default, free models,
output in /var/lib/freebie-tracker/ai) or "1min" (1min.AI, output in
/var/lib/freebie-tracker/ai-1min). Both use the same SYSTEM prompt so the two
result sets can be compared.

On the openrouter side, a batch that every free model failed on is handed to
1min.AI (FALLBACK_MODEL) when ONEMINAI_API_KEY is set, instead of being left
unjudged.
"""
import json, os, sys, time, urllib.request, urllib.error, datetime, re

PROVIDER = os.environ.get("AI_FILTER_PROVIDER", "openrouter")
ONEMIN_API = "https://api.1min.ai/openai/v1/chat/completions"
FALLBACK_MODEL = os.environ.get("AI_FILTER_FALLBACK_MODEL", "gpt-6-luna")
if PROVIDER == "1min":
    API = ONEMIN_API
    KEY_VAR = "ONEMINAI_API_KEY"
    MODELS = [m for m in os.environ.get("AI_FILTER_1MIN_MODELS", "").split(",") if m] or ["gpt-6-luna"]
    OUT_DIR = os.environ.get("AI_FILTER_OUT", "/var/lib/freebie-tracker/ai-1min")
else:
    API = "https://openrouter.ai/api/v1/chat/completions"
    KEY_VAR = "OPENROUTER_API_KEY"
    MODELS = [m for m in os.environ.get("AI_FILTER_MODELS", "").split(",") if m] or [
        "baidu/ernie-5.5-flash-preview:free",
        "nvidia/nemotron-3.5-super-vl:free",
        "openrouter/free",
    ]
    OUT_DIR = os.environ.get("AI_FILTER_OUT", "/var/lib/freebie-tracker/ai")
BATCH = 40
USAGE = {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "seconds": 0.0}

SYSTEM = """你是優惠資訊的初步篩選員。使用者住在台灣，會自己架 VPS，關心的是：
- 免費或極便宜的 VPS、雲主機、網域、儲存空間
- 免費 AI 額度、API key、模型試用、AI 訂閱優惠、Coding Plan
- 自架服務、開發者工具的免費方案、學生方案、新創補助
- PT 站開放註冊或邀請
不關心：一般消費品折扣（家電、食物、服飾）、純閒聊、求助提問、與優惠無關的新聞、只有特定國家居民能領的實體商品。
使用者不敢用別人分享的東西：網友分享或外流的免費 API key、key 合集、共享帳號、拼車合租，一律 keep=false。
個人發的二手轉讓帖（出、收、預出、慢出、轉讓、求購某台 VPS 或帳號）一律 keep=false；商家或官方自己發的促銷、黑五活動照常保留。
官方直接提供的免費額度、試用、學生方案照常保留。第三方中轉站（非官方 API 轉售）的註冊送額度可以保留，但 score 不超過 3。
對每一筆輸入判斷 keep（true/false），給 0 到 10 的 score（越值得立刻去看越高），cat 從 vps、ai、domain、storage、devtool、pt、other 選一個，note 用繁體中文寫一句不超過 30 字的重點。
只輸出 JSON 陣列，每筆格式 {"i": 編號, "keep": true, "score": 7, "cat": "ai", "note": "..."}，不要輸出其他文字。"""


def call(model, items, key, api=None):
    api = api or API
    lines = [f'{i}. [{it.get("source")}] {it.get("title","")[:160]} {("｜" + it["extra"][:120]) if it.get("extra") else ""}' for i, it in items]
    payload = {
        "model": model,
        "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": "\n".join(lines)}],
    }
    if api != ONEMIN_API:
        payload["temperature"] = 0
    # 1min.AI rejects requests without a browser User-Agent.
    req = urllib.request.Request(api, data=json.dumps(payload).encode(), headers={
        "Authorization": "Bearer " + key, "Content-Type": "application/json",
        "User-Agent": "Mozilla/5.0", "X-Title": "freebie-tracker-ai-filter"})
    started = time.monotonic()
    with urllib.request.urlopen(req, timeout=130) as r:
        d = json.load(r)
    if api == ONEMIN_API:
        usage = d.get("usage") or {}
        USAGE["calls"] += 1
        USAGE["seconds"] = round(USAGE["seconds"] + time.monotonic() - started, 1)
        for k in ("prompt_tokens", "completion_tokens"):
            USAGE[k] += usage.get(k) or 0
    text = d["choices"][0]["message"]["content"] or ""
    m = re.search(r"\[.*\]", text, re.S)
    if not m:
        raise ValueError("no JSON array in reply")
    arr = json.loads(m.group(0))
    return {int(x["i"]): x for x in arr if isinstance(x, dict) and "i" in x}


def main():
    src = sys.argv[1] if len(sys.argv) > 1 else "/var/lib/freebie-tracker/state/last-diff.json"
    key = os.environ.get(KEY_VAR, "").strip()
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    diff = json.load(open(src))
    entries = [dict(e, kind="new") for e in diff.get("new", [])] + [dict(e, kind="changed") for e in diff.get("changed", [])]
    out = {"run": stamp, "raw_file": src, "input_count": len(entries), "models_used": [], "kept": [], "dropped": [], "unjudged": [], "errors": []}
    fallback_key = os.environ.get("ONEMINAI_API_KEY", "").strip() if PROVIDER != "1min" else ""
    fallback_batches = 0
    entries_left = list(enumerate(entries))
    if not key:
        out["errors"].append(KEY_VAR + " missing")
        if not fallback_key:
            entries_left = []
    for start in range(0, len(entries_left), BATCH):
        batch = entries_left[start:start + BATCH]
        res = None
        for model in (MODELS if key else []):
            try:
                res = call(model, batch, key)
                if model not in out["models_used"]:
                    out["models_used"].append(model)
                break
            except urllib.error.HTTPError as e:
                out["errors"].append(f"{model}: HTTP {e.code}")
            except Exception as e:  # noqa
                out["errors"].append(f"{model}: {type(e).__name__}: {str(e)[:120]}")
            time.sleep(3)
        if res is None and fallback_key:
            name = "1min:" + FALLBACK_MODEL
            try:
                res = call(FALLBACK_MODEL, batch, fallback_key, ONEMIN_API)
                fallback_batches += 1
                if name not in out["models_used"]:
                    out["models_used"].append(name)
            except urllib.error.HTTPError as e:
                out["errors"].append(f"{name}: HTTP {e.code}")
            except Exception as e:  # noqa
                out["errors"].append(f"{name}: {type(e).__name__}: {str(e)[:120]}")
        for i, it in batch:
            base = {k: it.get(k) for k in ("source", "title", "link", "category", "kind")}
            j = (res or {}).get(i)
            if j is None:
                out["unjudged"].append(base)
            elif j.get("keep"):
                out["kept"].append(dict(base, score=j.get("score"), cat=j.get("cat"), note=j.get("note")))
            else:
                out["dropped"].append(dict(base, score=j.get("score"), note=j.get("note")))
        time.sleep(4)
    out["kept"].sort(key=lambda x: -(x.get("score") or 0))
    out["kept_count"], out["dropped_count"], out["unjudged_count"] = len(out["kept"]), len(out["dropped"]), len(out["unjudged"])
    if PROVIDER == "1min":
        out["provider"], out["usage"] = PROVIDER, USAGE
    elif fallback_batches:
        out["fallback_batches"], out["fallback_usage"] = fallback_batches, USAGE
    os.makedirs(OUT_DIR, exist_ok=True)
    for name in (stamp + ".json", "latest.json"):
        with open(os.path.join(OUT_DIR, name), "w") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
    cutoff = time.time() - 30 * 86400
    for fn in os.listdir(OUT_DIR):
        p = os.path.join(OUT_DIR, fn)
        if fn != "latest.json" and os.path.getmtime(p) < cutoff:
            os.remove(p)
    print(json.dumps({k: out[k] for k in ("run", "input_count", "kept_count", "dropped_count", "unjudged_count", "models_used", "errors")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
