#!/usr/bin/env python3
"""
Mozhi
=====
A programming language that reads as Malabari -- Kozhikode Malayalam.

The register is the whole point, so it is worth being blunt.  This is not
achadi Malayalam, the formal Sanskritised register of textbooks and
newsreaders; nobody speaks like that.  It is not even plain urban Malayalam.
It is how people talk in and around Kozhikode, where sentences run short,
verb endings drop, `aanu` collapses to `aa`, and `illa` becomes `ilya`.

    aayi        became              maatt       change it
    aa          is                  alya        is not
    kooduthal   more than           kurav       less than
    sheri       right               thett       wrong
    engil       if                  ilyengil    otherwise
    theeru      finish (end)        oro ... in  each ... in

    vaayikk     read it             ezhuth      write it
    odikk       run it              kaanikk     show it
    tharu       give it back        enn         count
    cherkk      join                baaki       what is left
    lines       into lines          first       the first one

English keeps the nouns it already owns -- program, function, and, or, not --
because Malayali tech speech is code-switched, not translated.

The shape comes from the grammar, not from English:

  * The verb comes LAST.
        path vaayikk        read the path
        lines               into lines
        enn                 count
        kaanikk             show
    Four sentences.  There is no pipe operator: each line's result flows on
    as `athu` (it), and a line that starts with a bare verb acts on it.

  * Verb-final even for comparisons, because the Malabari copula `aa` closes
    the sentence:
        n 0 aa              n is 0
        n 5 kooduthal       n is more than 5
    Two operands side by side can only be a comparison, so one operand of
    lookahead parses it -- no backtracking needed.

  * No type annotations.  They are bureaucracy, and bureaucracy fights
    poetry.

Run:
    python3 mozhi.py run   path/to/program.mozhi
    python3 mozhi.py check path/to/program.mozhi
"""

import subprocess
import sys


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------

class MozhiError(Exception):
    def __init__(self, message, line=None, col=None, hint=None):
        super().__init__(message)
        self.message = message
        self.line = line
        self.col = col
        self.hint = hint


def show_error(err, source, filename):
    lines = source.split("\n")
    out = ["%s: %s" % (filename, err.message)]
    if err.line is not None:
        out.append("")
        out.append("  line %d" % err.line)
        if 1 <= err.line <= len(lines):
            text = lines[err.line - 1]
            out.append("      " + text)
            if err.col:
                out.append("      " + " " * (err.col - 1) + "^")
    if err.hint:
        out.append("")
        out.append("  " + err.hint)
    return "\n".join(out)


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------

KEYWORDS = {
    "program", "function", "aayi", "maatt", "kaanikk", "tharu",
    "engil", "ilyengil", "theeru", "oro", "in",
    "sheri", "thett", "aa", "alya", "kooduthal", "kurav",
    "and", "or", "not",
}

# Verbs that come after their object and produce a value.
POSTFIX = {"enn", "vaayikk", "odikk", "first", "baaki", "lines", "cherkk",
           "akkam"}

SYMBOLS = set("()[],:+-*/")

import re
_NUMBER = re.compile(r"\A(?:[0-9]+|[0-9]*\.[0-9]+)\Z")


class Token:
    __slots__ = ("kind", "text", "line", "col", "value")

    def __init__(self, kind, text, line, col, value=None):
        self.kind = kind
        self.text = text
        self.line = line
        self.col = col
        self.value = value


