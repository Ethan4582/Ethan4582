import hashlib
import json
import os
import re
import subprocess
import urllib.request

# ============================================================
# REPOS TO EXCLUDE (format: "owner/repo")
# Own repos (owner == USER_NAME) are excluded automatically.
# ============================================================
EXCLUDED_REPOS = {
    "WArrIOR25i/Esports-registeration",
    "zzzzshawn/matrix",
}
# ============================================================

USER = os.environ["USER_NAME"]
OPENAI_KEY = os.environ.get("OPENAI_API_KEY", "")
MODEL = "gpt-4o-mini"
README = "README.md"
PR_OPEN_DOC = "PR_OPEN.md"
CACHE_FILE = ".github/contrib-cache.json"
START, END = "<!-- CONTRIB:START -->", "<!-- CONTRIB:END -->"

CACHE_VERSION = "v8"  # bump this to regenerate all summaries
MAX_ITEMS = 10
MAX_CHARS = 110

CONVENTIONAL_PREFIX = re.compile(
    r"^(?:feat|fix|chore|docs|style|refactor|perf|test|build|ci)(?:\([^)]*\))?:\s*",
    re.I,
)
SCOPE_PREFIX = re.compile(r"^[a-z0-9_.-]+:\s*", re.I)


def search_prs(extra):
    cmd = [
        "gh", "search", "prs",
        "--author", USER,
        "--limit", "100",
        "--json", "number,title,url,repository,body",
        *extra,
        "--", f"-user:{USER}",
    ]
    try:
        items = json.loads(subprocess.check_output(cmd, text=True))
    except subprocess.CalledProcessError as e:
        raise SystemExit(f"gh search prs failed: {e}")
    return [
        i for i in items
        if i["repository"]["nameWithOwner"] not in EXCLUDED_REPOS
        and not i["repository"]["nameWithOwner"].lower().startswith(f"{USER.lower()}/")
    ]


