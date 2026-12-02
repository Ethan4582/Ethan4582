import hashlib
import json
import os
import re
import subprocess
import urllib.request

# ============================================================
# ADD OR REMOVE REPOS HERE (format: "owner/repo", one per line)
# ============================================================
TRACKED_REPOS = [
    "sugarlabs/musicblocks",
    "Ethan4582/gnuradio",
    "Ethan4582/mem0",
    "sugarlabs/musicblocks",
     "gnuradio/gnuradio",
     "mem0ai/mem0",
]
import hashlib
import json
import os
import re
import subprocess
import urllib.request

# ============================================================
# ADD OR REMOVE REPOS HERE (format: "owner/repo", one per line)
# Don't forget the comma at the end of every line.
# ============================================================
TRACKED_REPOS = [
    "sugarlabs/musicblocks",
    "Ethan4582/gnuradio",
    "Ethan4582/mem0",
    "gnuradio/gnuradio",
    "mem0ai/mem0",
]
# ============================================================

USER = os.environ["USER_NAME"]
OPENAI_KEY = os.environ.get("OPENAI_API_KEY", "")
MODEL = "gpt-5.6-luna"
README = "README.md"
CACHE_FILE = ".github/contrib-cache.json"
START, END = "<!-- CONTRIB:START -->", "<!-- CONTRIB:END -->"

CACHE_VERSION = "v3"  # bump this to regenerate all summaries
MAX_WORDS = 12

REPO_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


def validated_repos():
    """Drop duplicates and stop with a clear message on malformed entries."""
    seen, repos = set(), []
    for repo in TRACKED_REPOS:
        if not REPO_PATTERN.match(repo):
            raise SystemExit(f"Invalid repo in TRACKED_REPOS: {repo!r} (expected owner/repo)")
        if repo not in seen:
            seen.add(repo)
            repos.append(repo)
    return repos


def search(kind, extra):
    repos = validated_repos()
    if not repos:
        return []
    repo_flags = []
    for repo in repos:
        repo_flags += ["--repo", repo]
    cmd = ["gh", "search", kind, "--author", USER, "--limit", "100",
           "--json", "number,title,url,repository,body"] + repo_flags + extra
    try:
        items = json.loads(subprocess.check_output(cmd, text=True))
    except subprocess.CalledProcessError as e:
        raise SystemExit(f"gh search {kind} failed. Check TRACKED_REPOS for typos. ({e})")
    # Issue searches should exclude PR URLs
    if kind == "issues":
        items = [i for i in items if "/pull/" not in i["url"]]
    return items


def clean_body(body):
    body = re.sub(r"<!--.*?-->", "", body or "", flags=re.S)
    body = re.sub(r"```.*?```", "", body, flags=re.S)
    body = re.sub(r"[#*_`>\-\[\]()]", " ", body)
    return re.sub(r"\s+", " ", body).strip()


def shorten(text, n=MAX_WORDS):
    words = text.split()
    return " ".join(words[:n]) + ("…" if len(words) > n else "")


def fallback_summary(title, body):
    text = clean_body(body)
    if not text:
        return shorten(title)
    sentence = re.split(r"(?<=[.!?])\s", text)[0]
    return shorten(sentence)


def llm_summary(title, body):
    user_content = f"Title: {title}\n\nDetails:\n{clean_body(body)[:2000]}"
    payload = {
        "model": MODEL,
        "reasoning_effort": "none",
        "max_completion_tokens": 60,
        "messages": [
            {
                "role": "system",
                "content": f"Summarize the PR contribution in one concise, factual sentence of at most {MAX_WORDS} words.",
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
    return shorten(text.strip().strip('"'))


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


def render(anchor, title, items, is_open, cache):
    rows = "\n".join(
        f"| [#{i['number']}]({i['url']}) | {i['repository']['nameWithOwner']} "
        f"| {esc(summarize(i, cache))} |"
        for i in items
    )
    attr = " open" if is_open else ""
    return (
        f'<a id="{anchor}"></a>\n'
        f"<details{attr}>\n"
        f"<summary><b>{title} ({len(items)})</b></summary>\n\n"
        f"| # | Repo | Description |\n| --- | --- | --- |\n{rows}\n\n"
        f"</details>"
    )


def badge(anchor, label, count, color):
    label_enc = label.replace(" ", "%20")
    return (
        f'<a href="#{anchor}"><img src="https://img.shields.io/badge/'
        f'{label_enc}-{count}-{color}?style=for-the-badge&logo=github" /></a>'
    )


cache = load_cache()

# Order: merged first (opens by default), then open PRs, then issues
sections = [
    ("pr-merged", "PRs Merged", "PR Merged", search("prs", ["--merged"]), "8957e5"),
    ("pr-open", "PRs Open", "PR Open", search("prs", ["--state", "open"]), "1f6feb"),
    ("issues-filed", "Issues Filed", "Issues Filed", search("issues", []), "238636"),
]
visible = [s for s in sections if s[3]]

if visible:
    badges = "\n&nbsp;\n".join(
        badge(anchor, label, len(items), color)
        for anchor, label, _, items, color in visible
    )
    panels = "\n\n".join(
        render(anchor, title, items, idx == 0, cache)
        for idx, (anchor, _, title, items, _) in enumerate(visible)
    )
    body = f'<div align="center">\n\n{badges}\n\n</div>\n\n{panels}'
else:
    body = "_No external contributions yet._"

block = f"{START}\n<!-- Auto-generated. Edits here will be overwritten. -->\n{body}\n{END}"

text = open(README, encoding="utf-8").read()
pattern = re.compile(re.escape(START) + r".*?" + re.escape(END), re.S)
open(README, "w", encoding="utf-8").write(pattern.sub(lambda _: block, text))

os.makedirs(os.path.dirname(CACHE_FILE), exist_ok=True)
with open(CACHE_FILE, "w", encoding="utf-8") as f:
    json.dump(cache, f, indent=2)