def tokenize(source):
    tokens = []
    i, line, col = 0, 1, 1
    n = len(source)

    def add(kind, text, ln, cl, value=None):
        tokens.append(Token(kind, text, ln, cl, value))

    while i < n:
        c = source[i]

        if c == "\n":
            add("NEWLINE", "\n", line, col)
            i += 1
            line += 1
            col = 1
            continue

        if c in " \t\r":
            i += 1
            col += 1
            continue

        if c == "#":
            while i < n and source[i] != "\n":
                i += 1
            continue

        if c == '"':
            sl, sc = line, col
            i += 1
            col += 1
            buf = []
            while True:
                if i >= n or source[i] == "\n":
                    raise MozhiError("ee ezhuthu adachittilla "
                                     "(this text is never closed)", sl, sc,
                                     hint='add a closing "')
                ch = source[i]
                if ch == '"':
                    i += 1
                    col += 1
                    break
                if ch == "\\" and i + 1 < n:
                    nxt = source[i + 1]
                    mapping = {"n": "\n", "t": "\t", '"': '"', "\\": "\\"}
                    if nxt not in mapping:
                        raise MozhiError("unknown escape \\%s" % nxt, line, col)
                    buf.append(mapping[nxt])
                    i += 2
                    col += 2
                    continue
                buf.append(ch)
                i += 1
                col += 1
            add("TEXT", "".join(buf), sl, sc, "".join(buf))
            continue

        if c.isdigit():
            sl, sc = line, col
            start = i
            while i < n and source[i].isdigit():
                i += 1
                col += 1
            if i < n and source[i] == "." and i + 1 < n and source[i + 1].isdigit():
                i += 1
                col += 1
                while i < n and source[i].isdigit():
                    i += 1
                    col += 1
            raw = source[start:i]
            value = float(raw) if "." in raw else int(raw)
            add("NUMBER", raw, sl, sc, value)
            continue

        if c.isalpha() or c == "_":
            sl, sc = line, col
            start = i
            while i < n and (source[i].isalnum() or source[i] == "_"):
                i += 1
                col += 1
            text = source[start:i]
            if text in KEYWORDS:
                add(text, text, sl, sc)
            else:
                add("NAME", text, sl, sc)
            continue

        if c in SYMBOLS:
            add(c, c, line, col)
            i += 1
            col += 1
            continue

        raise MozhiError("ee aksharam ariyilla (unknown character '%s')" % c,
                         line, col,
                         hint="Mozhi's punctuation is only ( ) [ ] , : + - * /")

    add("EOF", "", line, col)
    return tokens


# ---------------------------------------------------------------------------
# Syntax tree
# ---------------------------------------------------------------------------

class Node:
    def __init__(self, line=0, col=0):
        self.line = line
        self.col = col


class Program(Node):
    def __init__(self, name, functions, line=0, col=0):
        Node.__init__(self, line, col)
        self.name = name
        self.functions = functions


class Kriya(Node):
    def __init__(self, name, params, body, line=0, col=0):
        Node.__init__(self, line, col)
        self.name = name
        self.params = params
        self.body = body


class Bind(Node):
    def __init__(self, name, expr, line=0, col=0):
        Node.__init__(self, line, col)
        self.name = name
        self.expr = expr


class Change(Node):
    def __init__(self, name, expr, line=0, col=0):
        Node.__init__(self, line, col)
        self.name = name
        self.expr = expr


class Show(Node):
    def __init__(self, expr, line=0, col=0):
        Node.__init__(self, line, col)
        self.expr = expr


class Give(Node):
    def __init__(self, expr, line=0, col=0):
        Node.__init__(self, line, col)
        self.expr = expr


class If(Node):
    def __init__(self, cond, then_block, else_block, line=0, col=0):
        Node.__init__(self, line, col)
        self.cond = cond
        self.then_block = then_block
        self.else_block = else_block


class Each(Node):
    def __init__(self, name, items, body, line=0, col=0):
        Node.__init__(self, line, col)
        self.name = name
        self.items = items
        self.body = body


class Bare(Node):
    def __init__(self, expr, line=0, col=0):
        Node.__init__(self, line, col)
        self.expr = expr


class Num(Node):
    def __init__(self, value, line=0, col=0):
        Node.__init__(self, line, col)
        self.value = value


class Text(Node):
    def __init__(self, value, line=0, col=0):
        Node.__init__(self, line, col)
        self.value = value


class Truth(Node):
    def __init__(self, value, line=0, col=0):
        Node.__init__(self, line, col)
        self.value = value


class Name(Node):
    def __init__(self, name, line=0, col=0):
        Node.__init__(self, line, col)
        self.name = name


class Lst(Node):
    def __init__(self, items, line=0, col=0):
        Node.__init__(self, line, col)
        self.items = items


class Call(Node):
    def __init__(self, name, args, line=0, col=0):
        Node.__init__(self, line, col)
        self.name = name
        self.args = args


class Op(Node):
    def __init__(self, op, left, right, line=0, col=0):
        Node.__init__(self, line, col)
        self.op = op
        self.left = left
        self.right = right


class Neg(Node):
    def __init__(self, expr, line=0, col=0):
        Node.__init__(self, line, col)
        self.expr = expr


