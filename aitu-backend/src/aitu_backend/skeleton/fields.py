"""The printed fields, the group and the derived fields of a work (implementation 09, Phase 3, text stage of the skeleton).

The text OCR gives the lines printed above the start of a work (and the numeral beside the staff), in reading order::

    lines = [{"text": "A Madame la Comtesse E. de Flahaut", "box": [x0, y0, x1, y1], "conf": 0.96},
             {"text": "BOLÉRO", ...}, {"text": "FR. CHOPIN", ...}, {"text": "Op. 19", ...}]

``printed_fields(lines)`` -> ``(printed, evidence)``: the ``Printed`` dict of the skeleton (title, subtitle, opus, number, key,
composer, other) and one evidence entry per field saved (the line's box, text, conf, ``source: ocr``). A field that is not
printed is ``None``; nothing is invented. Values keep the printed spelling ("Op. 28", "Nº 1", "PRÉLUDES"); the digits-only reading
is in ``heading.parse_heading``.

``group_of(analyses)``: the collection heading at the start of a collection, carried to the works that follow (numbers n+1 of the
same opus), stopped by a new collection heading or a standalone work. ``derived_fields(work, file_hint, folder)``: composer
from the folder and genre (a folder of the library: Nocturnes, Mazurkas, ...) from the title, the group, the file name, the folder
name, each with its source.

    an = [analyze_heading(lines_of_work) for lines_of_work in book]      # one Analysis per work, in order
    groups = group_of(an)                                                 # [{"group", "evidence", "head"}, ...]
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from aitu_backend.skeleton.heading import roman_to_int, scan_heading, strip_accents

__all__ = ["analyze_heading", "printed_fields", "group_of", "derived_fields", "genre_of", "Analysis", "GENRE_FOLDERS",
           "SURNAMES", "OTHER_GENRE"]

OTHER_GENRE = "other"

# ---------------------------------------------------------------------------------------------------------------- genres
# (folder of the library, regex on the lowercase accent-stripped text); the first match by position in the text wins
GENRE_FOLDERS: list[tuple[str, str]] = [
    ("Nocturnes", r"nocturn|notturn|nokturn"),
    ("Waltzes", r"waltz|valse|walzer|valzer|vals\b|valses|wals\b"),
    ("Mazurkas", r"mazurk|mazurek|mazur\b"),
    ("Polonaises", r"polonais|polacca|polonez|polonaz|polonase|polonese"),
    ("Études", r"etude|etuden|studie|studi\b|\bstudy\b|ejercicio"),
    ("Préludes", r"prelud|pralud|praeludi|praelud|preludi"),
    ("Impromptus", r"impromptu"),
    ("Ballades", r"ballad|ballata|balada"),
    ("Scherzos", r"scherz"),
    ("Sonatas", r"sonat|sonate"),
    ("Concertos", r"(?<!de )(?<!d')concert(?!ino)|konzert(?!stuck)|concierto"),
    ("Variations", r"variation|variazion|variacion|variaciones|variatie"),
    ("Fantasies", r"fantais|fantasi|fantasy|fantazi"),
    ("Rondos", r"\brondo|rondeau|\brondeaux"),
    ("Minuets", r"menuet|minuet|minuett|menuett"),
    ("German Dances", r"deutsche tanz|deutsche|german dance|danses allemandes|landler|danze tedesche"),
]
_GENRE_RX = [(name, re.compile(rx)) for name, rx in GENRE_FOLDERS]


def _plain(s: str) -> str:
    return strip_accents(unicodedata.normalize("NFC", s or "")).lower().replace("ß", "ss").replace("ł", "l").replace("œ", "oe")


def genre_of(text: str | None) -> str | None:
    """The genre folder named by a text (the first genre word by position), or ``None``."""
    t = _plain(text or "")
    if not t:
        return None
    best: tuple[int, str] | None = None
    for name, rx in _GENRE_RX:
        m = rx.search(t)
        if m and (best is None or m.start() < best[0]):
            best = (m.start(), name)
    return best[1] if best else None


# ---------------------------------------------------------------------------------------------------------------- composers
SURNAMES = {
    "chopin", "brahms", "liszt", "schubert", "schumann", "schumman", "mozart", "beethoven", "bach", "haydn", "rachmaninoff",
    "rachmaninov", "rachmaninow", "rakhmaninov", "debussy", "ravel", "scriabin", "skriabin", "scriabine", "prokofiev", "prokofieff",
    "tchaikovsky", "tschaikowsky", "tchaikovski", "mendelssohn", "grieg", "faure", "satie", "albeniz", "granados", "falla", "medtner",
    "balakirev", "mussorgsky", "moussorgsky", "borodin", "schoenberg", "schonberg", "bartok", "kodaly", "janacek", "dvorak", "smetana",
    "field", "clementi", "czerny", "hummel", "weber", "handel", "haendel", "scarlatti", "couperin", "rameau", "saint-saens", "franck",
    "bizet", "poulenc", "szymanowski", "paderewski", "moszkowski", "godowsky", "busoni", "reger", "strauss", "wagner", "bruckner",
    "mahler", "sibelius", "nielsen", "gershwin", "copland", "joplin", "stravinsky", "strawinsky", "shostakovich", "schostakowitsch",
    "glinka", "rubinstein", "thalberg", "alkan", "kuhlau", "diabelli", "hensel", "lyadov", "liadov", "glazunov", "arensky",
    "kabalevsky", "khachaturian", "ginastera", "villa-lobos", "turina", "mompou", "soler", "paganini", "vivaldi", "corelli",
    "purcell", "telemann", "buxtehude", "pachelbel", "frescobaldi", "sweelinck", "byrd", "gibbons", "dussek", "cramer", "moscheles",
    "kalkbrenner", "henselt", "heller", "gade", "reinecke", "raff", "goetz", "cui", "ives", "cage", "barber", "bernstein",
    "messiaen", "dutilleux", "honegger", "milhaud", "koechlin", "chaminade", "godard", "massenet", "gounod", "offenbach",
    "lalo", "chabrier", "dukas", "roussel", "ibert", "ponce", "lecuona", "nazareth", "gottschalk", "macdowell", "tcherepnin",
    "rimsky-korsakov", "korsakov", "taneyev", "lyapunov", "liapunov", "rebikov", "grechaninov", "gliere", "myaskovsky", "chopin.",
}
_NEEDS_FORENAME = {"field", "cui", "ives", "cage", "soler", "heller", "gade", "raff", "byrd", "barber", "lalo", "goetz", "franck",
                   "strauss", "weber", "bach", "handel"}
_FORENAMES = {
    "johannes", "johann", "john", "jean", "sebastian", "franz", "ferenc", "frederic", "frederick", "friedrich", "fryderyk", "ludwig",
    "wolfgang", "amadeus", "amadeo", "sergei", "sergey", "sergej", "serge", "robert", "clara", "felix", "claude", "maurice", "alexander",
    "alexandre", "alexandr", "aleksandr", "piotr", "peter", "pyotr", "petr", "joseph", "josef", "joseph", "franz", "edvard", "edward",
    "carl", "karl", "claudio", "domenico", "georg", "georges", "george", "giacomo", "giuseppe", "isaac", "isaak", "enrique",
    "manuel", "erik", "eric", "igor", "dmitri", "dmitry", "anton", "antonin", "bedrich", "bela", "zoltan", "leos", "nikolai",
    "nicolai", "mili", "modest", "camille", "cesar", "gabriel", "francis", "henri", "hector", "charles", "louis", "ignaz", "ignace",
    "ignacy", "henryk", "stanislaw", "moritz", "maurycy", "leopold", "leopoldo", "fanny", "fr", "ch", "j", "s", "w", "a",
}
_PARTICLES = {"van", "von", "de", "di", "du", "da", "della", "zu"}
_MENTION = {"von", "de", "by", "sur", "uber", "nach", "after", "on", "d'", "theme", "thema", "du", "di", "of", "for", "pour",
            "thème", "über", "à", "a", "para", "sobre", "su", "da", "from", "aus", "dem", "des", "über", "ein", "eines", "einen", "avec",
            "mit", "und", "et", "and", "e", "y"}
_INITIAL = re.compile(r"^[A-ZÀ-ÝŁŚŻ]{1,3}\.?-?(?:[A-ZÀ-Ý]\.)?$")
_YEARS = re.compile(r"^\(\s*(?:1[4-9]|20)\d\d\s*[-–—]\s*(?:1[4-9]|20)?\d{2,4}\s*\)$")

# ---------------------------------------------------------------------------------------------------------------- line classes
_DEDICATION = re.compile(
    r"zugeeignet|gewidmet|dedicated|dedicat[eoi]|d[ée]di[ée]|dedicad[oa]|\bhommage\b|^\s*(?:à|a|au|aux|an|to|pour)\s+"
    r"(?:m(?:me|lle|lles|onsieur|adame|ademoiselle|r|rs|iss|\.)|son|sa|mon|ma|mes|ses|la|le|l'|monsieur|madame|mademoiselle|herrn|frau|"
    r"fr[äa]ulein|signor|signora|sua|suo|sr\.|sa)\b", re.I)
_EDITOR = re.compile(
    r"\b(edited|edition|fingered|fingering|revised|revision|herausgegeben|herausgeber|bearbeitet|bearbeitung|revidiert|erg[äa]nzt|"
    r"erg[äa]nzung|arranged|arrangement|arrang|transcri|urtext|r[ée]vis[ée]|r[ée]vision|doigt[ée]|r[ée]dig[ée]|[ée]dit[ée]|"
    r"gedicht|poem|po[èe]me|poesia|dichtung|text by|words by|preface|vorwort|pr[ée]face|prefazione|übertragen|uebertragen)\b|"
    r"^\s*[ée]d\.\s|\bed\.\s+by\b", re.I)
_INSTRUMENT = re.compile(r"^\s*(?:(?:pour|for|für|fur|per|para)\s+(?:le\s+|il\s+|das\s+|the\s+)?)?(?:piano(?:forte)?|klavier|clavier|"
                         r"pianoforte|cembalo|orgue|organ|orgel)\s*(?:solo|allein|seul)?\s*\.?$", re.I)
_HEFT = re.compile(r"^(?:heft|band|vol\.?|volume|livre|cahier|book|libro|teil|part)\s+(?:\d{1,2}|[IVX]{1,5})\.?$|"
                   r"^(?:erste[rn]?|zweite[rn]?|dritte[rn]?|vierte[rn]?|f[uü]nfte[rn]?|1\.|2\.|3\.)\s+(?:abtheilung|abteilung|theil|teil|heft|buch)\.?$",
                   re.I)
_POSTH = re.compile(r"^\(?\s*(?:oeuvre|œuvre|opus|werk|work)?\s*(?:posth\w*|nachgelassen\w*|postum\w*)\s*\.?\)?$", re.I)
_LONE_PAIR = re.compile(r"^(\d{1,3})\.?\s+([IVX]{1,4})\.?$")
_COMPOSED = re.compile(r"^\(?\s*(?:komponiert|componirt|componiert|komponirt|composed|compos[ée]e?|composta|geschrieben|entstanden|"
                       r"written|skomponowan\w*|compuesto|vollendet|bearbeitet)\b", re.I)
_MONTHS = re.compile(r"\b(?:jan(?:uar|uary|vier)?|feb(?:ruar|ruary)?|f[ée]vrier|m[äa]rz|march|mars|apr(?:il)?|mai|may|juni?|june|juin|"
                     r"juli?|july|juillet|aug(?:ust)?|ao[ûu]t|sep(?:t|tember|tembre)?|okt(?:ober)?|oct(?:ober|obre)?|nov(?:ember|embre)?|"
                     r"dez(?:ember)?|dec(?:ember)?|d[ée]cembre)\.?\s*\d{0,2},?\s*(?:1[5-9]|20)\d\d", re.I)
# a date written as a period of the year or as a span: "vor Herbst 1815", "Sommer - Herbst 1812 (?)", "Zwischen 1821 und 1823", "1815 oder 1816 (?)"
_PERIOD_DATE = re.compile(r"^\(?\s*(?:(?:vor|nach|zwischen|um|gegen|kurz|anfang|ende|mitte|sommer|herbst|winter|fr[üu]h(?:jahr|ling)|entstanden|"
                          r"before|after|between|around|early|late|spring|summer|autumn|fall)\b[\s\-–—/,.]*)+[^/]{0,24}?\b(?:1[5-9]|20)\d\d\b.{0,24}$|"
                          r"^\(?\s*(?:1[5-9]|20)\d\d\s*(?:oder|und|bis|or|and|to|[-–—/])\s*(?:1[5-9]|20)?\d{2,4}\b.{0,12}$", re.I)
_FORM_NUMBER = re.compile(
    r"^(?P<word>sonata|sonate|sonatina|sonatine|sonatina|concerto|konzert|concert|symphony|symphonie|sinfonie|sinfonia|suite|partita|"
    r"quartet|quartett|quintet|quintett|trio|fantasia|fantasie|fantaisie|rondo|ballade|ballata|impromptu|nocturne|notturno|nokturn|"
    r"[ée]tude|etude|studie|pr[ée]lude|praeludium|mazurka|polonaise|polonez|waltz|valse|walzer|scherzo|bagatelle|intermezzo|"
    r"capriccio|caprice|rhapsody|rhapsodie|romance|romanze|variations|variationen|toccata|invention|fuga|fuge|fugue)\s+"
    r"(?P<num>[IVXLC]{1,6}|\d{1,3})\s*\.?\s*$", re.I)
_LEAD_TITLE = re.compile(r"^\s*\(?(\d{1,3})\s*[.)]\s*(?=[^\W\d_]{2})(.+)$")  # "11. Menuett in A": the item number before its title
# an OCR reads "Op." as "0p." and the number sign as "Ne", "Nri", "xe": read so only in front of a number (the evidence keeps the raw text)
_OP_FIX = re.compile(r"(?<![A-Za-z0-9])0p(?=\.?\s*\d)")
_NO_FIX = re.compile(r"(?<![A-Za-z0-9])(?:Ne|Nri|Nrı|xe|Nc|Ng)(?=\.?\s*\d)")
_YEAR_ONLY = re.compile(r"^\(?\s*(?:ca\.?\s*)?(?:1[4-9]|20)\d\d(?:\s*[-–—/]\s*(?:1[4-9]|20)?\d{2,4})?(?:\s*\(\??\))?\s*\)?\.?$")
_SECTION = re.compile(r"^[A-H]\.\s+[A-ZÀ-ÝÄÖÜ0-9][A-ZÀ-ÝÄÖÜ0-9 ,.'’\-–—:()0-9]{3,}[\s\"”“°*º˚]*$")
_LONE = re.compile(r"^[\(\[]?\s*(\d{1,3}|[IVXLC]{1,6})\s*[\.\)\]]?$")
_TEMPO = re.compile(
    r"^\(?\s*(?:allegro|allegretto|andante|andantino|adagio|adagietto|largo|larghetto|lento|presto|prestissimo|vivace|vivo|moderato|"
    r"maestoso|grave|scherzando|sostenuto|cantabile|agitato|con\s+\w+|tempo|molto|assai|poco|pi[uù]|meno|animato|appassionato|"
    r"espressivo|sempre|energico|risoluto|comodo|lentamente|langsam|schnell|m[äa][ßs]ig|lebhaft|rasch|ruhig|mod[ée]r[ée]|vif|lent|"
    r"anim[ée]|tr[èe]s|doux|a\s+tempo|con\s+fuoco|sostenuto|allegro)\b", re.I)
_METRO = re.compile(r"[♩♪♫]|M\.\s?M\.|(?:^|\s)[JQ♩]\s*=\s*\d+|=\s*\d{2,3}\b")
_CATLINE = re.compile(r"^\s*(?:K[öo]chel|K\.?\s?V\.?\s*\d|K\.\s*\d|BWV|Hob\.|WoO|Anh\.|Hess\.|RV\s*\d|L\.\s*\d|S\.\s*\d|D\.?\s*\d)", re.I)
_COLLECTIVE = re.compile(
    r"\b(?:un|une|deux|trois|quatre|cinq|six|sept|huit|neuf|dix|onze|douze|ein|eine|zwei|drei|vier|f[uü]nf|sechs|sieben|acht|neun|"
    r"zehn|zw[öo]lf|two|three|four|five|seven|eight|nine|ten|twelve|due|tre|quattro|cinque|sei|sette|otto|nove|dieci|dodici)\s+\w{4,}|"
    r"\b(?:album|alben|bunte|st[üu]cke|st[üu]cklein|pieces|pi[èe]ces|pezzi|piezas|pr[ée]ludes|preludes|balladen|ballades|impromptus|"
    r"mazurkas|nocturnes|nocturnos|[ée]tudes|etuden|waltzes|walzer|valses|polonaises|polonaisen|sonaten|sonatas|sonatinas|"
    r"consolations|sc[èe]nes|scenes|scenen|moments|lieder|songs|bagatellen|bagatelles|intermezzi|capriccios|rhapsodies|romanzen|"
    r"romances|[ée]cossaises|ecossaises|t[äa]nze|danses|dances|kinderscenen|waldscenen|tr[äa]ume|stucke)\b|"
    r"\b\d{1,3}\s+(?:\[\d+\]\s+)?[A-Za-zÀ-ÿ]{4,}", re.I)

# a credit, a URL, a licence or an engraver's mark printed on the page: no part of any heading (noise)
_CREDIT = re.compile(
    r"https?\s*:\s*//|\bwww\s*\.|\b[\w-]+\.(?:com|org|net|edu|info|eu|de|uk)\b|\bcourtesy\s+of\b|\bpublic\s+domain\b|"
    r"\b(?:imslp|petrucci|mutopia|musescore|sibelius\s+music|finale\s+music)\b|\bcreative\s+commons\b|\ball\s+rights\s+reserved\b|"
    r"[©Ⓒ]|\(c\)\s*(?:19|20)\d\d|\bcopyright\b|\bscanned\s+by\b|\btypeset\s+(?:by|with)\b|\bengraved\s+by\b|"
    r"\bplate\s+(?:no|nr)\b|\bverlags?nummer\b|\bprinted\s+in\b|\bmade\s+in\b|\bgedruckt\s+in\b|\bimprim[ée]\s+en\b", re.I)

# a dedication/editor line that ends like this takes the next line (the name)
_OPEN_END = re.compile(r"\b(?:by|von|par|di|de|and|und|et|e)\s*$", re.I)
# a dedication that ends on a salutation ("A Mademoiselle") whose name the OCR put in a second line ("F. Müller")
_OPEN_SALUT = re.compile(r"\b(?:mademoiselle|mlle|madame|mme|monsieur|herrn|frau|fr[äa]ulein|comtesse|contessa|gr[äa]fin|signor|signora|"
                         r"princesse|baronne)\.?\s*$", re.I)


# ---------------------------------------------------------------------------------------------------------------- lines
@dataclass
class Line:
    text: str
    box: list[float] | None = None
    conf: float | None = None
    page: int | None = None

    @property
    def height(self) -> float | None:
        return None if not self.box else float(self.box[3] - self.box[1])


def _as_lines(lines) -> list[Line]:
    out: list[Line] = []
    for ln in lines or []:
        if isinstance(ln, str):
            out.append(Line(_clean(ln)))
        elif isinstance(ln, Line):
            out.append(ln)
        else:
            box = ln.get("box")
            out.append(Line(_clean(ln.get("text", "")), list(box) if box else None, ln.get("conf"), ln.get("page")))
    return out


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", s or "")).strip()


def _union(lines: list[Line]) -> list[float] | None:
    boxes = [ln.box for ln in lines if ln.box]
    if not boxes:
        return None
    return [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]


def _strip_edges(s: str) -> str:
    s = re.sub(r"^[\s,.;:·•\-–—/]+|[\s,;:·•\-–—/]+$", "", s)
    for _ in range(3):  # parentheses and brackets that lost their partner
        s = s.strip()
        if s.startswith("(") and ")" not in s or s.startswith(")") or s.startswith("]") or s.startswith("[") and "]" not in s:
            s = s[1:]
        elif s.endswith(")") and "(" not in s or s.endswith("(") or s.endswith("[") or s.endswith("]") and "[" not in s:
            s = s[:-1]
        else:
            break
        s = re.sub(r"^[\s,.;:·•\-–—/]+|[\s,;:·•\-–—/]+$", "", s)
    return s


def _end_clean(s: str) -> str:
    """A value cut from inside a line loses a trailing ``.``/``,`` (the full stop of the sentence, not of "Op.")."""
    return re.sub(r"[\s,.;:·•]+$", "", s)


def _cut(text: str, span: tuple[int, int]) -> str:
    """The text of a span; a span that ends the line keeps its full stop ("Opus 68."), one inside the line loses it."""
    v = text[span[0]:span[1]]
    tail = text[span[1]:].strip()
    if tail == "":
        return v.strip()
    if tail == ".":
        return v.strip() + "."
    return _end_clean(v)


def _blank(s: str, a: int, b: int) -> str:
    return s[:a] + " " * (b - a) + s[b:]


# ---------------------------------------------------------------------------------------------------------------- composer
def _tok_clean(t: str) -> str:
    return _plain(re.sub(r"[^\w\-'’]", "", t.replace("*", "")))


def _find_composer(text: str) -> tuple[int, int] | None:
    """The span of a composer name in a line (forenames, surname, birth-death years), or ``None``."""
    toks = [(m.group(), m.start(), m.end()) for m in re.finditer(r"\S+", text)]
    for k, (tok, a, b) in enumerate(toks):
        if _tok_clean(tok) not in SURNAMES:
            continue
        j = k
        while j > 0:  # forenames, initials and particles before the surname
            pt = toks[j - 1][0]
            pc = _tok_clean(pt)
            if _INITIAL.match(pt) or pc in _FORENAMES or (pc in _PARTICLES and j - 1 > 0 and j - 2 >= 0):
                j -= 1
            else:
                break
        while j < k and _tok_clean(toks[j][0]) in _PARTICLES:  # a particle cannot open the name
            j += 1
        if _tok_clean(tok) in _NEEDS_FORENAME and j == k:
            continue
        if j > 0 and _tok_clean(toks[j - 1][0]) in _MENTION:  # "über ein Thema von Robert Schumann": a mention, not the composer
            continue
        a0 = toks[j][1]
        if text.rfind("[", 0, a0) > text.rfind("]", 0, a0):  # an arranger or a poet named in brackets
            continue
        b0 = b
        m = re.match(r"\s*\(\s*(?:1[4-9]|20)\d\d\s*[-–—]\s*(?:1[4-9]|20)?\d{2,4}\s*\)", text[b:])
        if m:
            b0 = b + m.end()
        # the rest of the line must be fields or short punctuation, not a sentence that merely names the composer
        rest = _blank(text, a0, b0)
        words = [w for w in re.findall(r"[A-Za-zÀ-ÿ]{3,}", rest) if _plain(w) not in ("opus", "nummer")]
        if len(words) > 3:
            continue
        return a0, b0
    m = re.match(r"^((?:[A-ZÀ-Ý]{1,2}\.\s*){1,3})([A-ZÀ-Ý][\w'’\-]{2,})$", text)
    if m and not _SECTION.match(text) and _plain(m.group(2)) not in ("no", "op"):
        initials = re.findall(r"[A-ZÀ-Ý]{1,2}", m.group(1))
        if not any(roman_to_int(i) for i in initials):  # "I. Ondine" is a numbered piece, not a composer
            return 0, len(text)
    return None


# ---------------------------------------------------------------------------------------------------------------- one line
@dataclass
class Rec:
    line: Line
    kind: str  # fields, lone, ded, heft, section, empty, text
    composer: str | None = None
    opus: str | None = None  # a printed opus (Op. N) with its same-line catalogue
    catalogue: str | None = None  # a catalogue number printed alone ("Köchel-Verz. 1")
    number: str | None = None
    key: str | None = None
    rest: str = ""  # what is left of the line: title text, a date...
    rest_kind: str = ""  # text, composed, year, tempo, ""
    extra: list[str] = field(default_factory=list)  # a second opus/catalogue in the line
    lead: str | None = None  # the item number printed before the title ("11." of "11. Menuett in A")
    has_fields: bool = False
    editor_open: bool = False
    salut_open: bool = False


def _fix_labels(t: str) -> str:
    """"0p.57" -> "Op.57", "Ne 9" -> "No. 9": the label of an opus or a number, read as one only in front of a digit."""
    return _NO_FIX.sub("No.", _OP_FIX.sub("Op", t))


_SECTION_LOOSE = re.compile(r"^[A-H]\s+(?:[A-ZÀ-ÝÄÖÜ][A-ZÀ-ÝÄÖÜ0-9,'’\-–—:()]{2,}\s+){1,}[A-ZÀ-ÝÄÖÜ0-9][A-ZÀ-ÝÄÖÜ0-9,'’\-–—:()]{2,}[\s\"”“°*º˚]*$")


def _section_loose(t: str) -> bool:
    """A section title whose full stop after the letter the OCR lost ("D STÜCKE AUS DEN JAHREN 1781-1791"): three or more capital words."""
    return bool(_SECTION_LOOSE.match(t)) and len(t.split()) >= 4 and not _tempo_direction(t[1:].lower())


def _tempo_direction(s: str) -> bool:
    """A tempo or expression direction in words ("Nicht sehr schnell.", "Im mässigen Tempo.", "Kurz und bestimmt."): every word of the
    line is a tempo or expression word (the vocabulary of the heading reader), so it is no title."""
    from aitu_backend.skeleton.assemble import _EXPR, _GERMAN_TEMPO
    from aitu_backend.skeleton.words import _TEMPO as _WT, tokens

    tk = tokens(s)
    forms = {"scherzo", "minuetto", "menuetto", "menuett", "rondo", "finale", "intermezzo", "trio", "coda", "tempo", "di", "alla", "marcia"}
    if any(w in forms for w in tk):  # a dance or a form is a title: "Menuett", "Scherzo.", "Tempo di Minuetto"
        return False
    function = {"in", "ein", "eine", "im", "der", "die", "das", "den", "dem", "und", "mit", "zu", "a", "e", "un", "una", "il", "la", "di", "da",
                "con", "ma", "non", "al", "alla", "del"}
    return len(tk) >= 1 and sum(len(w) for w in tk) >= 4 and any((w in _EXPR or w in _GERMAN_TEMPO) and w not in function for w in tk) \
        and all(w in _WT or w in _EXPR or w in _GERMAN_TEMPO for w in tk) \
        and not all(w in _GERMAN_TEMPO and w in ("ein", "eine", "der", "die", "das", "im", "in", "und", "mit", "zu") for w in tk)


def _rest_kind(s: str) -> str:
    if not s:
        return ""
    if _YEAR_ONLY.match(s) or _YEARS.match(s) or _PERIOD_DATE.match(s):
        return "year"
    if _COMPOSED.match(s):
        return "composed"
    if _MONTHS.search(s) and len(s.split()) <= 5:
        return "year"
    if _METRO.search(s) and len(s.split()) <= 6:
        return "tempo"
    if _TEMPO.match(s) and len(s.split()) <= 4:
        return "tempo"
    if _tempo_direction(s):
        return "tempo"
    return "text"


def _classify(line: Line) -> Rec:
    t = _fix_labels(line.text)
    if not t or _CREDIT.search(t):
        return Rec(line, "empty")
    if _DEDICATION.search(t) or _EDITOR.search(t):
        return Rec(line, "ded", editor_open=bool(_OPEN_END.search(t)), salut_open=bool(_OPEN_SALUT.search(t)))
    if _HEFT.match(t):
        return Rec(line, "heft")
    if _POSTH.match(t):
        return Rec(line, "ded")
    m = _LONE_PAIR.match(t)
    if m:  # "4. I": the running number and the first of the pieces of a set
        return Rec(line, "lone", number=m.group(1))
    if _INSTRUMENT.match(t):
        return Rec(line, "ded")
    m = _LONE.match(t)
    if m and (m.group(1).isdigit() or roman_to_int(m.group(1))):
        return Rec(line, "lone", number=t)
    if (_SECTION.match(t) or _section_loose(t)) and _find_composer(t) != (0, len(t)):  # "A. DIE ERSTEN STÜCKE", not "F. CHOPIN"
        return Rec(line, "section", rest=re.sub(r"[\s\"”“°*º˚]+$", "", t))
    rec = Rec(line, "fields")
    lead = _LEAD_TITLE.match(t)
    if lead and not _MONTHS.search(lead.group(2)) and not _PERIOD_DATE.match(lead.group(2).strip()) \
            and sum(c.isalpha() for c in lead.group(2)) >= 3:
        rec.lead, t = lead.group(1) + ".", lead.group(2).strip()
        rec.has_fields = True
    work = t
    comp = _find_composer(t)
    if comp:
        rec.composer = _end_clean(t[comp[0]:comp[1]])
        work = _blank(work, *comp)
    if _CATLINE.match(work) and not re.match(r"^\s*(?:D|S|L)\.?\s*\d", work, re.I):
        rec.catalogue = work.strip()
        rec.has_fields = True
        return rec
    res, spans = scan_heading(work, slash=False)
    sp = dict(spans)
    # an opus with its catalogue on the same line: "Opus 90 · D 899"
    if "opus" in sp and "catalogue" in sp:
        o, c = sp["opus"], sp["catalogue"]
        gap = work[o[1]:c[0]] if c[0] >= o[1] else None
        if gap is not None and re.fullmatch(r"[\s·•,;\-–—.]*", gap):
            sp["opus"] = (o[0], c[1])
            del sp["catalogue"]
    if "opus" in sp:
        rec.opus = _cut(work, sp["opus"])
        work = _blank(work, *sp["opus"])
        rec.has_fields = True
    if "catalogue" in sp:
        c = _cut(work, sp["catalogue"])
        if rec.opus is None:
            rec.catalogue = c
        else:
            rec.extra.append(c)
        work = _blank(work, *sp["catalogue"])
        rec.has_fields = True
    if "number" in sp:
        rec.number = _end_clean(work[sp["number"][0]:sp["number"][1]])
        work = _blank(work, *sp["number"])
        rec.has_fields = True
    if "key" in sp:
        rec.key = work[sp["key"][0]:sp["key"][1]].strip()
        rec.has_fields = True
        # a key stays in the title of a line that has no other field ("GALOP in A minor")
        others = bool(rec.opus or rec.catalogue or rec.number or rec.composer)
        if others:
            work = _blank(work, *sp["key"])
    changed = work != t or rec.lead is not None
    rest = _strip_edges(work) if changed else work.strip()
    if changed:
        rest = re.sub(r"\s+", " ", rest)
        rest = re.sub(r"^(?:in|en|dans|im|in der|pour|for|für)\s+|\s+(?:in|en|dans|im|pour|for|für)$", "", rest, flags=re.I)
        if rest.lower() in ("in", "en", "dans", "im", "in der", "pour", "for", "für"):
            rest = ""
        rest = _strip_edges(rest)
        rest = re.sub(r"\(\s*\)", "", rest).strip()
    mf = _FORM_NUMBER.match(rest.strip()) if rest and rec.number is None and not rec.lead else None
    if mf and (mf.group("num").isdigit() or roman_to_int(mf.group("num"))):
        # "SONATA XIV.": the numeral after a form word is the number of the piece, the form word is its title
        tail = rest.strip()[mf.end("word"):].strip()
        rec.number = tail
        rest = rest.strip()[:mf.end("word")].strip()
        rec.has_fields = True
    rec.rest = rest
    rec.rest_kind = _rest_kind(rest)
    if rec.lead is not None and rec.rest_kind == "tempo":
        rec.rest_kind = "text"  # "9. Adagio in G": a numbered piece is a title, whatever its first word says
    if rec.composer and not rec.has_fields and not rest:
        rec.has_fields = True
    if not rec.has_fields and rec.composer is None and not rest:
        rec.kind = "empty"
    return rec


# ---------------------------------------------------------------------------------------------------------------- analysis
@dataclass
class Analysis:
    """The reading of the lines above one work: the printed fields, their evidence and what the group needs."""

    printed: dict
    evidence: list[dict]
    recs: list[Rec]
    title_index: int | None
    group_style: str | None  # section, block, title, None
    group_lines: list[Line]
    opus_has_number: bool
    collective: bool
    number: str | None
    opus: str | None
    running: str | None = None  # the running number of the volume, when the piece also prints its own Roman number
    number_lead: bool = False  # the number is the list number before the title ("12. Drei Klavierstücke"), not a "No." of an opus

    def number_value(self) -> int | None:
        """The number that counts the pieces of a collection: the running number when there is one, else the number."""
        return _num_value(self.running or self.number)


def _num_value(s: str | None) -> int | None:
    if not s:
        return None
    m = re.search(r"\d+", s)
    if m:
        return int(m.group())
    m = re.search(r"[IVXLCivxlc]+", s)
    if m:
        return roman_to_int(m.group())
    return None


def _ev(field_: str, lines: list[Line], text: str | None = None) -> dict:
    confs = [ln.conf for ln in lines if ln.conf is not None]
    e = {"field": field_, "box": _union(lines), "text": text if text is not None else " / ".join(ln.text for ln in lines),
         "source": "ocr", "conf": round(min(confs), 4) if confs else None}
    pages = [ln.page for ln in lines if ln.page is not None]
    if pages:
        e["page"] = pages[0]
    return e


def analyze_heading(lines, min_conf: float = 0.3) -> Analysis:
    """Read the OCR lines above a start (reading order); see the module text. Lines with fewer than two letters or digits (a
    lone numeral is kept) or a confidence under ``min_conf`` are noise."""
    ls = [ln for ln in _as_lines(lines) if ln.text and (ln.conf is None or ln.conf >= min_conf)
          and (len(re.findall(r"\w", ln.text)) >= 2 or _LONE.match(ln.text) or re.fullmatch(r"(?:\*\s*){3,}", ln.text))]
    recs = [_classify(ln) for ln in ls]
    # a lone numeral above all the other text (a page number in the margin) or read with little confidence is not a piece number
    tops = [r.line.box[1] for r in recs if r.kind != "lone" and r.line.box]
    for r in recs:
        if r.kind == "lone" and r.line.box and tops and r.line.box[3] <= min(tops):
            r.kind = "empty"
        elif r.kind == "lone" and r.line.conf is not None and r.line.conf < 0.5:
            r.kind = "empty"
    for i, r in enumerate(recs[:-1]):  # "Erste Abtheilung. / Für Kleinere.": the second line goes with the first
        if r.kind == "heft" and recs[i + 1].kind == "fields" and re.match(r"^F[üu]r\s+\w+\.?$", recs[i + 1].line.text):
            recs[i + 1].kind = "heft"
    # an editor/dedication line that ends open ("Edited and fingered by") takes the next plain line (the name)
    for i, r in enumerate(recs[:-1]):
        nx = recs[i + 1]
        name_only = bool(nx.composer and not nx.rest and not nx.opus and not nx.number and not nx.catalogue and not nx.key)  # "F. Müller"
        if r.kind == "ded" and nx.kind == "fields" and ((r.editor_open and (not nx.has_fields or name_only)) or (r.salut_open and name_only)):
            a, b = r.line.box, recs[i + 1].line.box
            same_row = bool(a and b and abs(a[1] - b[1]) < 0.5 * max(a[3] - a[1], 1.0))  # the OCR cut one printed line in two
            r.line = Line(r.line.text + (" " if same_row else " / ") + recs[i + 1].line.text, _union([r.line, recs[i + 1].line]),
                          r.line.conf, r.line.page)
            recs[i + 1].kind = "empty"
            r.editor_open = False

    printed = {"title": None, "subtitle": None, "opus": None, "number": None, "key": None, "composer": None, "other": []}
    ev: list[dict] = []
    other: list[tuple[int, str, list[Line]]] = []

    def add_other(i: int, text: str, lns: list[Line]):
        other.append((i, text, lns))

    # opus: an explicit one first, else a catalogue number
    op_i = next((i for i, r in enumerate(recs) if r.opus), None)
    if op_i is not None:
        printed["opus"] = recs[op_i].opus
        ev.append(_ev("opus", [recs[op_i].line]))
    else:
        op_i = next((i for i, r in enumerate(recs) if r.catalogue), None)
        if op_i is not None:
            printed["opus"] = recs[op_i].catalogue
            ev.append(_ev("opus", [recs[op_i].line]))
    for i, r in enumerate(recs):  # second opuses and catalogue numbers go to other
        if i != op_i:
            for c in ([r.catalogue] if r.catalogue else []) + ([r.opus] if r.opus else []) + r.extra:
                add_other(i, c, [r.line])
        elif r.extra:
            for c in r.extra:
                add_other(i, c, [r.line])
    # number: one printed with its label first, else a lone numeral. Several lone numerals: the Roman one is the piece's own
    # number and a single Arabic one is the running number of the volume (other); several of one kind are bar numbers (noise)
    nu_i = next((i for i, r in enumerate(recs) if r.kind == "fields" and r.number), None)
    lone = [i for i, r in enumerate(recs) if r.kind == "lone"]
    roman = [i for i in lone if not re.match(r"^[\(\[]?\s*\d", recs[i].number)]
    leads = [i for i, r in enumerate(recs) if r.kind == "fields" and r.lead and not r.number]  # "11. Menuett in A": an item number
    arab = [i for i in lone if i not in roman] + leads

    def numtxt(i: int) -> str:
        return recs[i].number or recs[i].lead

    if nu_i is not None:
        printed["number"] = recs[nu_i].number
        ev.append(_ev("number", [recs[nu_i].line]))
        for i in (roman + arab if len(arab) <= 1 else roman):
            add_other(i, numtxt(i), [recs[i].line])
    else:
        pick = roman[0] if roman else (arab[0] if len(arab) == 1 else None)
        if pick is not None:
            nu_i = pick
            printed["number"] = numtxt(pick)
            ev.append(_ev("number", [recs[pick].line]))
            rest_ = [i for i in lone + leads if i != pick]
            for i in (rest_ if len([j for j in rest_ if j in arab]) <= 1 else [j for j in rest_ if j in roman]):
                add_other(i, numtxt(i), [recs[i].line])
    # key, composer
    ke_i = next((i for i, r in enumerate(recs) if r.key), None)
    if ke_i is not None:
        printed["key"] = recs[ke_i].key
        ev.append(_ev("key", [recs[ke_i].line], recs[ke_i].line.text))
    co_i = next((i for i, r in enumerate(recs) if r.composer), None)
    if co_i is not None:
        printed["composer"] = recs[co_i].composer
        ev.append(_ev("composer", [recs[co_i].line]))

    # the title region: text lines (and compound lines' leftovers), tempo lines as a fallback
    cand = [(i, r) for i, r in enumerate(recs)
            if r.kind == "fields" and r.rest and r.rest_kind == "text" and (re.search(r"[^\W\d_]{2}", r.rest) or "*" in r.rest)]
    last_fixed = [i for i, r in enumerate(recs)
                  if (r.kind == "fields" and ((r.opus and not r.number) or (r.catalogue and not r.opus and not r.number)
                                               or r.rest_kind == "composed"))]
    block_end = None
    for i in sorted(last_fixed, reverse=True):
        if any(c[0] > i for c in cand):
            # a collection block: two lines of text above the opus (title + subtitle) or a "composed" line, then the piece title
            before = [c for c in cand if c[0] < i]
            composed = any(recs[k].rest_kind == "composed" for k in last_fixed if k <= i)
            if len(before) >= 2 or (before and composed):
                block_end = i
            break
    region = [c for c in cand if block_end is None or c[0] > block_end]
    title_i = None
    if region:
        hs = [c[1].line.height for c in region]
        if all(h is not None for h in hs):
            best = max(range(len(region)), key=lambda k: (hs[k], -k))
        else:
            best = 0
        title_i = region[best][0]
    else:
        # a tempo word is the title only when the heading holds something else and the word is not its last line (the last
        # line is the tempo of the first staff)
        tempo = [i for i, r in enumerate(recs) if r.kind == "fields" and r.rest and r.rest_kind == "tempo"]
        # the tempo line at the first staff is printed under the composer, the opus and the title lines: a tempo word is a title only
        # when no line of fields (a composer, an opus, a number, a text) comes before it ("Allegro / Komponiert 1764 / Köchel-Verz. 15 q")
        tempo = [i for i in tempo if not _tempo_direction(recs[i].rest)]  # "Nicht schnell." is a direction, never a title
        tempo = [i for i in tempo if not any(r.kind == "fields" and (r.composer or r.opus or r.catalogue or r.number or r.lead
                                                                      or (r.rest and r.rest_kind != "tempo"))
                                             for r in recs[:i])]
        others = [i for i, r in enumerate(recs) if r.kind in ("fields", "lone", "ded") and i not in tempo]
        last_text = max((i for i, r in enumerate(recs) if r.kind in ("fields", "ded", "heft", "section")), default=-1)
        if tempo and others and tempo[0] != last_text:
            title_i = tempo[0]
        elif tempo and len(recs) == 1 and recs[tempo[0]].rest.isupper():  # LARGO, CANTABILE: an upper-case word alone is a title
            title_i = tempo[0]
    title_lines: list[int] = []
    if title_i is not None:
        title_lines = [title_i]
        text = recs[title_i].rest
        while _open_quote(text):  # a title quoted over two lines: „Weinlesezeit– / Fröhliche Zeit!“
            nxt = next((i for i in range(title_lines[-1] + 1, len(recs))
                        if recs[i].kind == "fields" and recs[i].rest and recs[i].rest_kind == "text"), None)
            if nxt is None or nxt - title_lines[-1] > 1:
                break
            title_lines.append(nxt)
            text += " / " + recs[nxt].rest
        printed["title"] = text
        ev.append(_ev("title", [recs[i].line for i in title_lines], text))
    sub: list[Line] = []
    sub_text: list[str] = []
    for i, r in enumerate(recs):
        if r.kind == "empty" or i in title_lines:
            continue
        if r.kind == "ded":
            add_other(i, r.line.text, [r.line])
        elif r.kind == "heft":
            add_other(i, r.line.text, [r.line])
        elif r.kind == "section":
            pass  # a section title belongs to the group
        elif r.kind == "lone":
            pass  # handled with the number
        elif r.kind == "fields" and r.rest:
            if r.rest_kind == "tempo":
                continue
            if r.rest_kind == "year":
                add_other(i, r.rest, [r.line])
            elif (title_i is not None and i > title_i and r.rest_kind in ("text", "composed")
                  and not (r.rest_kind == "composed" and op_i is not None and i > op_i)):
                sub.append(r.line)
                sub_text.append(r.rest)
            else:  # before the title: the collection's lines, a date, ...
                add_other(i, r.rest, [r.line])
    if sub:
        printed["subtitle"] = " / ".join(sub_text)
        ev.append(_ev("subtitle", sub, printed["subtitle"]))
    other.sort(key=lambda x: x[0])
    printed["other"] = [o[1] for o in other]
    for _, text, lns in other:
        ev.append(_ev("other", lns, text))

    # what the group needs
    sections = [r for r in recs if r.kind == "section"]
    group_style: str | None = None
    glines: list[Line] = []
    if sections:
        group_style, glines = "section", [Line(r.rest, r.line.box, r.line.conf, r.line.page) for r in sections]
    elif title_i is not None:
        if block_end is not None and title_i > block_end:
            group_style = "block"
            end = block_end
            for i, r in enumerate(recs):
                if r.kind == "ded" and i <= end and _INSTRUMENT.match(_fix_labels(r.line.text)):
                    glines.append(Line(r.line.text, r.line.box, r.line.conf, r.line.page))
                    continue
                if i > end or r.kind in ("ded", "heft", "lone", "empty", "section"):
                    continue
                if r.kind == "fields" and r.composer and not r.rest and not r.opus:
                    continue
                if r.kind == "fields" and (r.opus or r.catalogue) and r.number:
                    continue
                if r.kind == "fields" and r.rest_kind == "tempo":
                    continue
                if r.kind == "fields" and (r.rest or r.opus or r.catalogue):
                    glines.append(_group_line(r))
        else:
            group_style = "title"
            for i, r in enumerate(recs):
                if i == title_i:
                    glines.append(Line(r.rest, r.line.box, r.line.conf, r.line.page))
                elif r.kind == "fields" and i > title_i and r.rest_kind == "composed":
                    glines.append(Line(r.rest, r.line.box, r.line.conf, r.line.page))
                elif r.kind == "fields" and (r.opus or r.catalogue) and not r.number and not r.composer and i > title_i:
                    glines.append(_opus_line(r))  # the opus line of the heading, not the line of a piece ("S. Rachmaninoff, Op. 23, № 1")
                elif r.kind == "ded" and i > title_i and _INSTRUMENT.match(_fix_labels(r.line.text)):
                    glines.append(Line(r.line.text, r.line.box, r.line.conf, r.line.page))  # "pour Piano": a line of the title block
                elif r.kind == "fields" and r.rest_kind == "composed" and i < title_i:
                    pass
    opus_has_number = bool(op_i is not None and recs[op_i].number)
    collective = bool(any(_COLLECTIVE.search(ln.text) for ln in glines) or sections)
    running = None
    if printed["number"] and not printed["number"].strip("([ ").startswith(tuple("0123456789")) and len(arab) == 1:
        running = numtxt(arab[0])
    return Analysis(printed, ev, recs, title_i, group_style, glines, opus_has_number, collective, printed["number"], printed["opus"],
                    running, nu_i is not None and nu_i in leads)


def _open_quote(s: str) -> bool:
    return len(re.findall(r"[„«‚]", s)) > len(re.findall(r"[“”»’‘]", s)) and not re.search(r"[“»]\s*[.,;!?]*$", s)


def _opus_line(r: Rec) -> Line:
    """The opus line of a collection heading as printed: the opus with the catalogue number beside it ("Opus 90 · D 899")."""
    # "Opus 90 · D 899": the dot between the opus and the catalogue number is read as a hyphen, a full stop or a comma
    sep = r"(?<=\d)\s*[-–—.,;•]\s*(?=(?:D|K|KV|BWV|WoO|Hob|S|L)\b)"
    if r.opus and r.extra and not r.composer and not r.rest:
        return Line(re.sub(sep, " · ", _strip_edges(_fix_labels(r.line.text))), r.line.box, r.line.conf, r.line.page)
    return Line(re.sub(sep, " · ", r.opus or r.catalogue), r.line.box, r.line.conf, r.line.page)


def _group_line(r: Rec) -> Line:
    if r.rest:
        return Line(r.rest, r.line.box, r.line.conf, r.line.page)
    if r.opus or r.catalogue:
        return _opus_line(r)
    return Line(r.line.text, r.line.box, r.line.conf, r.line.page)


def printed_fields(lines) -> tuple[dict, list[dict]]:
    """``(printed, evidence)`` for the OCR lines above a work start (see the module text)."""
    a = analyze_heading(lines)
    return a.printed, a.evidence


# ---------------------------------------------------------------------------------------------------------------- group
def _opus_digits(op: str | None) -> str | None:
    if not op:
        return None
    if re.match(r"\s*(?:k[öo]chel|kv|k\.|bwv|hob|woo|anh|hess|rv|d\b|d\.|s\.|l\.)", op, re.I):
        return None  # a catalogue number belongs to one piece: it never tells the collection
    m = re.search(r"\d+[a-c]?", op)
    return m.group() if m else None


def group_of(analyses) -> list[dict]:
    """The group of each work of a book, in order: ``[{"group": str | None, "evidence": [...], "head": bool}, ...]``.

    ``analyses``: ``Analysis`` objects (or line lists, analysed here). The collection heading is read at the first work of a
    collection (its own title lines, section title or the block of lines above the piece title) and carried to the works that
    follow: a work whose number is the previous number + 1 (same opus when both print one), with no heading of its own of the
    kind "section title" or "title block". A collection starts at a work whose next work continues it and that has a collective
    title (a count, a plural genre, "Album", "Stücke", ...) or a section title or the number 1."""
    an = [a if isinstance(a, Analysis) else analyze_heading(a) for a in analyses]
    n = len(an)

    def continues(i: int, j: int, head_opus: str | None = None) -> bool:  # work j continues the collection of work i (adjacent)
        a, b = an[i], an[j]
        if a.number_lead or b.number_lead:
            return False  # "12. Title / D 459": the running number of a list of pieces, not the numbering of a collection
        va, vb = a.number_value(), b.number_value()
        if va is None or vb is None or vb != va + 1:
            return False
        if b.group_style in ("section", "block"):
            return False
        oa, ob = _opus_digits(a.opus) or head_opus, _opus_digits(b.opus)
        if oa and ob and oa != ob:
            return False
        return True

    out: list[dict] = [{"group": None, "evidence": [], "head": False} for _ in range(n)]
    cur: dict | None = None
    cur_prev = -1
    for i in range(n):
        a = an[i]
        if cur is not None and cur.get("section") and cur_prev == i - 1 and a.group_style != "section":
            # a section title ("B. DAS LONDONER SKIZZENBUCH") holds every work after it up to the next section title
            out[i] = {"group": cur["group"], "evidence": cur["evidence"], "head": False}
            cur_prev = i
            continue
        if cur is not None and cur_prev == i - 1 and continues(i - 1, i, cur["opus"]):
            out[i] = {"group": cur["group"], "evidence": cur["evidence"], "head": False}
            cur_prev = i
            continue
        cur = None
        nxt = continues(i, i + 1) if i + 1 < n else False
        is_head = bool(a.group_lines) and (a.group_style == "section" or (nxt and a.collective))
        if is_head and a.group_style == "section":
            is_head = True
        if is_head:
            text = " / ".join(ln.text for ln in a.group_lines)
            ev = [_ev("group", [ln]) for ln in a.group_lines]
            cur = {"group": text, "evidence": ev, "opus": _opus_digits(a.opus), "section": a.group_style == "section"}
            cur_prev = i
            out[i] = {"group": text, "evidence": ev, "head": True}
    return out


# ---------------------------------------------------------------------------------------------------------------- derived
def _get(obj, key):
    if obj is None:
        return None
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


def _pretty_composer(s: str) -> str:
    s = s.replace("_", " ").strip()
    return s.title() if s.islower() else s


def derived_fields(work, file_hint, folder) -> tuple[dict, bool]:
    """``(derived, review)`` for a work.

    ``work``: a ``Work`` or a dict with ``printed`` (title, opus, number, composer) and ``group``. ``file_hint``: a ``FileHint``
    or its dict (stem, genre, opus, number, one_work) or ``None``. ``folder``: the corpus folder of the PDF, a path relative to the
    library ("Chopin/nocturnes") or only the composer folder ("Chopin").

    ``derived`` holds ``composer`` (+ ``composer_source``: ``folder``, or ``printed`` when there is no folder) and ``genre`` (a
    folder name of ``GENRE_FOLDERS``, or ``other``) with ``genre_source`` (``title``, ``group``, ``filename``, ``folder``, or
    ``none``) and ``genre_text`` (the text it was read from). ``review`` is True when a printed opus or number disagrees with the
    file name (the opus whenever the file name has one, the number when the name names one work)."""
    printed = _get(work, "printed")
    group = _get(work, "group")
    d: dict = {}
    parts = [p for p in re.split(r"[\\/]+", str(folder or "")) if p and p not in (".", "..")]
    if parts:
        d["composer"], d["composer_source"] = _pretty_composer(parts[0]), "folder"
    elif _get(printed, "composer"):
        d["composer"], d["composer_source"] = _get(printed, "composer"), "printed"
    stem = _get(file_hint, "stem") or ""
    hint_genre = _get(file_hint, "genre") or ""
    sources = [("title", _get(printed, "title")), ("group", group),
               ("filename", f"{hint_genre} {stem}".strip() if _stem_is_one_genre(stem, hint_genre) else None),
               ("folder", " ".join(parts[1:]) if len(parts) > 1 else None)]
    d["genre"], d["genre_source"], d["genre_text"] = OTHER_GENRE, "none", None
    for src, text in sources:
        g = genre_of(text)
        if g:
            d["genre"], d["genre_source"], d["genre_text"] = g, src, text
            break
    review = False
    p_op, h_op = _opus_digits(_get(printed, "opus")), _get(file_hint, "opus")
    if p_op and h_op:
        review = _digits_key(p_op) != _digits_key(str(h_op))
    if not review and _get(file_hint, "one_work") and _get(file_hint, "number") and _get(printed, "number"):
        pv, hv = _num_value(_get(printed, "number")), _num_value(str(_get(file_hint, "number")))
        review = pv is not None and hv is not None and pv != hv
    return d, review


_STEM_NOISE = {"archive", "complete", "works", "work", "piano", "op", "no", "nr", "bis", "ter", "version", "edition", "edit", "and",
               "the", "for", "solo", "urtext", "full", "score", "pdf", "free", "sheet", "music", "all", "vol", "volume", "book"}


def _stem_is_one_genre(stem: str, hint_genre: str = "") -> bool:
    """A file name tells the genre of its works only when every word of it is a genre word, an id or noise: "nocturne_op9_no2"
    and "preludes" do; "impromptus_moments_musicals" and "works_1" do not (the first word would be taken for the whole volume)."""
    words = [w for w in re.split(r"[^a-zà-ÿ]+", (stem or "").lower()) if len(w) >= 3]
    genres = {genre_of(w) for w in words if genre_of(w)}
    rest = [w for w in words if not genre_of(w) and w not in _STEM_NOISE and w not in SURNAMES]
    return len(genres) >= 1 and not rest


def _digits_key(s: str) -> str:
    m = re.search(r"\d+", s)
    return (str(int(m.group())) + re.sub(r"^\d+", "", s.strip().lower())[:1]) if m else s.lower()
