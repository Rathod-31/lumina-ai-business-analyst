"""Bound the supported sales vocabulary where a dropped qualifier changes totals."""
import calendar
import re

REGIONS = ("North", "South", "East", "West", "Central")
REGION = r"(?:north|south|east|west|central)"
EXCLUSION = re.compile(r"\b(?:without|exclude|excluding|except|other than|not|minus|bina|"
                       r"leav(?:e|ing) out|left out|but|omit(?:ted|ting)?|remov(?:e|ing|ed)|skip(?:ping)?|"
                       r"hata\w*|chh?od\w*|alawa|alava|nahi|apart from)\b")
SEPARATE = re.compile(r"\b(?:separately|individually|side by side|alag[ -]alag)\b")
KNOWN = set("""
north west east south central northern western eastern southern region regions
month months mahine mahino mahinon year quarter day week category categories
product products customer customers segment segments revenue sales quantity
units orders total hardware software services electronics enterprise smb mid-market
""".split()) | {m.lower() for m in (*calendar.month_name, *calendar.month_abbr)}


def unresolved_location(text):
    # Avoid reading English "show me" as a place followed by Hindi "me".
    text = re.sub(r"\b(show|give|tell|get) me\b", r"\1", text)
    # Hindi postpositions follow their object. Don't silently discard that object.
    for word in re.findall(r"\b([\w-]+) (?:ka|ke|ki|mein|me)\b", text):
        if word not in KNOWN and not word.isdigit():
            return True
    for word in re.findall(r"\b(?:sirf|only in|only for) ([\w-]+)", text):
        if word not in KNOWN:
            return True
    # A list with one unknown member must not collapse to its known subset.
    for left, right in re.findall(r"(?=\b([\w-]+)(?:, *| (?:and|or|aur|&) )([\w-]+))", text):
        if (re.fullmatch(REGION, left) and right not in KNOWN
                or re.fullmatch(REGION, right) and left not in KNOWN):
            return True
    return False
