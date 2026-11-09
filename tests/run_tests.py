#!/usr/bin/env python3
"""Tests for Mozhi.   python3 tests/run_tests.py"""
import os, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
MOZHI = os.path.join(ROOT, "mozhi.py")
EX = os.path.join(ROOT, "examples")
PY = sys.executable

FIZZ = ("1\n2\nFizz\n4\nBuzz\nFizz\n7\n8\nFizz\nBuzz\n"
        "11\nFizz\n13\n14\nFizzBuzz\n")

RUNS = [
    ("namaskaram.mozhi", "namaskaram, lokam\n"),
    ("pattika.mozhi", FIZZ),
    ("odikk.mozhi", "5\n5\n4\n3\n2\n1\n\n"),
    ("koottal.mozhi", "354\nmadhyam: 88.5\n"),
    ("valiya.mozhi", "92\n"),
    ("pradhaana.mozhi", "2\n3\n5\n7\n11\n13\n17\n19\n"),
    ("kramam.mozhi",
     "factorial\n1! = 1\n2! = 2\n3! = 6\n4! = 24\n5! = 120\n6! = 720\n"
     "7! = 5040\n8! = 40320\n9! = 362880\n10! = 3628800\n"
     "fibonacci\n0\n1\n1\n2\n3\n5\n8\n13\n21\n34\n55\n"),
    ("gunanam.mozhi",
     "1 x 1 = 1\n1 x 2 = 2\n1 x 3 = 3\n1 x 4 = 4\n1 x 5 = 5\n"
     "2 x 1 = 2\n2 x 2 = 4\n2 x 3 = 6\n2 x 4 = 8\n2 x 5 = 10\n"
     "3 x 1 = 3\n3 x 2 = 6\n3 x 3 = 9\n3 x 4 = 12\n3 x 5 = 15\n"
     "4 x 1 = 4\n4 x 2 = 8\n4 x 3 = 12\n4 x 4 = 16\n4 x 5 = 20\n"
     "5 x 1 = 5\n5 x 2 = 10\n5 x 3 = 15\n5 x 4 = 20\n5 x 5 = 25\n"),
    ("ezhuthu.mozhi", "mozhi ezhuthi\n\n"),
    ("soochi.mozhi", "1 muthal 100 vare koottiyal: 5050\n"),
]

REFUSALS = [
    # (program, phrase the error must contain)
    ('program t\nfunction main():\n    "x" kaanikk\n    y kaanikk\ntheeru\n',
     "no such name"),
    ('program t\nfunction main():\n    1 + 2 * 3 kaanikk\ntheeru\n',
     "mixed with"),
    ('program t\nfunction main():\n    1 engil:\n        "x" kaanikk\n    theeru\ntheeru\n',
     "wants sheri or thett"),
    ('program t\nfunction main():\n    ["sort"] odikk\ntheeru\n',
     "full path"),
    ('program t\nfunction main():\n    x maatt 1\ntheeru\n',
     "no such name"),
]

def run_args(args, stdin=""):
    return subprocess.run([PY, MOZHI] + args, input=stdin, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, universal_newlines=True)

passed = failed = 0

for name, expected in RUNS:
    r = run_args(["run", os.path.join(EX, name)])
    if r.returncode != 0 or r.stdout != expected:
        failed += 1
        print("FAIL %s\n  expected %r\n  got      %r\n%s" % (name, expected, r.stdout, r.stderr))
    else:
        passed += 1
        print("ok   %s" % name)

for program, phrase in REFUSALS:
    with tempfile.NamedTemporaryFile("w", suffix=".mozhi", delete=False) as fh:
        fh.write(program)
        path = fh.name
    try:
        r = run_args(["run", path])
        if r.returncode != 1 or phrase not in r.stderr:
            failed += 1
            print("FAIL refusal: wanted %r, got exit %d\n%s" % (phrase, r.returncode, r.stderr))
        else:
            passed += 1
            print("ok   refuses: %s" % phrase)
    finally:
        os.unlink(path)

r = run_args(["check", os.path.join(EX, "pattika.mozhi")])
if r.returncode == 0:
    passed += 1
    print("ok   check reads it without running")
else:
    failed += 1
    print("FAIL check\n%s" % r.stderr)

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
