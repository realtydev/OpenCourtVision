"""Score tracking from English, Spanish, French, Italian, and mixed callouts.

Players call the score before serving. We transcribe the quiet window before each rally (mlx-whisper on
Apple Silicon), parse the callout, and follow the score point by point, flagging callouts that are not
reachable from the previous one. What the players called is never overwritten.
"""
import json
import os
import re
import subprocess
import unicodedata
from functools import lru_cache
from tempfile import TemporaryDirectory

from .. import privacy
from ..detection.audio import read_wav
from ..ffmpeg import ffmpeg_bin
from ..utils import hms
from .formats import get_format
from .rules import ScoreState, advance, canonical_call

DEFAULT_MODEL = os.environ.get("OCV_WHISPER_MODEL", "mlx-community/whisper-large-v3-turbo")

NUM = {"love": 0, "nada": 0, "zero": 0, "cero": 0, "fifteen": 15, "quince": 15, "thirty": 30, "treinta": 30,
       "forty": 40, "cuarenta": 40, "zéro": 0, "quinze": 15, "trente": 30, "quarante": 40,
       "quindici": 15, "trenta": 30, "quaranta": 40}
PIDX = {0: 0, 15: 1, 30: 2, 40: 3}
NUM.update({token: int(token) for token in ("0", "00", "15", "30", "40")})

ORD = {"1": 1, "one": 1, "uno": 1, "una": 1, "first": 1, "primera": 1, "primer": 1, "2": 2, "two": 2, "dos": 2, "second": 2,
       "segunda": 2, "segundo": 2, "3": 3, "three": 3, "tres": 3, "third": 3, "tercera": 3, "tercer": 3}
_ORDW = "|".join(sorted(ORD, key=len, reverse=True))
_NUMW = "|".join(sorted(NUM, key=len, reverse=True))
_SIDE = "in|out|server|receiver|resto|saque|restador|servidor"
_SIDE_ALIASES = {"restador": "resto", "servidor": "saque"}
_DECIDING = {"star point": "star", "punto estrella": "star", "punto de estrella": "star",
             "golden point": "golden", "punto de oro": "golden", "punto oro": "golden"}
_ANNOUNCEMENT = re.compile(r"^(?:(?:the )?score(?: is)?|(?:el )?marcador(?: es)?)[ :]+")
_SEPARATOR = r" +| *[-‐‑‒–—−,] *|\. +"
_PAIR = re.compile(rf"({_NUMW})(?:{_SEPARATOR}| +(?:a|à|to) +)({_NUMW})")
_EQUAL = re.compile(rf"({_NUMW})(?:{_SEPARATOR})(?:all|iguales|todas|todos|pari)")
# The abbreviated French equality marker is ambiguous after a bare digit or a
# non-French number, such as the electrical unit in "15 A".
_FRENCH_EQUAL = re.compile(rf"(quinze|trente|quarante)(?:{_SEPARATOR})(?:a|à)")
_DEUCE_AFTER = re.compile(rf"(?:deuce|iguales|cuarenta iguales|40 iguales) +(?:(?:no\.?|nº|número|numero|number|n\.?) *)?({_ORDW})")
_DEUCE_BEFORE = re.compile(rf"({_ORDW}) (?:deuce|iguales)")
_ADVANTAGE = re.compile(rf"(?:ad|advantage|ventaja)(?: ({_ORDW}))?(?:(?: +| *, *)(?:al |del )?({_SIDE}))?")
_TENNIS = get_format("tennis", "advantage")
_VALIDATED_DEUCE_RULES = ("advantage", "golden_point")


def parse_callout(text):
    """Parse a single adjacent score phrase in server-first order.

    Return pts, deuce, ad, or a numbered/deciding padel call in the existing
    tuple format. Ignore score-like fragments embedded in ordinary speech.
    Numeric scores and words across the supported languages can be combined in one phrase.
    """
    t = " ".join(unicodedata.normalize("NFC", text).casefold().split())
    t = _ANNOUNCEMENT.sub("", t.strip(" .!?…¡¿,;:\"'()[]“”‘’"))
    if t in _DECIDING:
        return ("deciding", _DECIDING[t])
    m = _DEUCE_AFTER.fullmatch(t) or _DEUCE_BEFORE.fullmatch(t)
    if m:
        return ("deuce_n", ORD[m[1]])
    m = _ADVANTAGE.fullmatch(t)
    if m:
        side = _SIDE_ALIASES.get(m[2], m[2])
        return ("ad_n", (ORD[m[1]], side)) if m[1] else ("ad", side)
    if t in ("avantage", "vantaggio"):
        return ("ad", None)
    if t in ("deuce", "iguales", "égalité", "egalite", "parità", "parita"):
        return ("deuce", None)
    m = _PAIR.fullmatch(t)
    if m:
        score = (NUM[m[1]], NUM[m[2]])
    elif m := _EQUAL.fullmatch(t) or _FRENCH_EQUAL.fullmatch(t):
        score = (NUM[m[1]], NUM[m[1]])
    else:
        return None
    return ("deuce", None) if score == (40, 40) else ("pts", score)


