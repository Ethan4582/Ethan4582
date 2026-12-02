import hashlib
import json
import os
import re
import subprocess
import urllib.request

USER = os.environ["USER_NAME"]
OPENAI_KEY = os.environ.get("OPENAI_API_KEY", "")
MODEL = "gpt-5.6-luna"
README = "README.md"
CACHE_FILE = ".github/contrib-cache.json"
START, END = "<!-- CONTRIB:START -->", "<!-- CONTRIB:END -->"


def search(kind, extra):
    cmd = ["gh", "search", kind, "--author", USER, "--limit", "100",
           "--json", "number,title,url,repository,body"] + extra
    items = json.loads(subprocess.check_output(cmd, text=True))
    results = []
    for i in items:
        # Skip your own repos
        if i["repository"]["nameWithOwner"].split("/")[0] == USER:
            continue
        # PR searches return PRs only. Issue searches should exclude PR URLs.
        if kind == "issues" and "/pull/" in i["url"]:
            continue
        results.append(i)
    return results


def clean_body(body):
    body = re.sub(r"<!--.*?-->", "", body or "", flags=re.S)  # HTML comments
    body = re.sub(r"```.*?```", "", body, flags=re.S)           # code blocks
    body = re.sub(r"[#*_`>\-\[\]()]", " ", body)                 # markdown noise
    body = re.sub(r"\s+", " ", body).strip()
    return body


def fallback_summary(title, body):
    text = clean_body(body)
    if not text:
        return title
    sentence = re.split(r"(?<=[.!?])\s", text)[0]
    return sentence[:160].rstrip() + ("…" if len(sentence) > 160 else "")


def llm_summary(title, body):
    user_content = f"Title: {title}\n\nDetails:\n{clean_body(body)[:2000]}"
    payload = {
        "model": MODEL,
        "reasoning_effort": "none",
        "max_completion_tokens": 100,
        "messages": [
            {
                "role": "system",
                "content": "Summarize the PR contribution in one concise, factual sentence.",
            },
            {"role": "user", "content": user_content},
        ],
    }
    req = urllib.request.Request(
        "https://api.openai.com/v1/chat/completions",
        data=json.dumps(payload).encode(),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {OPENAI_KEY}",
            "User-Agent": "contributions-bot",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)["choices"][0]["message"]["content"].strip()


def load_cache():
    try:
        with open(CACHE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def summarize(item, cache):
    """Reuse cached summary unless the PR body changed. Falls back if the LLM fails."""
    digest = hashlib.md5((item["title"] + (item["body"] or "")).encode()).hexdigest()
    cached = cache.get(item["url"])
    if cached and cached["hash"] == digest:
        return cached["summary"]

    summary = None
    if OPENAI_KEY:
        try:
            summary = llm_summary(item["title"], item["body"])
        except Exception as e:
            print(f"LLM failed for {item['url']}: {e}")
    summary = summary or fallback_summary(item["title"], item["body"])

    cache[item["url"]] = {"hash": digest, "summary": summary}
    return summary


def esc(text):
    return text.replace("|", "\\|").replace("\n", " ")


def render(title, items, is_open, cache):
    rows = "\n".join(
        f"| [#{i['number']}]({i['url']}) | {i['repository']['nameWithOwner']} "
        f"| {esc(summarize(i, cache))} |"
        for i in items
    )
    attr = " open" if is_open else ""
    return (
        f"<details{attr}>\n"
        f"<summary><b>{title} ({len(items)})</b></summary>\n\n"
        f"| # | Repo | Summary |\n| --- | --- | --- |\n{rows}\n\n"
        f"</details>"
    )


cache = load_cache()

# Order: merged first (default open), then open PRs, then issues
sections = [
    ("PR Merged", search("prs", ["--merged"])),
    ("PR Open", search("prs", ["--state", "open"])),
    ("Issues Filed", search("issues", [])),
]
visible = [(title, items) for title, items in sections if items]

if visible:
    body = "\n\n".join(
        render(t, items, idx == 0, cache) for idx, (t, items) in enumerate(visible)
    )
else:
    body = "_No external contributions yet._"

block = f"{START}\n<!-- Auto-generated. Edits here will be overwritten. -->\n{body}\n{END}"

text = open(README, encoding="utf-8").read()
pattern = re.compile(re.escape(START) + r".*?" + re.escape(END), re.S)
open(README, "w", encoding="utf-8").write(pattern.sub(lambda _: block, text))

os.makedirs(os.path.dirname(CACHE_FILE), exist_ok=True)
with open(CACHE_FILE, "w", encoding="utf-8") as f:
    json.dump(cache, f, indent=2)
