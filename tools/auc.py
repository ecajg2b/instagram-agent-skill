#!/usr/bin/env python3
"""
auc.py - check that hookscore.py still separates real hooks from bad ones in a
given language. This is the same test upstream ran in English (AUC 0.83).

Input: a tab-separated file with a header row and two columns.
  label   hook
  1       Nadie te dice que tu Wi-Fi se cae por el router del proveedor
  0       Hola a todos, hoy les traigo un video sobre domótica

label 1 = a real hook taken from a reel, 0 = a hook written to be bad.
For "hits vs misses" use 1 = top performer, 0 = bottom performer instead.

Usage
  python3 tools/auc.py corpus_es.tsv --lang es
  python3 tools/auc.py corpus_es.tsv --lang es --wps 2.4

Read it like this: 0.50 is a coin flip, 0.80+ means the script is doing its
job as a filter. Under 0.70, tune the word lists or the length window in
hookscore.py and run it again.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "ig-reel"))
import hookscore  # noqa: E402


def auc(pos, neg):
    """Probability that a random positive outscores a random negative."""
    if not pos or not neg:
        return None
    wins = sum(1.0 if p > n else 0.5 if p == n else 0.0 for p in pos for n in neg)
    return wins / (len(pos) * len(neg))


def main():
    ap = argparse.ArgumentParser(description="AUC of hookscore.py on a labelled corpus.")
    ap.add_argument("input", help="TSV with columns: label, hook")
    ap.add_argument("--lang", choices=["en", "es"], default="en")
    ap.add_argument("--wps", type=float)
    args = ap.parse_args()
    hookscore.set_lang(args.lang, args.wps)

    pos, neg, rows = [], [], []
    with open(args.input, encoding="utf-8") as fh:
        lines = [l.rstrip("\n") for l in fh if l.strip()]
    for line in lines[1:]:
        label, _, hook = line.partition("\t")
        if label.strip() not in ("0", "1") or not hook.strip():
            continue
        _, score, _, _ = hookscore.run(hook.strip())
        (pos if label.strip() == "1" else neg).append(score)
        rows.append((score, label.strip(), hook.strip()))

    value = auc(pos, neg)
    if value is None:
        print("need at least one row of each label", file=sys.stderr)
        sys.exit(2)
    print(f"{len(pos)} positive, {len(neg)} negative, lang={args.lang}")
    print(f"AUC {value:.2f}")
    print("\nWorst misses (bad hooks scoring above the median real hook):")
    real_median = sorted(pos)[len(pos) // 2]
    for score, label, hook in sorted(rows, reverse=True):
        if label == "0" and score >= real_median:
            print(f"  {score:5.1f}  {hook}")


if __name__ == "__main__":
    main()
