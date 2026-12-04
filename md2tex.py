#!/usr/bin/env python3
"""Convert the Markdown subset used by the paper documents to LaTeX (XeTeX via tectonic).

Supported: #/##/### headings, paragraphs, blockquotes, bullet and numbered lists with nesting and
continuation lines, pipe tables (also inside a list item), code fences, images on their own line,
horizontal rules, **bold** and `code`. A .png image is replaced by the .pdf beside it when one exists.
"""
import os
import re
import sys

ESC = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_", "{": r"\{",
       "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}", "<": r"\textless{}",
       ">": r"\textgreater{}", "†": r"\textdagger{}", "…": r"\ldots{}", '"': r"\textquotedbl{}"}


def esc(s):
    return "".join(ESC.get(c, c) for c in s)


def code(s):
    out, run = [], 0
    for ch in s:
        e = ESC.get(ch, ch)
        if ch == " ":
            e = r"\ "
        out.append(e)
        run = run + 1 if ch.isalnum() else 0
        if ch in "/_.-=:,(|" or run and run % 14 == 0:
            out.append(r"\allowbreak{}")
    return r"\texttt{" + "".join(out) + "}"


def inline(s):
    out, i, bold = [], 0, False
    while i < len(s):
        if s[i] == "`":
            j = s.find("`", i + 1)
            if j < 0:
                out.append(esc(s[i:]))
                break
            out.append(code(s[i + 1:j]))
            i = j + 1
        elif s.startswith("**", i):
            out.append("}" if bold else r"\textbf{")
            bold = not bold
            i += 2
        else:
            out.append(ESC.get(s[i], s[i]))
            i += 1
    if bold:
        out.append("}")
    return "".join(out)


PREAMBLE = r"""\documentclass[10pt]{article}
\usepackage[letterpaper,margin=0.9in]{geometry}
\usepackage{fontspec}
\usepackage{graphicx}
\usepackage{booktabs}
\usepackage{longtable}
\usepackage{array}
\usepackage{enumitem}
\usepackage{titlesec}
\usepackage{fancyvrb}
\usepackage{microtype}
\usepackage[hidelinks,pdftitle={%(title)s}]{hyperref}
\usepackage{bookmark}
\setlist{itemsep=0.15em,topsep=0.3em,parsep=0.2em,leftmargin=1.5em}
\setlength{\parindent}{0pt}
\setlength{\parskip}{0.5em}
\titleformat{\section}{\Large\bfseries\raggedright}{}{0pt}{}
\titleformat{\subsection}{\large\bfseries\raggedright}{}{0pt}{}
\titlespacing*{\section}{0pt}{1.2em}{0.4em}
\titlespacing*{\subsection}{0pt}{0.9em}{0.3em}
\renewcommand{\arraystretch}{1.12}
\setlength{\LTpre}{0.5em}
\setlength{\LTpost}{0.5em}
\setlength{\emergencystretch}{3em}
\tolerance=2000
\hbadness=10000
\vbadness=10000
\raggedbottom
\begin{document}
"""


def table(lines, base):
    rows = [[c.strip() for c in ln.strip().strip("|").split("|")] for ln in lines]
    head, align, body = rows[0], rows[1], rows[2:]
    n = len(head)
    right = [a.endswith(":") for a in align]
    # Column widths in character units. Every column gets room for its longest unbreakable word; what is
    # left of the line is shared out by how much text each column carries.
    cap, pad = 124.0, 1.6
    def words(x):
        return [w for w in re.split(r"[\s/_.,=:()|-]+", x.replace("`", "").replace("**", "")) if w]
    nat, minw = [], []
    for c in range(n):
        cells = [head[c]] + [r[c] for r in body if c < len(r)]
        nat.append(max(len(x.replace("`", "").replace("**", "")) for x in cells))
        lw = max((len(w) for x in cells for w in words(x)), default=1)
        hw = max((len(w) for w in head[c].replace("**", "").split()), default=1) * 1.12   # header is bold
        minw.append(min(max(lw, hw) + 1.0, 30.0))
    if sum(nat) + pad * n <= cap:
        w = [max(nat[c], minw[c]) for c in range(n)]
    else:
        rem = cap - pad * n - sum(minw)
        extra = [max(min(nat[c], 420) - minw[c], 0.0) ** 0.72 for c in range(n)]
        if rem <= 0 or sum(extra) == 0:
            w = list(minw)
        else:
            w = [minw[c] + rem * extra[c] / sum(extra) for c in range(n)]
    tot = sum(x + pad for x in w)
    spec = []
    for c in range(n):
        frac = (w[c] + pad) / tot
        al = r">{\raggedleft\arraybackslash}" if right[c] else r">{\raggedright\arraybackslash}"
        spec.append(al + r"p{\dimexpr %.4f\linewidth-2\tabcolsep\relax}" % frac)
    out = [r"{\footnotesize\setlength{\tabcolsep}{3.5pt}", r"\begin{longtable}{" + "".join(spec) + "}", r"\toprule"]
    out.append(" & ".join(r"\textbf{" + inline(h) + "}" for h in head) + r" \\")
    out.append(r"\midrule\endhead")
    out.append(r"\bottomrule\endlastfoot")
    for r in body:
        r = r + [""] * (n - len(r))
        out.append(" & ".join(inline(c) for c in r[:n]) + r" \\")
    out.append(r"\end{longtable}}")
    return "\n".join(out)


def convert(src, base):
    lines = src.split("\n")
    out, i = [], 0
    title = "Untitled"
    stack = []          # open lists: (indent, env)
    para = []
    nbm = [0]

    def flush():
        if para:
            out.append(inline(" ".join(para)) + "\n")
            para.clear()

    def close_lists(to_indent=-1):
        while stack and stack[-1][0] > to_indent:
            out.append(r"\end{%s}" % stack.pop()[1])

    def heading(level, text):
        nbm[0] += 1
        cmd = {1: None, 2: r"\section*", 3: r"\subsection*"}[level]
        out.append(r"\pdfbookmark[%d]{%s}{bm%d}" % (level - 1, re.sub(r"[^A-Za-z0-9 .,:;()/'?-]", "", text.replace("&", "and")), nbm[0]))
        out.append(cmd + "{" + inline(text) + "}")

    while i < len(lines):
        ln = lines[i]
        s = ln.strip()
        if s.startswith("```"):
            flush(); close_lists()
            j = i + 1
            block = []
            while j < len(lines) and not lines[j].strip().startswith("```"):
                block.append(lines[j].replace("─", "-").replace("►", ">"))
                j += 1
            out.append(r"\begin{Verbatim}[fontsize=\scriptsize]" + "\n" + "\n".join(block) + "\n" + r"\end{Verbatim}")
            i = j + 1
            continue
        if not s:
            flush()
            # does the list continue after the blank line?
            if stack:
                j = i + 1
                while j < len(lines) and not lines[j].strip():
                    j += 1
                nxt = lines[j] if j < len(lines) else ""
                ind = len(nxt) - len(nxt.lstrip())
                is_item = re.match(r"\s*([-*]|\d+\.)\s+", nxt)
                if not nxt.strip() or (ind == 0 and not is_item):
                    close_lists()
                elif not is_item and ind > 0:
                    out.append("")          # paragraph break inside the item
            i += 1
            continue
        if s.startswith("|"):
            flush()
            j = i
            block = []
            while j < len(lines) and lines[j].strip().startswith("|"):
                block.append(lines[j])
                j += 1
            reopen = list(stack)
            close_lists()
            out.append(table(block, base))
            for ind, env in reopen:      # a table inside a list item: resume the list after it
                out.append(r"\begin{%s}%s" % (env, r"[resume]" if env == "enumerate" else ""))
                stack.append((ind, env))
            i = j
            continue
        m = re.match(r"^(#{1,3})\s+(.*)$", ln)
        if m:
            flush(); close_lists()
            if len(m.group(1)) == 1:
                title = m.group(2)
                out.append(r"{\LARGE\bfseries\raggedright " + inline(title) + r"\par}\vspace{0.6em}")
            else:
                heading(len(m.group(1)), m.group(2))
            i += 1
            continue
        if s.startswith(">"):
            flush(); close_lists()
            block = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                block.append(lines[i].strip()[1:].strip())
                i += 1
            paras, cur = [], []
            for b in block:
                if b:
                    cur.append(b)
                elif cur:
                    paras.append(" ".join(cur)); cur = []
            if cur:
                paras.append(" ".join(cur))
            out.append(r"\begin{quote}\small" + "\n" + "\n\n".join(inline(p) for p in paras) + "\n" + r"\end{quote}")
            continue
        if re.match(r"^-{3,}$", s):
            flush(); close_lists()
            out.append(r"\par\medskip\hrule\medskip")
            i += 1
            continue
        m = re.match(r"^!\[(.*?)\]\((.*?)\)\s*$", s)
        if m:
            flush(); close_lists()
            path = m.group(2)
            pdf = os.path.splitext(path)[0] + ".pdf"
            if os.path.exists(os.path.join(base, pdf)):
                path = pdf
            out.append(r"\begin{center}\includegraphics[width=\linewidth,height=0.80\textheight,keepaspectratio]{" + path + r"}\end{center}\nopagebreak")
            i += 1
            continue
        m = re.match(r"^(\s*)([-*]|\d+\.)\s+(.*)$", ln)
        if m:
            flush()
            ind = len(m.group(1))
            env = "itemize" if m.group(2) in "-*" else "enumerate"
            close_lists(ind)
            if not stack or stack[-1][0] < ind:
                out.append(r"\begin{%s}" % env)
                stack.append((ind, env))
            elif stack[-1][1] != env:
                out.append(r"\end{%s}" % stack.pop()[1])
                out.append(r"\begin{%s}" % env)
                stack.append((ind, env))
            out.append(r"\item ")
            para.append(m.group(3).strip())
            i += 1
            continue
        para.append(s)
        i += 1
    flush(); close_lists()
    return PREAMBLE % {"title": re.sub(r"[\\{}`*#]", "", title)} + "\n".join(out) + "\n\\end{document}\n"


if __name__ == "__main__":
    src_path, dst_path = sys.argv[1], sys.argv[2]
    base = os.path.dirname(os.path.abspath(src_path))
    open(dst_path, "w").write(convert(open(src_path).read(), base))
