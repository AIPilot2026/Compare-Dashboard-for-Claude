"""Gibt fehlgeschlagene Tests als GitHub-Anmerkungen aus (::error::), je Test die letzten Zeilen."""
import re
import sys


def escape(text: str) -> str:
    return text.replace("%", "%25").replace("\r", "").replace("\n", "%0A")


def escape_property(text: str) -> str:
    return escape(text).replace(":", "%3A").replace(",", "%2C")


def main(path: str) -> None:
    text = open(path, encoding="utf-8", errors="replace").read()
    blocks = re.split(r"^={50,}\n", text, flags=re.M)
    shown = 0
    for block in blocks:
        first = block.split("\n", 1)[0]
        if not first.startswith(("FAIL:", "ERROR:")) or shown >= 20:
            continue
        body = block.split("-" * 70, 1)[-1].strip().splitlines()
        tail = "\n".join(body[-12:])
        print(f"::error title={escape_property(first)[:200]}::{escape(tail)}")
        shown += 1
    if not shown:
        print("::error title=Tests fehlgeschlagen::" + escape("\n".join(text.strip().splitlines()[-15:])))


if __name__ == "__main__":
    main(sys.argv[1])
