import email
import html
import json
import re
import sys
from collections import Counter
from email import policy
from pathlib import Path

LISTING_URL = "https://bulletin.sfsu.edu/programs/"
DEPARTMENT = re.compile(r"(https://bulletin\.sfsu\.edu/colleges/[^/#]+/[^/#]+)(?:[/#]|$)")
AWARD = re.compile(
    r"(Minor|Bachelor's (?:Concentration|Degree)|Master's (?:Degree|Concentration)|"
    r"(?:Graduate |Undergraduate )?Certificate|Bachelor of (?:Arts|Science)|Credential|"
    r"Doctoral (?:Degree|Concentration)|Master of (?:Fine Arts|Arts|Music)|"
    r"CPaGE Bachelor's Degree Completion|ADN-BSN|School Nurse Credential)$"
)
COLLEGE = re.compile(r"https://bulletin\.sfsu\.edu/colleges/([^/#]+)")
LINK = re.compile(r'<a\s+href="([^"]+)"[^>]*>(.*?)</a>', re.S)


def text(fragment):
    plain = html.unescape(re.sub(r"<[^>]+>", "", fragment)).replace("\xa0", " ")
    return re.sub(r"\s+", " ", plain).strip()


def listing_html(path):
    message = email.message_from_bytes(path.read_bytes(), policy=policy.default)
    for part in message.walk():
        if part.get_content_type() == "text/html":
            return part.get_content()
    raise SystemExit(f"no HTML part in {path}")


def department_url(url):
    match = DEPARTMENT.match(url)
    return match.group(1) + "/" if match else None


def split_note(tail):
    tail = tail.strip(" ,-–]").strip()
    if tail.lower() in ("", "and", "or", "i"):
        return None, None
    if "suspended" in tail.lower():
        return tail, None
    return None, tail.strip("()")


def parse(page):
    start = page.index('<h3><a name="A"></a>A</h3>')
    end = page.index("</div>", page.index('<h3><a name="W"></a>W</h3>'))
    entries = []
    for paragraph in re.findall(r"<p>(.*?)</p>", page[start:end], re.S):
        plain = text(paragraph)
        if not plain:
            continue
        links = [m for m in LINK.finditer(paragraph) if text(m.group(2)).strip(" ,:-")]
        if not links:
            match = AWARD.search(plain)
            name = plain[: match.start()].strip(" ,-") if match else plain
            entries.append({"name": name, "award": match.group(1) if match else None})
            continue
        name = text(paragraph[: links[0].start()]).strip(" :[,")
        see = re.search(r"\s*\[?see$", name)
        if see:
            name = name[: see.start()].strip(" :,")
        for i, link in enumerate(links):
            tail_end = links[i + 1].start() if i + 1 < len(links) else len(paragraph)
            status, note = split_note(text(paragraph[link.end():tail_end]))
            label = text(link.group(2)).strip(" ,:-")
            if label == "ndustrial Design":
                label = "Industrial Design"
            entries.append({
                "name": name,
                "award": None if see else label,
                "see": label if see else None,
                "url": link.group(1),
                "status": status,
                "note": note,
            })
    return entries


def main():
    if len(sys.argv) != 3:
        raise SystemExit("usage: merge_programs.py <programs.mhtml> <collected.json>")
    listing_path, collected_path = Path(sys.argv[1]), Path(sys.argv[2])
    collected = json.loads(collected_path.read_text(encoding="utf-8"))
    programs = collected.get("programs") or []

    entries = parse(listing_html(listing_path))
    urls = [row.get("source_url") or "" for row in programs]
    urls += [entry["url"] for entry in entries if entry.get("url")]
    parents = set()
    for url in urls:
        dept = department_url(url)
        if dept and url.split("#")[0].rstrip("/") + "/" != dept:
            parents.add(dept)

    departments = {}
    colleges = {}
    titles = {}
    for row in programs:
        url = row.get("source_url") or ""
        titles.setdefault(url.split("#")[0].rstrip("/"), row.get("source_title"))
        college = COLLEGE.match(url)
        if college and row.get("college"):
            colleges.setdefault(college.group(1), Counter())[row["college"]] += 1
        dept = department_url(url)
        if dept in parents and row.get("department_or_school"):
            key = (row["department_or_school"], row.get("college"))
            departments.setdefault(dept, Counter())[key] += 1
    years = Counter(r["bulletin_year"] for r in programs if r.get("bulletin_year"))
    bulletin_year = years.most_common(1)[0][0] if years else None

    rows = []
    for entry in entries:
        url = entry.get("url")
        on_listing = not url or url.startswith(LISTING_URL)
        dept = None if on_listing else department_url(url)
        if dept not in parents:
            dept = None
        names = departments.get(dept)
        department, college = names.most_common(1)[0][0] if names else (None, None)
        slug = COLLEGE.match(url or "")
        if college is None and slug and slug.group(1) in colleges:
            college = colleges[slug.group(1)].most_common(1)[0][0]
        label = entry["award"] or (f"see {entry['see']}" if entry.get("see") else None)
        default_title = f"{entry['name']}: {label}" if label else entry["name"]
        rows.append({
            "program_name": entry["name"],
            "award_type": entry["award"],
            "see_program": entry.get("see"),
            "status": entry.get("status"),
            "note": entry.get("note"),
            "department_or_school": department,
            "college": college,
            "department_url": dept,
            "bulletin_year": bulletin_year,
            "listed_on": LISTING_URL,
            "source_url": LISTING_URL if on_listing else url,
            "source_title": (
                "Academic Programs" if on_listing
                else titles.get(url.split("#")[0].rstrip("/")) or default_title
            ),
            "observed_on": collected.get("collected_on"),
        })

    not_found = collected.pop("not_found", None)
    collected["program_index"] = rows
    if not_found is not None:
        collected["not_found"] = not_found
    collected_path.write_text(
        json.dumps(collected, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"wrote {len(rows)} program_index rows into {collected_path}")


if __name__ == "__main__":
    main()
