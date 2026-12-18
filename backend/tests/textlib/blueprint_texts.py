"""Read the English texts that blueprint v3.1 states for the library ids (11.1 to 11.5, the comparison headlines, the rescue table)."""
import re
from pathlib import Path

BLUEPRINT = Path(__file__).resolve().parents[3] / "docs" / "architecture" / "Band-Kamra-Architecture-Blueprint-v3.1.md"
IDS = r"(?:ACT_[A-Z0-9_]+|TXT_(?:DISCLAIMER|RESCUE)_[A-Z0-9_]+)"


def blueprint_texts() -> dict:
    text = BLUEPRINT.read_text(encoding="utf-8")
    found = {}
    for row in text.splitlines():
        cells = [c.strip() for c in row.strip().strip("|").split("|")]
        ids = [c.strip("`") for c in cells if re.fullmatch(rf"`{IDS}`", c)]
        if len(cells) == 2 and ids:  # action, disclaimer and rescue tables: | `ID` | text |
            found[ids[0]] = cells[1]
        elif len(cells) == 5 and re.fullmatch(r"`TXT_LEVEL_[A-Z_]+`", cells[3]):  # 11.1 coLevel table
            found[cells[3].strip("`")] = cells[1]
        elif len(cells) == 3 and re.fullmatch(r"`TXT_FIRE_[A-Z]+`", cells[2]):  # 11.1 fireLevel table
            found[cells[2].strip("`")] = cells[1]
        elif len(cells) == 3 and re.fullmatch(r"`TXT_CMP_[A-Z_]+`", cells[1]):  # 11.x comparison headline table
            found[cells[1].strip("`")] = cells[2]
    section = text.split("## 11.5 Emergency guidance", 1)[1].split("These texts are also used", 1)[0]
    for number, sentence in re.findall(r"^(\d)\. (.+)$", section, re.MULTILINE):
        found[f"TXT_EMERGENCY_{number}"] = sentence.strip()
    quote = re.search(r"shows `TXT_WATCH_IS_NOT_A_FIX` \(\"([^\"]+)\"\)", text)
    found["TXT_WATCH_IS_NOT_A_FIX"] = quote.group(1)
    return found