def clean_text(text):
    text = re.sub(r"<!--.*?-->", "", text or "", flags=re.S)
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    text = re.sub(r"[#*_`>\[\]()]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def fit_one_line(text, max_chars=MAX_CHARS):
    """Fit a complete summary onto a single GitHub table line without trailing ellipsis."""
    text = clean_text(text).rstrip(". ")
    if len(text) <= max_chars:
        return text
    # Try cutting cleanly at a clause separator before max_chars
    head = text[:max_chars]
    for sep in (", ", "; ", " — ", " - "):
        idx = head.rfind(sep)
        if idx >= 24:
            return head[:idx].strip()
    # Otherwise trim to whole words within max_chars
    idx = head.rfind(" ")
    if idx >= 20:
        return head[:idx].rstrip(",;:- ")
    return head.rstrip()


def fallback_summary(title, _body):
    stripped = CONVENTIONAL_PREFIX.sub("", (title or "").strip())
    stripped = SCOPE_PREFIX.sub("", stripped)
    cleaned = clean_text(stripped)
    if cleaned:
        cleaned = cleaned[0].upper() + cleaned[1:]
    return fit_one_line(cleaned)


def llm_summary(title, body):
    user_content = f"Title: {title}\n\nDetails:\n{clean_text(body)[:1500]}"
    payload = {
        "model": MODEL,
        "max_tokens": 75,
        "messages": [
            {
                "role": "system",
                "content": (
                    f"Summarize the PR in one complete, factual phrase of 12 to 15 words "
                    f"(at most {MAX_CHARS - 3} characters). Never end with ellipsis, "
                    "never wrap in quotes, and omit trailing periods."
                ),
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
        text = json.load(r)["choices"][0]["message"]["content"]
    return fit_one_line(text.strip().strip('"\''))


def load_cache():
    try:
        with open(CACHE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def summarize(item, cache):
    digest = hashlib.md5(
        (CACHE_VERSION + item["title"] + (item["body"] or "")).encode()
    ).hexdigest()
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


def badge(href, label, count, color):
    label_enc = label.replace(" ", "%20")
    return (
        f'<a href="{href}"><img src="https://img.shields.io/badge/'
        f'{label_enc}-{count}-{color}?style=for-the-badge&logo=github" /></a>'
    )


def search_url(filter_expr):
    return (
        f"https://github.com/search?q=author%3A{USER}+type%3Apr+"
        f"{filter_expr}+-user%3A{USER}&type=pullrequests"
    )


def render_table(items, filter_expr, cache):
    shown = items[:MAX_ITEMS]
    rows = "\n".join(
        f"| [#{i['number']}]({i['url']}) | {i['repository'].get('name') or i['repository']['nameWithOwner'].split('/')[-1]} "
        f"| {esc(summarize(i, cache))} |"
        for i in shown
    )
    more = search_url(filter_expr)
    return (
        f"| # | Repo | Description |\n"
        f"| --- | --- | --- |\n"
        f"{rows}\n\n"
        f'<p align="right"><sub>Showing {len(shown)} of {len(items)} · '
        f'<a href="{more}">More →</a></sub></p>'
    )


def build_readme_block(merged, opened, cache):
    open_doc_url = f"https://github.com/{USER}/{USER}/blob/main/{PR_OPEN_DOC}"

    if merged and opened:
        tabs = "\n&nbsp;\n".join([
            badge("#pr-contrib", "PRs Merged", len(merged), "8957e5"),
            badge(open_doc_url, "PRs Open", len(opened), "30363d"),
        ])
        body = (
            f'<a id="pr-contrib"></a>\n'
            f'<div align="center">\n\n{tabs}\n\n</div>\n\n'
            f'{render_table(merged, "is%3Amerged", cache)}'
        )
    elif merged:
        tabs = badge("#pr-contrib", "PRs Merged", len(merged), "8957e5")
        body = (
            f'<a id="pr-contrib"></a>\n'
            f'<div align="center">\n\n{tabs}\n\n</div>\n\n'
            f'{render_table(merged, "is%3Amerged", cache)}'
        )
    elif opened:
        tabs = badge("#pr-contrib", "PRs Open", len(opened), "1f6feb")
        body = (
            f'<a id="pr-contrib"></a>\n'
            f'<div align="center">\n\n{tabs}\n\n</div>\n\n'
            f'{render_table(opened, "is%3Aopen", cache)}'
        )
    else:
        body = "_No external contributions yet._"

    return f"{START}\n<!-- Auto-generated. Edits here will be overwritten. -->\n{body}\n{END}"


def sync_open_doc(merged, opened, cache):
    if merged and opened:
        profile_url = f"https://github.com/{USER}#pr-contrib"
        tabs = "\n&nbsp;\n".join([
            badge(profile_url, "PRs Merged", len(merged), "30363d"),
            badge("#pr-open", "PRs Open", len(opened), "1f6feb"),
        ])
        content = (
            f"#### 🔷 open source contributions\n\n"
            f"<!-- Auto-generated. Edits here will be overwritten. -->\n"
            f'<a id="pr-open"></a>\n'
            f'<div align="center">\n\n{tabs}\n\n</div>\n\n'
            f'{render_table(opened, "is%3Aopen", cache)}\n'
        )
        with open(PR_OPEN_DOC, "w", encoding="utf-8") as f:
            f.write(content)
    elif os.path.exists(PR_OPEN_DOC):
        os.remove(PR_OPEN_DOC)


cache = load_cache()
merged_prs = search_prs(["--merged"])
open_prs = search_prs(["--state", "open"])

block = build_readme_block(merged_prs, open_prs, cache)
with open(README, encoding="utf-8") as f:
    text = f.read()
pattern = re.compile(re.escape(START) + r".*?" + re.escape(END), re.S)
with open(README, "w", encoding="utf-8") as f:
    f.write(pattern.sub(lambda _: block, text))

sync_open_doc(merged_prs, open_prs, cache)

os.makedirs(os.path.dirname(CACHE_FILE), exist_ok=True)
with open(CACHE_FILE, "w", encoding="utf-8") as f:
    json.dump(cache, f, indent=2)
