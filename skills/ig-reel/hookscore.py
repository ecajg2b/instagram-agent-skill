#!/usr/bin/env python3
"""
hookscore.py - score the first line of a Reel on the five things strong hooks
have in common, and rank a batch of them against each other.

What this is:  five local heuristics, computed on your machine from the text
alone. They measure properties that hooks which hold attention tend to share -
a length you can say in under three seconds, a concrete marker, something at stake,
the payload at the front rather than the back, and a viewer to aim it at.

What this is NOT:  a view predictor. It was tested against 74 real short-form
hooks, transcribed from the first three seconds of the top eight and bottom
eight performers on five channels. Separating a real hook from a deliberately
bad one it does well: AUC 0.83, and 9 of 10 written-to-be-bad hooks scored
below the real median. Separating a good creator's hits from that same
creator's misses it barely does at all: AUC 0.56, where 0.50 is a coin flip.

So use it for what it measured well. It catches greetings, preambles, hooks
with nothing concrete in them and hooks that take five seconds to say. It will
not tell you which of two decent hooks will travel, and nothing that reads text
can, because that is decided by your face, your edit, your audio and who
Instagram shows it to. Trust the retention graph over this script.

Each check returns 0 to 100. Higher is better.

Usage
  python3 hookscore.py hooks.txt              # one hook per line, ranked
  python3 hookscore.py --hook "I lost $18,000 on one missing contract."
  pbpaste | python3 hookscore.py -
  python3 hookscore.py hooks.txt --json
"""

import argparse
import json
import re
import statistics
import sys

WORD_RE = re.compile(r"[A-Za-z0-9$%'’-]+")
NUMBER_RE = re.compile(
    r"\$\s?\d[\d,]*(?:\.\d+)?"                       # money, whole
    r"|\b\d[\d,]*(?:\.\d+)?\s?"                      # a figure, with or
    r"(?:%|k\b|x\b|hrs?\b|hours?\b|mins?\b|minutes?\b"  # without a unit
    r"|days?\b|weeks?\b|months?\b|years?\b)?",
    re.IGNORECASE)
PROPER_RE = re.compile(r"(?<!^)\b[A-Z][a-z]{2,}\b")
HASHTAG_RE = re.compile(r"(?:^|\s)#\w+")
EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF☀-➿]")

# Spoken hooks say their numbers out loud. "Zero dollars" and "twenty grand"
# are as concrete as "$0" and "$20,000", and counting only digits missed them.
# "one" and "first" are deliberately absent: they are filler far more often
# than they are a quantity.
SPOKEN_NUMBERS = {
    "zero", "two", "three", "four", "five", "six", "seven", "eight", "nine",
    "ten", "eleven", "twelve", "fifteen", "twenty", "thirty", "forty", "fifty",
    "sixty", "seventy", "eighty", "ninety", "hundred", "thousand", "million",
    "billion", "dozen", "half", "twice", "triple",
}
MONEY_WORDS = {
    "dollars", "dollar", "bucks", "grand", "percent", "cents",
    "millionaire", "billionaire", "revenue", "profit", "salary", "rent",
}

# Words that put something on the line. A hook with none of these is a
# statement; a hook with one is a reason to keep watching.
STAKES = {
    "stop", "never", "wrong", "mistake", "mistakes", "lost", "lose", "losing",
    "cost", "costs", "broke", "broken", "failed", "failure", "fail", "nobody",
    "no", "not", "don't", "dont", "doesn't", "didn't", "can't", "won't",
    "quit", "quitting", "fired", "deleted", "delete", "killed", "kills", "kill",
    "replaced", "replaces", "cut", "beat", "free", "paid", "charged", "hired",
    "saved", "first",
    "banned", "illegal", "worst", "hate", "hated", "wasted", "waste", "scam",
    "lie", "lied", "lying", "truth", "secret", "hidden", "stole", "stolen",
    "before", "until", "instead", "but", "except", "unless", "problem",
    "risk", "danger", "warning", "regret", "wish", "should", "shouldn't",
    "still", "already", "only", "without", "versus", "vs", "actually",
}