class Not(Node):
    def __init__(self, expr, line=0, col=0):
        Node.__init__(self, line, col)
        self.expr = expr


class Athu(Node):
    """`athu` -- it.  Whatever the previous line produced."""
    pass


def children(node):
    for value in vars(node).values():
        if isinstance(value, Node):
            yield value
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, Node):
                    yield item


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------

class Parser:
    def __init__(self, tokens, source):
        self.toks = tokens
        self.pos = 0
        self.source = source

    def peek(self, ahead=0):
        return self.toks[min(self.pos + ahead, len(self.toks) - 1)]

    def at(self, kind):
        return self.peek().kind == kind

    def take(self):
        tok = self.toks[self.pos]
        if self.pos < len(self.toks) - 1:
            self.pos += 1
        return tok

    def accept(self, kind):
        if self.at(kind):
            return self.take()
        return None

    def expect(self, kind, what=""):
        if self.at(kind):
            return self.take()
        tok = self.peek()
        found = "the end of the line" if tok.kind == "NEWLINE" else (
            "the end of the file" if tok.kind == "EOF" else "'%s'" % tok.kind)
        raise MozhiError("'%s' vendi nokki, kittiyathu %s" % (kind, found),
                         tok.line, tok.col, hint=what)

    def skip_lines(self):
        while self.at("NEWLINE"):
            self.take()

    def parse_program(self):
        start = self.expect("program", "a program starts with: program <name>")
        name = self.expect("NAME", "give the program a name")
        self.expect("NEWLINE", "then a new line")
        functions = []
        self.skip_lines()
        while not self.at("EOF"):
            functions.append(self.parse_kriya())
            self.skip_lines()
        return Program(name.text, functions, start.line, start.col)

    def parse_kriya(self):
        start = self.expect("function", "a function starts with: function <name>(...)")
        name = self.expect("NAME", "give the function a name")
        self.expect("(", "after the function name")
        params = []
        if not self.at(")"):
            while True:
                p = self.expect("NAME", "parameter names")
                params.append(p.text)
                if self.accept(","):
                    continue
                break
        self.expect(")", "to close the parameters")
        self.expect(":", "after the parameters")
        body = self.parse_block({"theeru"})
        self.expect("theeru", "to close the function '%s'" % name.text)
        return Kriya(name.text, params, body, start.line, start.col)

    def parse_block(self, stops):
        self.skip_lines()
        stmts = []
        while True:
            self.skip_lines()
            if self.peek().kind in stops or self.at("EOF"):
                break
            stmts.append(self.parse_statement())
            if self.at("NEWLINE"):
                self.skip_lines()
            elif self.peek().kind in stops or self.at("EOF"):
                pass
            else:
                tok = self.peek()
                raise MozhiError("oru line-il oru kaaryam mattram "
                                 "(one thing per line)", tok.line, tok.col)
        return stmts

    def parse_statement(self):
        tok = self.peek()

        # A line may be just the verb: `kaanikk` means "show it", `tharu`
        # means "give it back".  That is Malayalam dropping the object when
        # it is already understood from the line before.
        if tok.kind == "kaanikk":
            self.take()
            return Show(Athu(tok.line, tok.col), tok.line, tok.col)
        if tok.kind == "tharu":
            self.take()
            return Give(Athu(tok.line, tok.col), tok.line, tok.col)

        if tok.kind == "oro":
            self.take()
            name = self.expect("NAME", "the loop's name")
            self.expect("in", "then the list to walk")
            items = self.parse_expression()
            self.expect(":", "after the list")
            body = self.parse_block({"theeru"})
            self.expect("theeru", "to close the 'ore'")
            return Each(name.text, items, body, tok.line, tok.col)

        if tok.kind == "NAME" and self.peek(1).kind == "maatt":
            self.take()
            self.take()
            expr = self.parse_expression()
            return Change(tok.text, expr, tok.line, tok.col)

        if tok.kind == "maatt":
            raise MozhiError("'maatt' needs a name before it",
                             tok.line, tok.col,
                             hint="count maattu count + 1")

        expr = self.parse_line_expression()

        if self.accept("aayi"):
            name = self.expect("NAME", "the name to keep this under")
            return Bind(name.text, expr, tok.line, tok.col)

        if self.accept("kaanikk"):
            return Show(expr, tok.line, tok.col)

        if self.accept("tharu"):
            return Give(expr, tok.line, tok.col)

        if self.accept("engil"):
            self.expect(":", "after 'engil'")
            then_block = self.parse_block({"ilyengil", "theeru"})
            else_block = None
            if self.accept("ilyengil"):
                self.expect(":", "after 'ilyengil'")
                else_block = self.parse_block({"theeru"})
            self.expect("theeru", "to close the 'engil'")
            return If(expr, then_block, else_block, tok.line, tok.col)

        return Bare(expr, tok.line, tok.col)

    def parse_line_expression(self):
        """A line may start with a verb, acting on `athu` -- the last
        line's result.  That is what makes a paragraph a pipeline."""
        tok = self.peek()
        if (tok.kind == "NAME" and tok.text in POSTFIX
                and self.peek(1).kind != "("):
            expr = Athu(tok.line, tok.col)
            while (self.peek().kind == "NAME" and self.peek().text in POSTFIX
                   and self.peek(1).kind != "("):
                verb = self.take()
                expr = Op(verb.text, expr, None, verb.line, verb.col)
            return expr
        return self.parse_expression()

    # -- expressions --------------------------------------------------------

    def parse_expression(self):
        return self.parse_logic()

    def parse_logic(self):
        left = self.parse_comparison()
        ops = []
        while self.at("and") or self.at("or"):
            op = self.take()
            right = self.parse_comparison()
            ops.append(op)
            left = Op(op.kind, left, right, left.line, left.col)
        kinds = {o.kind for o in ops}
        if len(kinds) > 1:
            bad = [o for o in ops if o.kind != ops[0].kind][0]
            raise MozhiError("'and' and 'or' are mixed with nothing "
                             "to separate them", bad.line, bad.col,
                             hint="write the grouping you mean with ( )")
        return left

    def starts_operand(self):
        tok = self.peek()
        return tok.kind in ("NUMBER", "TEXT", "NAME", "(", "[", "sheri", "thett")

    def parse_comparison(self):
        """`n 0 aa` -- n is 0.  The copula closes the sentence, the way it
        does in Malayalam.  Two operands standing next to each other can
        only be a comparison, so one operand of lookahead is enough."""
        left = self.parse_arithmetic()

        if not self.starts_operand():
            return left
        right = self.parse_arithmetic()

        if self.at("aa"):
            self.take()
            return Op("aa", left, right, left.line, left.col)
        if self.at("alya"):
            self.take()
            return Op("alya", left, right, left.line, left.col)
        # "X Y kooduthal aanu" is the full sentence -- more than, is.
        # The `aa` may be left off, the way it often is in speech.
        if self.at("kooduthal"):
            self.take()
            self.accept("aa")
            return Op("kooduthal", left, right, left.line, left.col)
        if self.at("kurav"):
            self.take()
            self.accept("aa")
            return Op("kurav", left, right, left.line, left.col)

        tok = self.peek()
        raise MozhiError("ee randu engane compare cheyyunnu? "
                         "(how should these two be compared?)",
                         tok.line, tok.col,
                         hint="two values side by side only make sense as "
                              "a comparison, closed by aa, alya, kooduthal or "
                              "kurav -- as in  n 0 aa.  If you meant a verb, "
                              "check its spelling.")

    def parse_arithmetic(self):
        left = self.parse_unary()
        ops = []
        while self.peek().kind in ("+", "-", "*", "/"):
            op = self.take()
            right = self.parse_unary()
            ops.append(op)
            left = Op(op.kind, left, right, left.line, left.col)
        kinds = {("additive" if o.kind in ("+", "-") else "multiplicative")
                 for o in ops}
        if len(kinds) > 1:
            bad = [o for o in ops if o.kind in ("*", "/")][0]
            raise MozhiError("'%s' is mixed with + or - with nothing to "
                             "separate them" % bad.kind, bad.line, bad.col,
                             hint="Mozhi reads left to right with no "
                                  "precedence. Write ( ) around the grouping "
                                  "you mean, e.g. a + (b * c)")
        return left

    def parse_unary(self):
        tok = self.peek()
        if tok.kind == "-":
            self.take()
            return Neg(self.parse_unary(), tok.line, tok.col)
        if tok.kind == "not":
            self.take()
            return Not(self.parse_unary(), tok.line, tok.col)
        return self.parse_postfix()

    def parse_postfix(self):
        expr = self.parse_primary()
        while (self.peek().kind == "NAME" and self.peek().text in POSTFIX
               and self.peek(1).kind != "("):
            verb = self.take()
            expr = Op(verb.text, expr, None, verb.line, verb.col)
        return expr

    def parse_primary(self):
        tok = self.peek()

        if tok.kind == "NUMBER":
            self.take()
            return Num(tok.value, tok.line, tok.col)

        if tok.kind == "TEXT":
            self.take()
            return Text(tok.value, tok.line, tok.col)

        if tok.kind in ("sheri", "thett"):
            self.take()
            return Truth(tok.kind == "sheri", tok.line, tok.col)

        if tok.kind == "(":
            self.take()
            inner = self.parse_expression()
            self.expect(")", "to close the group")
            return inner

        if tok.kind == "[":
            self.take()
            items = []
            if not self.at("]"):
                while True:
                    items.append(self.parse_expression())
                    if self.accept(","):
                        continue
                    break
            self.expect("]", "to close the list")
            return Lst(items, tok.line, tok.col)

        if tok.kind == "NAME":
            self.take()
            if tok.text == "athu":
                return Athu(tok.line, tok.col)
            if self.at("("):
                self.take()
                args = []
                if not self.at(")"):
                    while True:
                        args.append(self.parse_expression())
                        if self.accept(","):
                            continue
                        break
                self.expect(")", "to close the call")
                return Call(tok.text, args, tok.line, tok.col)
            return Name(tok.text, tok.line, tok.col)

        found = "the end of the line" if tok.kind == "NEWLINE" else "'%s'" % tok.kind
        raise MozhiError("oru value vendi nokki, kittiyathu %s" % found,
                         tok.line, tok.col)