def describe_call(p):
    """Readable score_before for non-numeric calls: 'deuce 2', 'ad 1 resto', 'golden point', 'star point', 'ad in'."""
    kind, val = p
    if kind == "deciding": return f"{val} point"
    if kind == "deuce_n": return f"deuce {val}"
    if kind == "ad_n": return f"ad {val[0]}" + (f" {val[1]}" if val[1] else "")
    return kind + (f" {val}" if val else "")


def detect_deuce_rule(texts):
    """Padel deuce rule implied by spoken calls: 'golden_point' | 'star_point' | None (no evidence).
    Star evidence: "star point"/"punto estrella", a numbered deuce >= 2 or a numbered advantage. Golden: "punto de oro".
    If both appear, the majority wins; on a tie, the latest call."""
    votes = {"golden_point": 0, "star_point": 0}; last = None
    for x in texts:
        p = parse_callout(x if isinstance(x, str) else x.get("text", ""))
        if not p: continue
        k, v = p
        if k == "deciding": rule = "golden_point" if v == "golden" else "star_point"
        elif (k == "deuce_n" and v >= 2) or k == "ad_n": rule = "star_point"
        else: continue
        votes[rule] += 1; last = rule
    if not any(votes.values()):
        return None
    if votes["golden_point"] == votes["star_point"]:
        return last
    return max(votes, key=votes.get)


def stt_model(model=DEFAULT_MODEL):
    """Model mlx-whisper may load. Beta mode: a local directory only (bundled `whisper` or an explicit path), with
    HF_HUB_OFFLINE=1 set, else None (STT disabled). mlx-whisper treats anything else as a huggingface.co repo id."""
    if not privacy.beta_mode():
        return model
    os.environ.update(privacy.OFFLINE_ENV)
    for m in (model, privacy.bundled("whisper")):
        if m and os.path.isdir(m):
            return m
    return None


def transcribe_callouts(R, start, wav16k, workdir, model=DEFAULT_MODEL, run_stt=True):
    """Refresh the current rally windows, or read the stored callouts in cache-only mode."""
    cache = os.path.join(workdir, "stt_cache.json")
    try:
        with open(cache, encoding="utf-8") as handle:
            previous = json.load(handle)
    except FileNotFoundError:
        previous = None
    if not run_stt:
        return previous or {}
    model = stt_model(model)
    if model is None:
        print("beta mode: Whisper weights are not on the device, so spoken-score STT is off (no Hugging Face download)")
        return previous or {}
    x = None
    cached = previous or {}
    C = {}
    for i, r in enumerate(R):
        if r["t0"] < start - 30:
            continue
        a = max(r["t0"] - 12, R[i - 1]["t1"] + 0.8 if i else 0)
        b = r["t0"] - 0.15
        k = f"{a:.2f}"
        if b - a < 1:
            continue
        row = cached.get(k)
        if row is not None and (row.get("a"), row.get("b"), row.get("first_hit")) == (a, b, r["t0"]):
            C[k] = row
            continue
        if x is None:
            import mlx_whisper  # Apple Silicon only
            nw = os.path.join(workdir, "audio_16k_norm.wav")
            if not os.path.exists(nw):
                subprocess.run([ffmpeg_bin(), "-nostdin", "-loglevel", "error", "-y", "-i", wav16k, "-af",
                                "highpass=f=150,lowpass=f=5000,dynaudnorm=f=150:g=15:p=0.9", nw], check=True)
            sr, x = read_wav(nw)

        # The rally supplies the time anchor and the cache needs only text and language.
        o = mlx_whisper.transcribe(x[int(a * sr):int(b * sr)], path_or_hf_repo=model, word_timestamps=False,
                                   condition_on_previous_text=False, temperature=0.0)
        C[k] = dict(a=a, b=b, first_hit=r["t0"], lang=o.get("language"), text=o["text"].strip())
    if C != previous:
        with TemporaryDirectory(dir=workdir) as staging:
            pending = os.path.join(staging, "stt_cache.json")
            with open(pending, "w", encoding="utf-8") as handle:
                json.dump(C, handle)
            os.replace(pending, cache)
    return C


def _assign_calls(segs, C, start):
    """Assign each cached call once, preferring the actual rally onset over padding."""
    anchors = [[r["t0"] for r in (s.get("rallies") or ())] or [s["A"]] for s in segs]
    windows = iter(sorted((s["A"] - 0.5, i) for i, s in enumerate(segs)))
    opening = next(windows, None)
    active, assigned = [], {}
    for v in sorted(C.values(), key=lambda call: call["first_hit"]):
        t = v["first_hit"]
        if t < start - 1 or (parsed := parse_callout(v["text"])) is None:
            continue
        while opening is not None and opening[0] <= t:
            active.append(opening[1])
            opening = next(windows, None)
        active = [i for i in active if t <= segs[i]["B"]]
        owner = min(((abs(t - anchor), i, r) for i in active for r, anchor in enumerate(anchors[i])), default=None)
        if owner is None:
            continue
        distance, i, rally = owner
        # A call before a later rally in a merged clip is not its starting score.
        if rally == 0 and (i not in assigned or distance < assigned[i][0]):
            assigned[i] = (distance, v["text"], parsed)
    return assigned