# Openers that spend the first second saying nothing.
WEAK_OPENERS = [
    "so", "ok", "okay", "hey", "hi", "hello", "guys", "yo", "alright",
    "welcome", "today", "basically", "honestly", "look", "listen", "um",
    "just", "let", "lets", "let's", "i wanted", "i want", "one of",
    "have you", "did you", "do you", "are you", "in this", "in today",
    "the thing", "a lot", "there is", "there are", "this is", "it is",
    "as a", "when it", "if you've", "you know",
]

# Imperatives that earn the front position.
IMPERATIVES = {
    "stop", "steal", "copy", "delete", "try", "watch", "read", "save",
    "use", "build", "make", "write", "send", "take", "start", "quit",
    "never", "always", "don't", "dont", "do", "put", "run", "check",
}

DEALBREAKERS = [
    (re.compile(r"(?i)^\s*(?:stop scrolling|don'?t scroll)"),
     "Opens with \"stop scrolling\". Asking for attention proves you have not earned it."),
    (re.compile(r"(?i)\b(?:in (?:this|today'?s) (?:video|reel)|i'?m going to show you|i'?ll show you how)\b"),
     "Video preamble. Delete it and open on the payoff."),
    (re.compile(r"(?i)^\s*(?:hey |hi |what'?s up |welcome )"),
     "Greeting. Nobody came to the feed to be greeted."),
    (HASHTAG_RE,
     "Hashtag in the hook. Hashtags belong at the bottom of the caption, if anywhere."),
    (EMOJI_RE,
     "Emoji in the hook. On-screen text at hook size has room for words or for an emoji, not both."),
]


# ---------------------------------------------------------------------------
# Language support (fork: ecajg2b). English is the default and runs exactly as
# upstream. Spanish swaps the word lists, the regexes and the length window.
# The Spanish numbers are a starting point, not a validated result: re-run the
# AUC test described in LANG.md before trusting them, and pass --wps with your
# own measured speaking rate.
# ---------------------------------------------------------------------------
LANG = "en"
WPS = 2.75            # words per second, spoken (~165 wpm)
LEN_MIN, LEN_MAX = 5, 12
CHAR_MAX = 60
YOU_RE = re.compile(r"\b(you|your|you're|youre|yourself)\b")
ME_RE = re.compile(r"\b(i|my|me|we|our)\b")
YOU_VERBS = set()


def strip_accents(text):
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", text)
                   if unicodedata.category(c) != "Mn")


def key(word):
    """Normalise a token for set lookups. Spanish ignores accents, because
    people type 'perdi' as often as 'perdí'."""
    w = word.lower().strip("'’")
    return strip_accents(w) if LANG == "es" else w


def _norm_set(items):
    return {strip_accents(x.lower()) for x in items}


