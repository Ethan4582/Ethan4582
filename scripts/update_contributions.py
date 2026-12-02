import json
import os
import re
import subprocess

USER = os.environ["USER_NAME"]
README = "README.md"
START, END = "<!-- CONTRIB:START -->", "<!-- CONTRIB:END -->"


def search(kind, extra):
    cmd = ["gh", "search", kind, "--author", USER, "--limit", "100",
           "--json", "number,title,url,repository"] + extra
    items = json.loads(subprocess.check_output(cmd))
    # Keep only contributions to other people's repos
    return [i for i in items if i["repository"]["nameWithOwner"].split("/")[0] != USER]


def esc(text):
    return text.replace("|", "\\|")


def render(title, items, is_open):
    rows = "\n".join(
        f"| [#{i['number']}]({i['url']}) | {i['repository']['nameWithOwner']} | {esc(i['title'])} |"
        for i in items
    )
    attr = " open" if is_open else ""
    return (
        f"<details{attr}>\n"
        f"<summary><b>{title} ({len(items)})</b></summary>\n\n"
        f"| # | Repo | Title |\n| --- | --- | --- |\n{rows}\n\n"
        f"</details>"
    )


# Order matters: the first visible section opens by default (PR Open first)
sections = [
    ("PR Open", search("prs", ["--state", "open"])),
    ("PR Merged", search("prs", ["--merged"])),
    ("Issues Filed", search("issues", [])),
]

visible = [(title, items) for title, items in sections if items]

if visible:
    parts = [render(t, items, idx == 0) for idx, (t, items) in enumerate(visible)]
    body = "\n\n".join(parts)
else:
    body = "_No external contributions yet._"

block = f"{START}\n<!-- Auto-generated. Edits here will be overwritten. -->\n{body}\n{END}"

text = open(README, encoding="utf-8").read()
pattern = re.compile(re.escape(START) + r".*?" + re.escape(END), re.S)
open(README, "w", encoding="utf-8").write(pattern.sub(lambda _: block, text))
