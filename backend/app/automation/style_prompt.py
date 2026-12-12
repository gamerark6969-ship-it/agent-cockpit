"""Select creative direction for context-limited generation from a full stored guide."""
import re

# Byte bounds also constrain guides written primarily in non-Latin scripts.
GUIDE_BYTES = 6000
TOPICS = (
    r"character|subject|art direction|illustrat|visual identity|design|silhouette",
    r"camera|fram(e|ing)|lens|composition|blocking",
    r"light|palette|colou?r|contrast|texture",
    r"timing|pacing|rhythm|duration|beat",
    r"caption|typography|subtitle|lettering",
    r"narrat|voice|dialogue|sound|audio|music",
    r"cut|edit|transition|montage",
)
BOILERPLATE = re.compile(r"\b(install(?:ation)?|dependencies|agent instructions|developer instructions|api keys?|tool calls?|build commands?|deployment|implementation details)\b", re.I)


def shorten(text, budget):
    raw = text.encode("utf-8")
    if len(raw) <= budget:
        return text
    # Preserve both ends when a section consists of a single long paragraph.
    split = (budget - 7) * 2 // 3
    return raw[:split].decode("utf-8", "ignore").rstrip() + " [...] " + raw[-(budget-7-split):].decode("utf-8", "ignore").lstrip()


def guide_excerpt(markdown):
    if len(markdown.encode("utf-8")) <= GUIDE_BYTES:
        return markdown
    sections = []
    heading, lines, ignore_level, fence = "", [], 0, ""
    for line in markdown.splitlines():
        stripped = line.strip()
        marker = re.match(r"^(\x60{3,}|~{3,})", stripped)
        if marker:
            token = marker[1]
            if not fence:
                fence = token
            elif token.startswith(fence):
                fence = ""
            continue
        if fence:
            continue
        header = re.match(r"^(#{1,6})\s+(.+)", stripped)
        if header:
            if lines:
                sections.append((heading, "\n".join(lines)))
                lines = []
            level, heading = len(header[1]), header[2]
            if ignore_level and level <= ignore_level:
                ignore_level = 0
            if not ignore_level and BOILERPLATE.search(heading):
                ignore_level = level
        elif stripped and not ignore_level and not BOILERPLATE.search(stripped):
            lines.append(stripped)
    if lines:
        sections.append((heading, "\n".join(lines)))
    if not sections:
        return ""
    choices = {0, len(sections)-1}
    for topic in TOPICS:
        scores = []
        for index,(title, body) in enumerate(sections):
            score = 5 * bool(re.search(topic,title,re.I)) + bool(re.search(topic,body[:800],re.I))
            scores.append((score, index not in choices, -index))
        score, _, index = max(scores)
        if score:
            choices.add(-index)
    budget = (GUIDE_BYTES - 2 * (len(choices)-1)) // len(choices)
    return "\n\n".join(shorten((title+"\n"+body).strip(), budget) for i,(title,body) in enumerate(sections) if i in choices)