ES = {
    "WORD_RE": r"[\w$%'’-]+",
    "NUMBER_RE": (
        r"\$\s?\d[\d,]*(?:\.\d+)?"
        r"|\b\d[\d,]*(?:\.\d+)?\s?"
        r"(?:%|k\b|x\b|hrs?\b|horas?\b|min\b|minutos?\b|seg\b|segundos?\b"
        r"|d[ií]as?\b|semanas?\b|mes(?:es)?\b|a[ñn]os?\b|mil\b|millones\b"
        r"|m2\b|metros?\b|w\b|watts?\b|kwh\b|mbps\b|tb\b|mp\b)?"),
    "PROPER_RE": r"(?<!^)\b[A-ZÁÉÍÓÚÑ][a-záéíóúñü]{2,}\b",
    "SPOKEN_NUMBERS": [
        "cero", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho",
        "nueve", "diez", "once", "doce", "quince", "veinte", "treinta",
        "cuarenta", "cincuenta", "sesenta", "setenta", "ochenta", "noventa",
        "cien", "ciento", "cientos", "mil", "millón", "millones", "docena",
        "mitad", "doble", "triple",
    ],
    "MONEY_WORDS": [
        "dólares", "dólar", "balboas", "centavos", "millonario", "factura",
        "facturas", "presupuesto", "ganancia", "ganancias", "sueldo",
        "salario", "alquiler", "renta", "cotización", "inversión",
    ],
    "STAKES": [
        "no", "nunca", "jamás", "nadie", "ni", "error", "errores", "equivocado",
        "equivocada", "mal", "perdí", "perdiste", "perder", "pierdes", "pérdida",
        "costó", "cuesta", "cuestan", "caro", "roto", "rota", "dañado", "dañó",
        "falló", "falla", "fallas", "fracaso", "gratis", "pagué", "pagaste",
        "pagar", "cobran", "cobró", "ahorré", "ahorras", "ahorrar", "ahorro",
        "despedido", "borré", "prohibido", "ilegal", "peor", "odio", "odiaba",
        "desperdicio", "estafa", "mentira", "mintieron", "verdad", "secreto",
        "oculto", "robo", "robaron", "ladrón", "ladrones", "hackearon",
        "quemó", "quemado", "apagón", "incendio", "inundación", "antes",
        "hasta", "sino", "pero", "excepto", "salvo", "problema", "riesgo",
        "peligro", "advertencia", "arrepiento", "ojalá", "deberías", "debería",
        "todavía", "ya", "solo", "sin", "contra", "vs", "realmente", "primero",
        "primer", "reemplazó", "reemplazado", "cuidado", "ojo", "dejé", "deja",
    ],
    # Matched as whole words against the first four words of the hook.
    "WEAK_OPENERS": [
        "hola", "bueno", "pues", "entonces", "oye", "chicos", "amigos", "gente",
        "hoy", "básicamente", "honestamente", "sinceramente", "mira", "miren",
        "escucha", "eh", "este", "ok", "okay", "vale", "bienvenidos",
        "bienvenidas", "qué tal", "les traigo", "te traigo", "les voy", "te voy",
        "vamos a", "quiero", "quería", "en este", "en el video", "en el reel",
        "sabías que", "alguna vez", "has", "uno de", "una de", "esto es", "hay",
        "es", "la verdad", "a ver", "cuando uno", "cuando se", "si eres",
        "como sabes", "como saben",
    ],
    "IMPERATIVES": [
        "para", "deja", "deje", "copia", "copie", "borra", "borre", "prueba",
        "pruebe", "lee", "guarda", "guarde", "usa", "use", "haz", "haga",
        "pon", "ponga", "revisa", "revise", "instala", "instale", "evita",
        "evite", "cambia", "cambie", "compra", "apaga", "olvida", "olvídate",
        "roba", "róbate", "nunca", "siempre", "no", "antes",
    ],
    "YOU_RE": r"\b(t[uú]|te|ti|tus|contigo|usted|ustedes|vos)\b",
    "ME_RE": r"\b(yo|mi|mis|me|m[ií]o|m[ií]a|nosotros|nos|nuestr[oa]s?|conmigo)\b",
    "YOU_VERBS": [
        "tienes", "puedes", "sabes", "quieres", "necesitas", "pagas", "pierdes",
        "gastas", "haces", "eres", "vas", "crees", "compraste", "pagaste",
        "instalaste", "dejaste", "hiciste", "sabías", "tenías", "deberías",
        "viste", "usas", "vives", "dejas", "estás", "llegas", "duermes",
    ],
    "LEN_MIN": 6, "LEN_MAX": 14, "CHAR_MAX": 72,
    "DEALBREAKERS": [
        (r"(?i)^\s*(?:deja de (?:hacer )?scroll|no (?:hagas|des) scroll|no deslices|para de deslizar)",
         "Abre con \"deja de hacer scroll\". Pedir atención demuestra que no te la ganaste."),
        (r"(?i)\b(?:en (?:este|el) (?:video|reel)(?: de hoy)?|(?:te|les) voy a (?:enseñar|mostrar|explicar)|(?:hoy )?(?:te|les) traigo)\b",
         "Preámbulo de video. Bórralo y abre con lo que prometes."),
        (r"(?i)^\s*[¡¿]?\s*(?:hola|hey|qu[eé] tal|buenas|bienvenid[oa]s)\b",
         "Saludo. Nadie entró al feed para que lo saluden."),
        (r"(?:^|\s)#\w+",
         "Hashtag en el gancho. Los hashtags van al final del caption, si acaso."),
        (r"[\U0001F300-\U0001FAFF☀-➿]",
         "Emoji en el gancho. El texto grande en pantalla tiene espacio para palabras o para un emoji, no ambos."),
    ],
}


