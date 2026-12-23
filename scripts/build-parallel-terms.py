"""Build a local glossary from matching English and Japanese RBE HTML trees."""

import argparse
import json
from pathlib import Path

from katala_web_research.parallel_terms import align, lexicon


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("english", "japanese", "archive"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    pairs = []
    for ja in sorted(args.japanese.rglob("*.html")):
        en = args.english / ja.relative_to(args.japanese)
        if en.is_file() and not en.is_symlink() and not ja.is_symlink():
            pairs.extend(align(en.read_text(encoding="utf8"), ja.read_text(encoding="utf8")))
    terms = lexicon(pairs)
    if not terms:
        parser.error("No matching documentation")
    dest = args.archive.with_name(args.archive.name + ".parallel.json")
    with dest.open("x", encoding="utf8") as out:
        json.dump(terms, out, ensure_ascii=False, sort_keys=True)
    print(len(pairs), sum(tag == "p" for tag, _, _ in pairs), len(terms))


if __name__ == "__main__":
    main()