# ---------------------------------------------------------------------------
# Running
# ---------------------------------------------------------------------------

class GiveBack(Exception):
    def __init__(self, value):
        self.value = value


def render(value, nested=False):
    if value is None:
        return "onnumilla"
    if isinstance(value, bool):
        return "sheri" if value else "thett"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if value == value and abs(value) != float("inf") and value == int(value):
            return str(int(value))
        return repr(value)
    if isinstance(value, str):
        return '"%s"' % value if nested else value
    if isinstance(value, list):
        return "[" + ", ".join(render(v, True) for v in value) + "]"
    raise AssertionError("cannot show %r" % (value,))


class Runner:
    def __init__(self, program):
        self.program = program
        self.functions = {f.name: f for f in program.functions}
        self.athu = None

    def run(self):
        if "main" not in self.functions:
            raise MozhiError("ithil 'function main()' ilya "
                             "(this program has no main)",
                             self.program.line, self.program.col,
                             hint="add:  function main():")
        self.call(self.functions["main"], [], 0, 0)

    def call(self, fn, args, line, col):
        if len(args) != len(fn.params):
            raise MozhiError("'%s' wants %d value(s), got %d"
                             % (fn.name, len(fn.params), len(args)), line, col)
        scope = dict(zip(fn.params, args))
        saved = self.athu
        try:
            self.exec_block(fn.body, scope)
        except GiveBack as g:
            self.athu = saved
            return g.value
        self.athu = saved
        return None

    def exec_block(self, stmts, scope):
        for stmt in stmts:
            self.exec_statement(stmt, scope)

    def exec_statement(self, stmt, scope):
        if isinstance(stmt, Bind):
            if stmt.name in scope:
                raise MozhiError(
                    "'%s' already und (already exists)" % stmt.name,
                    stmt.line, stmt.col,
                    hint="aayi brings a new name into being. To change one "
                         "that exists:  %s maatt <value>" % stmt.name)
            self.athu = self.eval(stmt.expr, scope)
            scope[stmt.name] = self.athu
            return

        if isinstance(stmt, Change):
            if stmt.name not in scope:
                raise MozhiError("'%s' enna peru ilya (no such name)" % stmt.name,
                                 stmt.line, stmt.col,
                                 hint="create it first with:  <value> aayi %s"
                                      % stmt.name)
            self.athu = self.eval(stmt.expr, scope)
            scope[stmt.name] = self.athu
            return

        if isinstance(stmt, Show):
            print(render(self.eval(stmt.expr, scope)))
            return

        if isinstance(stmt, Give):
            raise GiveBack(self.eval(stmt.expr, scope))

        if isinstance(stmt, Bare):
            self.athu = self.eval(stmt.expr, scope)
            return

        if isinstance(stmt, If):
            condition = self.eval(stmt.cond, scope)
            if not isinstance(condition, bool):
                raise MozhiError("'engil' wants sheri or thett", stmt.line,
                                 stmt.col,
                                 hint="Mozhi has no truthiness. Compare it "
                                      "to something, e.g. n 0 aa")
            if condition:
                self.exec_block(stmt.then_block, scope)
            elif stmt.else_block is not None:
                self.exec_block(stmt.else_block, scope)
            return

        if isinstance(stmt, Each):
            items = self.eval(stmt.items, scope)
            if not isinstance(items, list):
                raise MozhiError("'oro' needs a list to walk", stmt.line,
                                 stmt.col)
            for item in list(items):
                scope[stmt.name] = item
                self.exec_block(stmt.body, scope)
            del scope[stmt.name]
            return

        raise AssertionError("unhandled %r" % (stmt,))

    def eval(self, expr, scope):
        if isinstance(expr, Num):
            return expr.value
        if isinstance(expr, Text):
            return expr.value
        if isinstance(expr, Truth):
            return expr.value
        if isinstance(expr, Athu):
            return self.athu
        if isinstance(expr, Lst):
            return [self.eval(i, scope) for i in expr.items]
        if isinstance(expr, Name):
            if expr.name not in scope:
                raise MozhiError("'%s' enna peru ilya (no such name)" % expr.name,
                                 expr.line, expr.col,
                                 hint="create it first with:  <value> aayi %s"
                                      % expr.name)
            return scope[expr.name]
        if isinstance(expr, Neg):
            return -self.eval(expr.expr, scope)
        if isinstance(expr, Not):
            value = self.eval(expr.expr, scope)
            if not isinstance(value, bool):
                raise MozhiError("'not' wants sheri or thett",
                                 expr.line, expr.col)
            return not value
        if isinstance(expr, Op):
            return self.eval_op(expr, scope)
        if isinstance(expr, Call):
            return self.eval_call(expr, scope)
        raise AssertionError("unhandled %r" % (expr,))

    def eval_op(self, expr, scope):
        op = expr.op

        # Postfix verbs: the object has already been evaluated.
        if op in POSTFIX:
            value = self.eval(expr.left, scope)
            return self.postfix(op, value, expr, scope)

        if op == "and":
            return self.eval(expr.left, scope) and self.eval(expr.right, scope)
        if op == "or":
            return self.eval(expr.left, scope) or self.eval(expr.right, scope)

        left = self.eval(expr.left, scope)
        right = self.eval(expr.right, scope)

        if op == "+":
            return left + right
        if op == "-":
            return left - right
        if op == "*":
            return left * right
        if op == "/":
            if right == 0:
                raise MozhiError("pൂജ്യം kondu harikkaan pattilla "
                                 "(cannot divide by zero)", expr.line, expr.col)
            return left / right
        if op == "aa":
            return left == right
        if op == "alya":
            return left != right
        if op == "kooduthal":
            return left > right
        if op == "kurav":
            return left < right

        raise AssertionError("unhandled operator %r" % op)

    def postfix(self, verb, value, expr, scope):
        if verb == "enn":
            if not isinstance(value, (list, str)):
                raise MozhiError("'enn' counts a list or a text",
                                 expr.line, expr.col)
            return len(value)

        if verb == "lines":
            if not isinstance(value, str):
                raise MozhiError("'lines' splits a text into lines",
                                 expr.line, expr.col)
            if value == "":
                return []
            return value.rstrip("\n").split("\n")

        if verb == "cherkk":
            if isinstance(value, list):
                return "".join(render(v) for v in value)
            return render(value)

        if verb == "akkam":
            if not isinstance(value, str):
                raise MozhiError("'akkam' turns text into a number",
                                 expr.line, expr.col)
            text = value.strip()
            if not _NUMBER.match(text):
                raise MozhiError("'%s' is not a number" % value,
                                 expr.line, expr.col,
                                 hint='akkam needs text that looks like a '
                                      'number, e.g. "42"')
            return float(text) if "." in text else int(text)

        if verb == "first":
            if not isinstance(value, list) or not value:
                raise MozhiError("'first' needs a list with something in it",
                                 expr.line, expr.col)
            return value[0]

        if verb == "baaki":
            if not isinstance(value, list):
                raise MozhiError("'baaki' needs a list", expr.line, expr.col)
            return list(value[1:])

        if verb == "vaayikk":
            if not isinstance(value, str):
                raise MozhiError("'vaayikk' wants the path as text",
                                 expr.line, expr.col)
            try:
                with open(value, "r") as handle:
                    return handle.read()
            except FileNotFoundError:
                raise MozhiError("'%s' enna file illa (no such file)" % value,
                                 expr.line, expr.col)
            except OSError as problem:
                raise MozhiError("cannot read '%s': %s"
                                 % (value, problem.strerror),
                                 expr.line, expr.col)

        if verb == "odikk":
            if not isinstance(value, list) or not value:
                raise MozhiError(
                    "'odikk' wants a list of [program, arguments...]",
                    expr.line, expr.col,
                    hint='e.g.  ["/usr/bin/seq", "1", "5"] odikk')
            command = value[0]
            if not isinstance(command, str) or "/" not in command:
                raise MozhiError(
                    "'%s' is not a full path" % command, expr.line, expr.col,
                    hint="give the whole path, e.g. /usr/bin/seq, so a "
                         "reader can see which program runs")
            arguments = [render(a) for a in value[1:]]
            try:
                finished = subprocess.run(
                    [command] + arguments,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    universal_newlines=True)
            except FileNotFoundError:
                raise MozhiError("there is no program at %s" % command,
                                 expr.line, expr.col)
            if finished.returncode != 0:
                complaint = finished.stderr.strip() or "(it said nothing)"
                raise MozhiError(
                    "%s stopped with code %d, saying: %s"
                    % (command, finished.returncode, complaint),
                    expr.line, expr.col,
                    hint="Mozhi has no way to carry on after a program "
                         "fails. That is a real gap.")
            return finished.stdout

        raise AssertionError("unhandled postfix %r" % verb)

    def eval_call(self, expr, scope):
        name = expr.name
        args = [self.eval(a, scope) for a in expr.args]

        if name == "athu":
            return self.athu

        if name == "baaki":
            if len(args) != 2:
                raise MozhiError("baaki(n, d) wants 2 values",
                                 expr.line, expr.col)
            n, d = args
            if d == 0:
                raise MozhiError("cannot take a remainder with 0",
                                 expr.line, expr.col)
            return n % d

        if name == "ezhuth":
            if len(args) != 2:
                raise MozhiError("ezhuthuka(path, content) wants 2 values",
                                 expr.line, expr.col)
            path, content = args
            try:
                with open(path, "w") as handle:
                    handle.write(render(content))
            except OSError as problem:
                raise MozhiError("cannot write '%s': %s"
                                 % (path, problem.strerror),
                                 expr.line, expr.col)
            return None

        if name not in self.functions:
            raise MozhiError("'%s' enna function ilya (no such function)" % name,
                             expr.line, expr.col)
        return self.call(self.functions[name], args, expr.line, expr.col)


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------

USAGE = """Mozhi -- a programming language that reads as Manglish

  python3 mozhi.py run   path/to/program.mozhi
  python3 mozhi.py check path/to/program.mozhi

A line reads <thing> <action>, and its result flows on as `athu` (it).
"""


def main(argv):
    if len(argv) < 3 or argv[1] not in ("run", "check"):
        sys.stderr.write(USAGE)
        return 2

    path = argv[2]
    try:
        with open(path, "r") as handle:
            source = handle.read()
    except FileNotFoundError:
        sys.stderr.write("there is no file called %s\n" % path)
        return 2

    try:
        program = Parser(tokenize(source), source).parse_program()
        if argv[1] == "check":
            print("%s: vakhyam sheriyanu (reads clearly)" % path)
            return 0
        Runner(program).run()
    except MozhiError as err:
        sys.stderr.write(show_error(err, source, path) + "\n")
        return 1
    except RecursionError:
        sys.stderr.write("%s: too deep\n" % path)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