def set_lang(lang="en", wps=None):
    """Switch every table the checks read. English is a no-op."""
    global LANG, WPS, LEN_MIN, LEN_MAX, CHAR_MAX, WORD_RE, NUMBER_RE, PROPER_RE
    global SPOKEN_NUMBERS, MONEY_WORDS, STAKES, WEAK_OPENERS, IMPERATIVES
    global DEALBREAKERS, YOU_RE, ME_RE, YOU_VERBS
    if lang not in ("en", "es"):
        raise ValueError(f"unsupported language: {lang}")
    if wps:
        WPS = float(wps)
    if lang == "en":
        return
    LANG = "es"
    WORD_RE = re.compile(ES["WORD_RE"])
    NUMBER_RE = re.compile(ES["NUMBER_RE"], re.IGNORECASE)
    PROPER_RE = re.compile(ES["PROPER_RE"])
    SPOKEN_NUMBERS = _norm_set(ES["SPOKEN_NUMBERS"])
    MONEY_WORDS = _norm_set(ES["MONEY_WORDS"])
    STAKES = _norm_set(ES["STAKES"])
    WEAK_OPENERS = [strip_accents(x) for x in ES["WEAK_OPENERS"]]
    IMPERATIVES = _norm_set(ES["IMPERATIVES"])
    YOU_RE = re.compile(ES["YOU_RE"])
    ME_RE = re.compile(ES["ME_RE"])
    YOU_VERBS = _norm_set(ES["YOU_VERBS"])
    LEN_MIN, LEN_MAX, CHAR_MAX = ES["LEN_MIN"], ES["LEN_MAX"], ES["CHAR_MAX"]
    DEALBREAKERS = [(re.compile(r), m) for r, m in ES["DEALBREAKERS"]]


def _is_proper(token):
    if LANG == "en":                     # upstream behaviour, unchanged
        return PROPER_RE.match(token)
    # PROPER_RE's (?<!^) never matches a lone token, so Spanish checks the
    # token shape directly. Upstream has the same blind spot in English.
    return re.fullmatch(r"[A-ZÁÉÍÓÚÑ][a-záéíóúñü]{2,}", token)


def _weak_opener(low):
    if LANG == "en":                     # upstream behaviour, unchanged
        opener = " ".join(low[:2])
        for weak in WEAK_OPENERS:
            if opener.startswith(weak) or low[0] == weak:
                return weak
        return None
    opener = " ".join(low[:4])           # whole-word match, longest first
    for weak in sorted(WEAK_OPENERS, key=len, reverse=True):
        if opener == weak or opener.startswith(weak + " "):
            return weak
    return None


def clamp(n):
    return max(0.0, min(100.0, n))


def words(text):
    # "$18,000" is one word when it is spoken, so it is one word here too.
    return WORD_RE.findall(re.sub(r"(?<=\d),(?=\d)", "", text))