def callout_validation_format(sport, preset=None, *, fmt=None):
    """Choose a regular-game validation rule from explicit match context."""
    if fmt is None:
        if not preset and sport.lower() != "tennis":
            return None
        fmt = get_format(sport, preset)
    return fmt if fmt.deuce_rule in _VALIDATED_DEUCE_RULES else None


def _regular_points(parsed, fmt):
    kind, value = parsed
    if kind == "pts":
        return {(PIDX[value[0]], PIDX[value[1]])}
    if kind == "deuce" or (kind == "deciding" and value == "golden" and fmt.deuce_rule == "golden_point"):
        return {(3, 3)}
    if kind == "ad" and fmt.deuce_rule == "advantage":
        direction = canonical_call(parsed)
        if direction is None:
            return {(4, 3), (3, 4)}
        return {(4, 3) if direction == "ad in" else (3, 4)}
    return set()


@lru_cache(maxsize=32)
def _next_regular_points(points, fmt):
    """Use shared scoring rules, projected to server-first regular-game points."""
    before = ScoreState(pts=points)
    successors = (advance(before, winner, fmt) for winner in ("A", "B"))
    return frozenset(state.pts if state.server == "A" else state.pts[::-1] for state in successors)


def _reachable(before, after, point_candidates, fmt):
    for optional in point_candidates:
        following = set().union(*(_next_regular_points(points, fmt) for points in before))
        before = before | following if optional else following
    return not before.isdisjoint(after)


def score_timeline(segs, C, start, *, fmt=_TENNIS, serves=None):
    """Show score calls and flag impossible regular-game progressions.

    Use an explicit supported format for padel. Unknown formats and Star Point
    display calls without transition checks. Ordinary rallies contribute one
    point each. A fault-like or single-hit candidate may have been a fault or
    a point. The check has no set score or tiebreak context and never chooses
    point winners.

    `serves` (opt-in) is one observation per segment from
    `detection.serve_position.serve_observations`. Each row then also carries
    the observed server, side and their confidences (None when withheld).
    """
    if fmt is not None and fmt.deuce_rule not in _VALIDATED_DEUCE_RULES:
        fmt = None
    segs = list(segs)
    calls = _assign_calls(segs, C, start)
    rows, last, point_candidates = [], None, []
    for i, s in enumerate(segs):
        row = dict(point=i + 1, start=s["A"], callout="", score_before="?", conf="none", flag="")
        if i in calls:
            _, txt, parsed = calls[i]
            kind, val = parsed
            row["callout"] = txt.replace('"', "'")
            row["conf"] = "callout"
            row["score_before"] = f"{val[0]}-{val[1]} (server first)" if kind == "pts" else describe_call(parsed)
            current = _regular_points(parsed, fmt) if fmt is not None else set()
            if current and last and not _reachable(last[1], current, point_candidates, fmt):
                maximum = len(point_candidates)
                minimum = maximum - sum(point_candidates)
                played = str(maximum) if minimum == maximum else f"{minimum}-{maximum}"
                row["flag"] = f"discrepancy: score unreachable from point {last[0] + 1} over {played} possible played points"
            last = (i, current) if current else None
            point_candidates = []
        if last:
            optional = bool(s.get("fault_like") or s.get("serve_only"))
            point_candidates.extend(optional or r.get("hits") == 1 for r in s.get("rallies") or [s])
        if serves is not None:
            obs = serves[i] if i < len(serves) else {}
            row.update(server=obs.get("server"), side=obs.get("side"),
                       server_conf=float(obs.get("server_confidence") or 0.0),
                       side_conf=float(obs.get("side_confidence") or 0.0))
        rows.append(row)
    return rows


def write_score_csv(rows, path):
    serve_cols = any("server" in r for r in rows)
    with open(path, "w") as f:
        f.write("point,start_s,start_hms,score_before,confidence,callout_heard,flag"
                + (",server,serve_side,server_confidence,serve_side_confidence" if serve_cols else "") + "\n")
        for r in rows:
            f.write(f"{r['point']},{r['start']:.3f},{hms(r['start'])},{r['score_before']},{r['conf']},\"{r['callout']}\",{r['flag']}")
            if serve_cols:
                f.write(f",{r.get('server') or ''},{r.get('side') or ''},"
                        f"{r.get('server_conf', 0.0):.2f},{r.get('side_conf', 0.0):.2f}")
            f.write("\n")


def found_callouts(C, start):
    out = []
    for _, v in sorted(C.items(), key=lambda kv: kv[1]["a"]):
        p = parse_callout(v["text"])
        if p and v["first_hit"] >= start - 30:
            out.append((round(v["first_hit"], 1), v["text"], p))
    return out
