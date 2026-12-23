"""Rule-based signal (spec 4.1).

Each matched rule adds points (config.RULE_POINTS); the total is capped at 100.
The signal always produces a score (0 when nothing matches).

Negation guards: scam postings and legitimate ones both say things like
"no registration fee". A phrase that is negated in its own clause ("we do not
charge any registration fee") does NOT count as a match. A negated phrase is
never evidence of safety by itself; that is left to the other signals. A
positive match elsewhere in the text still fires (e.g. "never any fees" in one
sentence and "registration fee of Rs 500" in another).

Pure: stdlib only, no network.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable, List, Optional, Tuple

from .. import config as cfg
from ..domains import email_domain, host_of, registrable_domain
from ..models import JobPosting, Reason, SignalResult
from ..patterns import NO_EXPERIENCE_RE as _NO_EXP_RE
from ..patterns import clean as _clean
from ..patterns import norm as _norm
from extraction.institution_directory import matches_institution_contact

SIGNAL_NAME = "rules"

# --------------------------------------------------------------------------
# Text preparation
# --------------------------------------------------------------------------

_EMAIL_RE = re.compile(r"[a-z0-9][a-z0-9._%+\-]*@[a-z0-9\-]+(?:\.[a-z0-9\-]+)*\.[a-z]{2,}", re.I)


@dataclass(frozen=True)
class _Ctx:
    posting: JobPosting
    raw: str  # cleaned title + description, original case
    text: str  # normalized title + description + contact fields
    emails: Tuple[str, ...]  # lowercase, contact_email first


def _build_ctx(p: JobPosting) -> _Ctx:
    contact_bits = [p.contact_email or ""] + [str(x) for x in p.contact_links]
    raw = _clean(p.title) + "\n" + _clean(p.description)
    text = _norm("\n".join([p.title, p.description] + contact_bits))
    emails: List[str] = []
    if p.contact_email and "@" in p.contact_email:
        emails.append(_clean(p.contact_email).strip().lower())
    for m in _EMAIL_RE.finditer(_clean("\n".join([p.title, p.description] + contact_bits))):
        e = m.group(0).lower()
        if e not in emails:
            emails.append(e)
    return _Ctx(posting=p, raw=raw, text=text, emails=tuple(emails))


# --------------------------------------------------------------------------
# Negation guard
# --------------------------------------------------------------------------

# A negation only reaches forward inside one clause.
_HARD = re.compile(r"[.!?;:\n]|\b(?:but|however|except|although|though|yet)\b")
_NEG = re.compile(
    r"\b(?:no|never|not|without|zero|nil|neither|nor|none|cannot)\b|n't\b|\bfree\s+of\b"
)
# Words allowed between a negation and a fee term when a comma is involved:
# "no registration, training or security fees".
_LIST_FILLER = frozenset(
    """registration registeration joining processing training security application admission
    activation verification onboarding interview kit uniform laptop id card courier refundable
    upfront up front advance start startup set setup and or any a an the of for hidden other
    such kind type fee fees charge charges deposit deposits""".split()
)
_NEG_WINDOW = 60
_NEG_MAX_TOKENS = 6


# Assurance phrases: "does not require candidates to pay ...", "will never ask you to share ...".
# The token-distance check above misses these when the sentence is long, so a negated
# charging/contacting verb earlier in the same clause also counts as a negation.
_ASSURE_VERBS = (
    r"(?:ask(?:s|ing)?|requir(?:e|es|ing)|request(?:s|ing)?|charg(?:e|es|ing)|collect(?:s|ing)?"
    r"|demand(?:s|ing)?|tak(?:e|es|ing)|accept(?:s|ing)?|seek(?:s|ing)?|levy|levies"
    r"|impos(?:e|es|ing)|involv(?:e|es|ing)|contact(?:s|ing)?|messag(?:e|es|ing)|call(?:s|ing)?"
    r"|guarantee(?:s|ing)?|promis(?:e|es|ing)|shar(?:e|es|ing)|disclos(?:e|es|ing)"
    r"|provid(?:e|es|ing)|send(?:s|ing)?)"
)
_ASSURANCE_RE = re.compile(
    r"(?:\bnot|\bnever|n't)\s+(?!(?:hesitate|forget|fail|wait|delay|miss|worry|ignore)\b)"
    r"(?:\w+\s+){0,2}?" + _ASSURE_VERBS + r"\b"
    r"|(?:\bnot|\bnever|n't)\s+(?:be\s+)?(?:asked|required|charged|expected|requested)\b"
)
_ASSURE_WINDOW = 160
# A new positive demand ("... and require a registration fee") starts a new clause.
_POSITIVE_AND = re.compile(r"\band\s+(?:also\s+)?(?:requir|ask|charg|collect|demand)\w*")
_CLAUSE_CUT = re.compile(
    r"[.!?;:\n,]|\b(?:but|however|except|although|though|yet)\b"
    r"|\band\s+(?:also\s+)?(?:requir|ask|charg|collect|demand)\w*"
)


def _is_negated_near(text: str, start: int) -> bool:
    window = text[max(0, start - _NEG_WINDOW):start]
    last = None
    for last in _HARD.finditer(window):
        pass
    if last is not None:
        window = window[last.end():]
    pos = list(_POSITIVE_AND.finditer(window))
    if pos:
        window = window[pos[-1].end():]
    negs = list(_NEG.finditer(window))
    if not negs:
        return False
    between = window[negs[-1].end():]
    tokens = re.findall(r"[a-z']+", between)
    if len(tokens) > _NEG_MAX_TOKENS:
        return False
    if "," not in between:
        return True
    return all(t in _LIST_FILLER for t in tokens)


def _assured_before(text: str, start: int) -> bool:
    window = text[max(0, start - _ASSURE_WINDOW):start]
    last = None
    for last in _CLAUSE_CUT.finditer(window):
        pass
    if last is not None:
        window = window[last.end():]
    return bool(_ASSURANCE_RE.search(window))


def _is_negated_before(text: str, start: int) -> bool:
    return _is_negated_near(text, start) or _assured_before(text, start)


def _first_unnegated(
    pattern: "re.Pattern[str]", text: str, *, after_neg: Optional["re.Pattern[str]"] = None
) -> "Optional[re.Match[str]]":
    for m in pattern.finditer(text):
        if _is_negated_before(text, m.start()):
            continue
        if after_neg is not None and after_neg.match(text[m.end(): m.end() + 40]):
            continue
        return m
    return None


def _has_unnegated(
    pattern: "re.Pattern[str]", text: str, *, after_neg: Optional["re.Pattern[str]"] = None
) -> bool:
    return _first_unnegated(pattern, text, after_neg=after_neg) is not None


# --------------------------------------------------------------------------
# UPFRONT_FEE
# --------------------------------------------------------------------------

_FEE_PREFIX = (
    r"(?:registration|registeration|joining|processing|training|security|application|admission|"
    r"activation|verification|onboarding|interview|kit|uniform|laptop|id[\s-]?card|courier|"
    r"refundable|up[\s-]?front|start[\s-]?up|set[\s-]?up)"
)
# "advance deposit ledger" and similar accounting terms are not candidate fees.
_FEE_NOUN = r"(?:fees?|charges?|deposits?|payments?|amount|costs?)(?!\s+(?:ledgers?|accounts?|accounting|reports?|reconciliations?))"
_FEE_RE = re.compile(
    "|".join(
        [
            rf"\b{_FEE_PREFIX}[\s-]+{_FEE_NOUN}\b",
            r"\badvance[\s-]+(?:fees?|deposits?|charges?)\b(?!\s+(?:ledgers?|accounts?|accounting|reports?|reconciliations?))",
            r"\bpay(?:ing)?\s+to\s+(?:apply|join|work|get|start)\b",
            r"\bpay(?:ing)?\s+(?:an?\s+|the\s+|some\s+)?(?:small\s+|nominal\s+|one[\s-]time\s+)?"
            r"(?:fees?|deposits?|amount|money|charges?)\b",
            r"\b(?:pay|paying|deposit|transfer|send)\s+(?:rs\.?|₹|inr)\s*\d",
            r"\b(?:fees?|charges?|deposit)\s*(?:of|is|are|:)\s*(?:rs\.?|₹|inr|usd|\$)\s*\d",
        ]
    )
)
_FEE_AFTER_NEG = re.compile(
    r"[\s:=\-]{0,3}(?:is\s+|are\s+|will\s+be\s+)?"
    r"(?:not\s+(?:required|needed|applicable|charged|payable|taken|collected|necessary)"
    r"|nil\b|zero\b|free\b|waived\b|0\b|rs\.?\s*0\b)"
)


def _upfront_fee_match(c: _Ctx) -> "Optional[re.Match[str]]":
    return _first_unnegated(_FEE_RE, c.text, after_neg=_FEE_AFTER_NEG)


def _upfront_fee(c: _Ctx) -> bool:
    return _upfront_fee_match(c) is not None


def _snippet(text: str, m: "re.Match[str]", pad: int = 40, cap: int = 120) -> str:
    """The match with a little context either side, whitespace collapsed, capped."""
    return re.sub(r"\s+", " ", text[max(0, m.start() - pad): m.end() + pad]).strip()[:cap]


def _upfront_fee_evidence(c: _Ctx) -> str:
    m = _upfront_fee_match(c)
    return _snippet(c.text, m) if m else ""


# --------------------------------------------------------------------------
# OFF_PLATFORM_CHAT
# --------------------------------------------------------------------------

_CHAT_RE = re.compile(
    r"\b(?:telegram|whatsapp|whats\s?app|wa\.me|t\.me|tg\s+(?:link|id|group|channel)|signal\s+app)\b"
)


def _off_platform_chat(c: _Ctx) -> bool:
    return _has_unnegated(_CHAT_RE, c.text)


# --------------------------------------------------------------------------
# Company / email rules
# --------------------------------------------------------------------------

_CORPORATE_CUES = re.compile(
    r"\b(?:pvt|ltd|llp|limited|inc|corp|mnc|bpo|private\s+limited|our\s+company)\b"
)


def _claims_company(c: _Ctx) -> bool:
    name = (c.posting.company_name or "").strip()
    return bool(name) or bool(_CORPORATE_CUES.search(c.text))


def _free_email_domain(c: _Ctx) -> bool:
    if not c.emails or not _claims_company(c):
        return False
    return any(email_domain(e) in cfg.FREE_EMAIL_DOMAINS for e in c.emails)


def _email_domain_mismatch(c: _Ctx) -> bool:
    site = registrable_domain(host_of(c.posting.company_website))
    if not site or not c.emails:
        return False
    domains = [registrable_domain(email_domain(e)) for e in c.emails]
    domains = [d for d in domains if d]
    if not domains:
        return False
    # Fires when no contact email belongs to the company's own domain.
    # A free-mail address with a company website therefore counts as a mismatch
    # as well as FREE_EMAIL_DOMAIN (decision P5: both counted, per spec).
    if site in domains:
        return False
    return not all(matches_institution_contact(
        c.posting.company_name or "", c.posting.company_website or "", domain
    ) for domain in domains)


_GENERIC_COMPANY_EXACT = frozenset(
    {
        "mnc", "confidential", "n/a", "na", "none", "null", "unknown", "unknown entity",
        "unspecified", "not specified", "not disclosed", "undisclosed", "hidden",
        "company", "private company", "a company", "-", "--",
    }
)
_GENERIC_COMPANY_RE = re.compile(
    r"^(?:an?\s+|the\s+)?(?:leading|reputed|renowned|well[\s-]?known|top|premier|reputable|"
    r"established|multinational|large|reputed)\s+(?:[a-z]+\s+){0,2}"
    r"(?:mnc|company|firm|organi[sz]ation|corporation|group|co|business|brand|bpo|startup)$"
)


def _missing_company(c: _Ctx) -> bool:
    raw = (c.posting.company_name or "").strip()
    if not raw:
        return True
    name = re.sub(r"[\s_]+", " ", _norm(raw)).strip(" .,:;-")
    if not name or name in _GENERIC_COMPANY_EXACT:
        return True
    return bool(_GENERIC_COMPANY_RE.match(name))


# --------------------------------------------------------------------------
# Urgency, guarantees, shorteners
# --------------------------------------------------------------------------

_URGENCY_RE = re.compile(
    r"\bapply\s+(?:immediately|asap)\b"
    r"|\blimited\s+(?:seats?|vacanc(?:y|ies)|positions?|slots?|openings?)\b"
    r"|\burgent(?:ly)?\s+(?:hiring|joining|joiners?|requirements?|openings?|vacanc(?:y|ies)|need|required|recruitment)\b"
    r"|\btoday\s+only\b"
    r"|\blast\s+(?:few\s+)?(?:seats?|slots?)\b"
    r"|\bhurry\b"
)


def _urgency(c: _Ctx) -> bool:
    return _has_unnegated(_URGENCY_RE, c.text)


_GUARANTEE_RE = re.compile(
    r"\b100\s*%\s*(?:placement|job|guarantee\w*|assured|selection)"
    r"|\bguarantee(?:d)?\s+(?:job|placement|selection|salary|income|interview|offer|employment)\b"
    r"|\b(?:job|placement)\s+guarantee\b"
    r"|\bdirect\s+joining\b"
    r"|\bassured\s+(?:job|placement|salary|income|selection)\b"
)


def _guaranteed_job(c: _Ctx) -> bool:
    return _has_unnegated(_GUARANTEE_RE, c.text)


_SHORTENER_ALT = "|".join(re.escape(d) for d in sorted(cfg.URL_SHORTENER_DOMAINS))
_SHORTENER_TEXT_RE = re.compile(rf"(?<![\w.\-])(?:{_SHORTENER_ALT})(?=[/\s?#\"'<>)\]]|$)")


def _shortened_links(c: _Ctx) -> bool:
    for link in c.posting.contact_links:
        host = host_of(str(link))
        if host in cfg.URL_SHORTENER_DOMAINS:
            return True
    return bool(_SHORTENER_TEXT_RE.search(c.text))


# --------------------------------------------------------------------------
# NO_EXPERIENCE_HIGH_PAY
# --------------------------------------------------------------------------

_PAY_TEXT_RE = re.compile(
    r"(?:₹|\brs\.?|\binr\b|\brupees?\b)\s*(\d[\d,]*(?:\.\d+)?)\s*(k|lakhs?|lacs?)?\s*"
    r"(?:/|per\s+|a\s+|each\s+|every\s+)?\s*"
    r"(day|daily|week|weekly|month|monthly|hour|hourly|hr|year|yearly|annum)\b"
)
_LPA_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*(?:lpa|lakhs?\s+per\s+annum)\b")
_TEXT_PERIOD_TO_MONTH = {
    "day": 26.0, "daily": 26.0, "week": 4.33, "weekly": 4.33, "month": 1.0, "monthly": 1.0,
    "hour": 160.0, "hourly": 160.0, "hr": 160.0, "year": 1 / 12, "yearly": 1 / 12, "annum": 1 / 12,
}


def _field_monthly_inr(p: JobPosting) -> Optional[float]:
    cur = (p.salary_currency or "INR").strip().upper()
    if cur not in ("INR", "RS", "₹"):
        return None
    mult = cfg.PERIODS_PER_MONTH.get(p.salary_period or "")
    if mult is None:
        return None
    vals = [
        v for v in (p.salary_min, p.salary_max)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0
    ]
    return max(vals) * mult if vals else None


def _text_monthly_inr(text: str) -> Optional[float]:
    best: Optional[float] = None
    for m in _PAY_TEXT_RE.finditer(text):
        try:
            amount = float(m.group(1).replace(",", ""))
        except ValueError:
            continue
        unit = m.group(2) or ""
        if unit == "k":
            amount *= 1_000
        elif unit:
            amount *= 100_000
        monthly = amount * _TEXT_PERIOD_TO_MONTH[m.group(3)]
        best = monthly if best is None else max(best, monthly)
    for m in _LPA_RE.finditer(text):
        monthly = float(m.group(1)) * 100_000 / 12
        best = monthly if best is None else max(best, monthly)
    return best


def _no_experience_high_pay(c: _Ctx) -> bool:
    if not _NO_EXP_RE.search(c.text):
        return False
    candidates = [v for v in (_field_monthly_inr(c.posting), _text_monthly_inr(c.text)) if v is not None]
    return bool(candidates) and max(candidates) >= cfg.HIGH_PAY_NO_EXPERIENCE_MONTHLY_INR


# --------------------------------------------------------------------------
# VAGUE_DUTIES
# --------------------------------------------------------------------------

_DUTY_CUES = re.compile(
    r"\b(?:responsibilit(?:y|ies)|duties|duty|you\s+will|will\s+be\s+(?:responsible|required)"
    r"|your\s+(?:job|role|task)|role\s+(?:involves|includes)|job\s+(?:description|role)"
    r"|key\s+tasks?|day[\s-]to[\s-]day|what\s+you(?:'ll|\s+will)\s+do"
    r"|work\s+includes?|activities\s+include|focus(?:es)?\s+on)\b"
)
_DUTY_ACTION = re.compile(
    r"\b(?:build|create|design|develop|deliver|implement|maintain|improve|automate|test|"
    r"review|analyze|analyse|support|operate|manage|troubleshoot|debug|coordinate|collaborate|"
    r"lead|own|prepare|reconcile|monitor|deploy|migrate|investigate|write|integrate)\w*\b",
    re.IGNORECASE,
)


def _vague_duties(c: _Ctx) -> bool:
    desc = _norm(c.posting.description)
    words = re.findall(r"\w+", desc)
    actions = {word.casefold() for word in _DUTY_ACTION.findall(desc)}
    # Faculty advertisements often enumerate disciplines and eligibility
    # standards instead of listing daily duties.
    academic_ranks = re.findall(r"\b(?:assistant professor|associate professor|professors?|lecturers?)\b", desc)
    if (len(words) >= 25 and academic_ranks
            and re.search(r"\b(?:ugc|aicte|academic|teaching|faculty)\b", desc)
            and re.search(r"\b(?:qualification|eligibility|research|degree|department|faculty)\b", desc)):
        return False
    if len(words) >= 15 and _DUTY_CUES.search(desc) and len(actions) >= 2:
        return False
    if len(words) >= cfg.VAGUE_MIN_WORDS and len(actions) >= 3:
        return False
    return True


# --------------------------------------------------------------------------
# SENSITIVE_DATA_REQUEST
# --------------------------------------------------------------------------

_DATA_STRONG = re.compile(
    r"\ba{1,2}dh{1,2}a{1,2}r\b(?:\s+card)?"
    r"|\bpan[\s-]*(?:card|number|no\b|details)"
    r"|\bbank\s+(?:account|details?|statement|passbook|login|credentials|info(?:rmation)?)\b"
    r"|\baccount\s+number\b"
    r"|\botp\b|\bone[\s-]time\s+password\b"
    r"|\bcvv\b|\b(?:debit|credit|atm)\s+card\b|\batm\s+pin\b|\bnet\s*banking\b|\bupi\s+pin\b"
)
_DATA_WEAK = re.compile(
    r"\bpassport\b(?![\s-]*(?:size|sized|type|style|photo|photos|photograph|photographs|picture|pictures))"
)
_REQ_VERB_BEFORE = re.compile(
    r"\b(?:send|share|submit|provide|upload|give|forward|attach|enter|mail|email|whatsapp|text|dm|"
    r"need|needs|require[sd]?|asks?|asked|asking|collect|furnish|disclose)\b"
)
_REQ_AFTER = re.compile(
    r"\b(?:required|mandatory|needed|compulsory|necessary|must|to\s+be\s+(?:sent|shared|submitted|provided))\b"
)
_ONBOARD_TIMING = re.compile(
    r"(?:after|upon|post)\s+(?:your\s+)?(?:selection|being\s+selected|offer|joining|you\s+are\s+selected|you\s+join)"
    r"|at\s+the\s+time\s+of\s+(?:joining|onboarding)"
    r"|(?:on|during)\s+(?:the\s+)?(?:day\s+of\s+)?(?:joining|onboarding)"
    r"|original\s+documents?\s+at"
)
_BEFORE_INTERVIEW = re.compile(
    r"\bbefore\s+(?:the\s+|your\s+|an?\s+)?(?:interview|selection|offer|joining|job)\b"
)
_SENT_BOUND = re.compile(r"[.!?\n]")


def _sentence(text: str, start: int, end: int) -> str:
    left = 0
    for m in _SENT_BOUND.finditer(text, 0, start):
        left = m.end()
    m2 = _SENT_BOUND.search(text, end)
    right = m2.start() if m2 else len(text)
    return text[left:right]


def _clause_before(text: str, start: int, width: int = 80) -> str:
    window = text[max(0, start - width):start]
    last = None
    for last in _HARD.finditer(window):
        pass
    return window[last.end():] if last is not None else window


def _clause_after(text: str, end: int, width: int = 50) -> str:
    window = text[end:end + width]
    m = _HARD.search(window)
    return window[:m.start()] if m else window


def _sensitive_data_request(c: _Ctx) -> bool:
    text = c.text
    for pattern, allow_after in ((_DATA_STRONG, True), (_DATA_WEAK, False)):
        for m in pattern.finditer(text):
            if _is_negated_before(text, m.start()):
                continue
            sentence = _sentence(text, m.start(), m.end())
            explicit_before = bool(_BEFORE_INTERVIEW.search(sentence))
            if _ONBOARD_TIMING.search(sentence) and not explicit_before:
                continue
            requested = bool(_REQ_VERB_BEFORE.search(_clause_before(text, m.start())))
            if not requested and allow_after:
                requested = bool(_REQ_AFTER.search(_clause_after(text, m.end())))
            if requested or explicit_before:
                return True
    return False


# --------------------------------------------------------------------------
# EXCESSIVE_CAPS_PUNCT
# --------------------------------------------------------------------------

_CAPS_WORD = re.compile(r"\b[A-Z]{4,}\b")
_ALPHA_WORD = re.compile(r"\b[A-Za-z]{4,}\b")
_PUNCT_RUN = re.compile(r"!{3,}|[!?]{4,}")
_EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B50\u2B55\u231A-\u23FF]")


def _excessive_caps_punct(c: _Ctx) -> bool:
    if _PUNCT_RUN.search(c.raw):
        return True
    if len(_EMOJI.findall(c.raw)) >= cfg.EMOJI_MIN:
        return True
    caps = len(_CAPS_WORD.findall(c.raw))
    alpha = len(_ALPHA_WORD.findall(c.raw))
    return caps >= cfg.CAPS_MIN_WORDS and alpha > 0 and caps / alpha >= cfg.CAPS_MIN_RATIO


# --------------------------------------------------------------------------
# Rule registry
# --------------------------------------------------------------------------

_RULES: Tuple[Tuple[str, str, Callable[[_Ctx], bool]], ...] = (
    ("UPFRONT_FEE", "Asks the candidate to pay a fee or deposit", _upfront_fee),
    ("OFF_PLATFORM_CHAT", "Directs candidates to Telegram or WhatsApp for hiring", _off_platform_chat),
    ("FREE_EMAIL_DOMAIN",
     "Uses a free personal email address (such as Gmail) while presenting as a company",
     _free_email_domain),
    ("EMAIL_DOMAIN_MISMATCH", "Contact email domain does not match the company website",
     _email_domain_mismatch),
    ("URGENCY_LANGUAGE",
     "Uses pressure language such as 'limited seats' or 'apply immediately'", _urgency),
    ("NO_EXPERIENCE_HIGH_PAY", "Promises high pay with no experience or qualification needed",
     _no_experience_high_pay),
    ("VAGUE_DUTIES", "Job duties are vague or missing", _vague_duties),
    ("SENSITIVE_DATA_REQUEST",
     "Asks for sensitive personal or financial details (Aadhaar, PAN, bank details, OTP or passport) up front",
     _sensitive_data_request),
    ("GUARANTEED_JOB", "Promises a guaranteed job or placement", _guaranteed_job),
    ("SHORTENED_LINKS", "Uses shortened links that hide the real destination", _shortened_links),
    ("MISSING_COMPANY", "Company name is missing or generic", _missing_company),
    ("EXCESSIVE_CAPS_PUNCT", "Excessive capital letters, exclamation marks or emojis",
     _excessive_caps_punct),
)

IMPLEMENTED_CODES = frozenset(code for code, _, _ in _RULES)

# Rules that also report the phrase that fired (display only, never scored).
_EVIDENCE: "dict[str, Callable[[_Ctx], str]]" = {"UPFRONT_FEE": _upfront_fee_evidence}


class RulesSignal:
    """Rule-based risk signal. Implements the Signal protocol."""

    name = SIGNAL_NAME

    def analyze(self, posting: JobPosting) -> SignalResult:
        ctx = _build_ctx(posting)
        reasons: List[Reason] = []
        total = 0.0
        for code, message, matcher in _RULES:
            if matcher(ctx):
                points = float(cfg.RULE_POINTS[code])
                evidence_fn = _EVIDENCE.get(code)
                evidence = evidence_fn(ctx) if evidence_fn else ""
                reasons.append(
                    Reason(signal=SIGNAL_NAME, code=code, message=message, points=points, evidence=evidence)
                )
                total += points
        return SignalResult(score=min(100.0, total), reasons=tuple(reasons))