def check_length(text):
    """A hook has to land before the thumb moves. Roughly two seconds."""
    w = words(text)
    n = len(w)
    secs = n / WPS                       # ~165 words per minute, spoken
    chars = len(text.strip())
    if LEN_MIN <= n <= LEN_MAX:
        score = 100.0
    elif n < LEN_MIN:
        score = clamp(100 - (LEN_MIN - n) * 20)
    else:
        score = clamp(100 - (n - LEN_MAX) * 11)
    if chars > CHAR_MAX:                 # two lines of big on-screen text
        score -= 12
    return clamp(score), f"{n} words, {chars} chars, ~{secs:.1f}s spoken (want {LEN_MIN}-{LEN_MAX} words)"


def check_specificity(text):
    """One concrete thing beats three abstract ones."""
    nums = [n.strip() for n in NUMBER_RE.findall(text) if n.strip()]
    propers = set(PROPER_RE.findall(text))
    low = [key(w) for w in words(text)]
    spoken = [w for w in low if w in SPOKEN_NUMBERS or w in MONEY_WORDS]
    hits = len(nums) + len(propers) + len(spoken)
    score = 15.0 if hits == 0 else clamp(45 + hits * 30)
    found = ", ".join(nums[:2] + sorted(propers)[:2] + spoken[:2])
    return score, (f"{hits} concrete marker(s)" + (f": {found}" if found else
                   " - no number, no name, nothing checkable"))


def check_stakes(text):
    """Tension, cost, negation. Something the viewer might lose."""
    w = [key(x) for x in words(text)]
    hits = [x for x in w if x in STAKES]
    markers = sorted(set(hits))
    if re.search(r"\$\s?\d", text):
        markers.append("a price")
    n = len(markers)
    score = {0: 20.0, 1: 70.0}.get(n, 100.0)
    detail = f"{n} tension marker(s)" + (f": {', '.join(markers[:4])}" if markers else
                                         " - nothing is at stake in this line")
    return clamp(score), detail


def check_frontload(text):
    """The interesting word cannot be in position nine."""
    w = words(text)
    if not w:
        return 0.0, "empty"
    low = [key(x) for x in w]
    penalty = 0
    hit_opener = _weak_opener(low)
    if hit_opener:
        penalty = 30
    payload = None
    for i, token in enumerate(low):
        if (token in STAKES or token in SPOKEN_NUMBERS or token in MONEY_WORDS
                or NUMBER_RE.match(w[i]) or (i and _is_proper(w[i]))):
            payload = i
            break
    if payload is None:
        base = 30.0
        where = "no payload word anywhere in the line"
    elif payload <= 3:
        base = 100.0
        where = f"payload at word {payload + 1}"
    elif payload <= 6:
        base = 70.0
        where = f"payload at word {payload + 1}, could move forward"
    else:
        base = 40.0
        where = f"payload at word {payload + 1}, too late"
    detail = where + (f"; weak opener \"{hit_opener}\"" if hit_opener else "")
    return clamp(base - penalty), detail


def check_address(text):
    """Aimed at one viewer, or floating in the air."""
    low = text.lower()
    w = [key(x) for x in words(text)]
    if YOU_RE.search(low) or any(x in YOU_VERBS for x in w):
        return 100.0, "speaks to the viewer"
    if w and w[0] in IMPERATIVES:
        return 90.0, f"imperative opener (\"{w[0]}\")"
    if ME_RE.search(low):
        return 70.0, "first person, no viewer named"
    return 35.0, "third person, nobody in the room"


CHECKS = ["LENGTH", "SPECIFICITY", "STAKES", "FRONTLOAD", "ADDRESS"]


def run(text):
    results = {
        "LENGTH": check_length(text),
        "SPECIFICITY": check_specificity(text),
        "STAKES": check_stakes(text),
        "FRONTLOAD": check_frontload(text),
        "ADDRESS": check_address(text),
    }
    flags = [msg for pattern, msg in DEALBREAKERS if pattern.search(text)]
    scores = [results[c][0] for c in CHECKS]
    # The weakest property caps the hook, same logic as detect.py: one bad
    # property is enough for the thumb to keep moving.
    overall = statistics.mean(scores) * 0.6 + min(scores) * 0.4 - len(flags) * 15
    overall = clamp(overall)
    verdict = "STRONG" if overall >= 70 and min(scores) >= 55 and not flags else (
        "OK" if overall >= 50 else "WEAK")
    return results, overall, verdict, flags


def bar(score, width=24):
    filled = round(score / 100 * width)
    return "#" * filled + "." * (width - filled)


def render_one(text, results, overall, verdict, flags, out=sys.stdout):
    print("\nHOOK SCORE", file=out)
    print("=" * 62, file=out)
    print(f"  \"{text.strip()}\"\n", file=out)
    for name in CHECKS:
        score, detail = results[name]
        print(f"  {name:<13} {bar(score)} {score:5.1f}", file=out)
        print(f"  {'':<13} {detail}", file=out)
    print("-" * 62, file=out)
    print(f"  {'HOOK SCORE':<13} {bar(overall)} {overall:5.1f}   {verdict}", file=out)
    for f in flags:
        print(f"\n  DEALBREAKER  {f}", file=out)
    if verdict != "STRONG":
        weakest = min(CHECKS, key=lambda c: results[c][0])
        print(f"\n  Weakest property: {weakest}. Fix that one and re-run.", file=out)
    print("", file=out)


def render_table(rows, out=sys.stdout):
    print("\nHOOK RANKING\n" + "=" * 78, file=out)
    for i, r in enumerate(rows, 1):
        mark = "->" if i == 1 else "  "
        hook = r["hook"] if len(r["hook"]) <= 62 else r["hook"][:59] + "..."
        print(f"{mark} {r['score']:5.1f} {r['verdict']:<7} {hook}", file=out)
        print(f"        weakest: {r['weakest']} ({r['checks'][r['weakest']]['score']:.0f})", file=out)
        for f in r["flags"]:
            print(f"        dealbreaker: {f}", file=out)
    print("\nShoot the top one. If the top one is under 50, none of these are the hook.\n",
          file=out)


def main():
    ap = argparse.ArgumentParser(description="Score a Reel hook on five properties.")
    ap.add_argument("input", nargs="?", default="-", help="file with one hook per line, or -")
    ap.add_argument("--hook", help="score a single hook given on the command line")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--lang", choices=["en", "es"], default="en",
                    help="hook language (default en, same as upstream)")
    ap.add_argument("--wps", type=float, help="your speaking rate in words per second")
    args = ap.parse_args()
    set_lang(args.lang, args.wps)

    if args.hook:
        lines = [args.hook]
    else:
        raw = sys.stdin.read() if args.input == "-" else open(args.input, encoding="utf-8").read()
        lines = [l.strip() for l in raw.splitlines() if l.strip()]
    if not lines:
        print("nothing to score", file=sys.stderr)
        sys.exit(2)

    payload = []
    for line in lines:
        results, overall, verdict, flags = run(line)
        payload.append({
            "hook": line,
            "checks": {k: {"score": round(v[0], 1), "detail": v[1]} for k, v in results.items()},
            "weakest": min(CHECKS, key=lambda c: results[c][0]),
            "flags": flags,
            "score": round(overall, 1),
            "verdict": verdict,
        })

    if args.json:
        print(json.dumps(payload if len(payload) > 1 else payload[0], indent=2, ensure_ascii=False))
        return

    if len(payload) == 1:
        results, overall, verdict, flags = run(lines[0])
        render_one(lines[0], results, overall, verdict, flags)
    else:
        render_table(sorted(payload, key=lambda r: -r["score"]))

    sys.exit(0 if max(p["score"] for p in payload) >= 70 else 1)


if __name__ == "__main__":
    main()
