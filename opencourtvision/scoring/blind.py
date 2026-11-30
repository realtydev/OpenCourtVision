"""Blind scoring (issue #272): the score without trusting callouts.

The forward scorer fuses every cue it has. This module answers a narrower question: what score can
be SHOWN when the only trusted signals are the two steadiest ones --

  * serve side: the server's position is the biggest, steadiest marker in the footage. In a regular
    game the side is fixed by the point count (deuce side on an even count, ad side on an odd one),
    so an observed side verifies the count, and a contradiction means a point was missed, doubled
    or misread -- never that the count should silently change.
  * rally outcomes: who won each point, when the winner evidence speaks at all. It abstains a lot
    on real footage, so this module is built to degrade, not to guess.

Callouts (the players' spoken score) are a BELIEF signal only: players sometimes misremember the
in-game score. A call is never adopted on its own. It can do exactly two things:

  * agree with the replay of accepted outcomes and the serve side -- then the shown score is the
    believed score, verified, and the point locks;
  * re-anchor a game whose replay has stalled (an abstained point, a side conflict), but only when
    the called point total equals the number of serves observed in the game AND the called score's
    own serve side matches the observed side. Verified against serve side + serve count, the call
    supplies the counts the outcomes could not. A call that contradicts a rally winner
    already observed in the game can never re-anchor it: locked points are ground truth
    the belief signal may not rewrite.

Changeovers are deliberately not used at all: players sometimes don't switch, so ends are noise
for scoring. Server rotation (one server per game, alternating) is structural and segments games.

Guarantees, in order:
  1. A locked point's score never contradicts an observed serve side or an accepted outcome.
  2. The game score is best-effort: the first unresolved point holds it (the last locked score
     stays on screen) or abstains, rather than showing a wrong score.
  3. The set score counts only games whose winner is determined -- by the locked replay reaching
     the game win, with a verified callout allowed to complete the counts. On a fully observed
     match every game is determined and the set score is exact; otherwise `guaranteed` is False
     and the undetermined games are listed, never guessed.

Scope: games/sets formats (tennis, padel). A tiebreak is scored exactly when the locked replay
reaches it cleanly (the rules machine then drives serve rotation and the win condition); a game
that stalls before the tiebreak is undetermined like any other stalled game. Pure Python; builds
on rules.py only, like forward.py. Nothing here changes the existing scorers -- callers opt in.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace

from .rules import ScoreState, advance, initial_state, score_call, serve_side

PLAYERS = ("A", "B")


@dataclass(frozen=True)
class BlindPoint:
    """One observed point. `called` is the players' called score BEFORE this point, in
    score_call() vocabulary (server-first: "30-15", "deuce", "ad in", tiebreak "3-2");
    rules.canonical_call() converts a parsed callout into that vocabulary."""
    server: str                     # "A" / "B": who serves this point
    winner: str = None              # "A" / "B": rally outcome; None = winner evidence abstained
    serve_side: str = None          # "deuce" / "ad": observed serve position; None = unobserved
    called: str = None              # believed score before this point; None = no call heard


@dataclass
class PointVerdict:
    index: int                      # index into the input point list
    game: int                       # 1-based game number (segmentation by server / tiebreak)
    status: str                     # "locked" | "held" | "abstained"
    shown_call: str = None          # shown score call after this point; None when abstained
    reasons: list = field(default_factory=list)


@dataclass
class GameVerdict:
    game: int
    server: str
    winner: str = None              # "A" / "B" once determined, else None
    determined: bool = False
    source: str = None              # "outcomes" | "callout" | None
    contested: bool = False         # a serve-side conflict was observed in this game
    points: int = 0                 # points observed in this game


@dataclass
class BlindResult:
    points: list                    # PointVerdict per input point
    games: list                     # GameVerdict per segmented game
    sets: list                      # [(games_a, games_b, complete)] per set, determined games only
    set_score: tuple                # (games_a, games_b) of the current (last) set, determined only
    guaranteed: bool                # every segmented game determined -> set score exact
    state: ScoreState               # locked replay state after the last locked point (may lag)


def _call_counts(st, called, fmt):
    """All (pts_a, pts_b) whose canonical call equals `called` from state `st` (server/tb kept)."""
    out = []
    for a in range(13):
        for b in range(13):
            if score_call(replace(st, pts=(a, b)), fmt) == called:
                out.append((a, b))
    return out


def _game_winner(before, after):
    """Who won the game that ended between two locked states, or None if no game ended."""
    if after.sets != before.sets:
        return "A" if after.sets[0] > before.sets[0] else "B"
    if after.games != before.games:
        return "A" if after.games[0] > before.games[0] else "B"
    return None


class _GameRun:
    """Plays one segmented game against the locked state."""

    def __init__(self, fmt, game_no, state, first_index):
        self.fmt = fmt
        self.game_no = game_no
        self.st = state                     # locked state before the next point
        self.shown = score_call(state, fmt)
        self.locked = True                  # still locking points in this game
        self.contested = False
        self.used_call = False
        self.played = 0                     # serves observed in this game
        self.wins = {"A": 0, "B": 0}        # rally winners observed in this game (locked or not)
        self.verdicts = []
        self.winner = None
        self.next_index = first_index

    def _tally(self, p):
        self.played += 1
        if p.winner is not None:
            self.wins[p.winner] += 1

    def _verdict(self, idx, status, shown, reasons):
        self.verdicts.append(PointVerdict(idx, self.game_no, status, shown, reasons))

    def _try_reanchor(self, p):
        """A stalled game may resume from a called score that the serve count + side verify."""
        if p.called is None:
            return False
        for counts in _call_counts(self.st, p.called, self.fmt):
            if sum(counts) != self.played:
                continue                    # the call must account for every serve seen
            if counts[0] < self.wins["A"] or counts[1] < self.wins["B"]:
                continue                    # and it must not contradict a rally winner
                                            # already observed in this game (locked or held)
            cand = replace(self.st, pts=counts)
            if p.serve_side is not None and serve_side(cand, self.fmt) not in (None, p.serve_side):
                continue                    # and its own serve side must match the observed one
            self.st = cand
            self.shown = score_call(cand, self.fmt)
            self.used_call = True
            self.locked = True
            return True
        return False

    def play(self, idx, p):
        self.next_index = idx + 1
        if self.winner is not None:
            self._verdict(idx, "held", self.shown, ["game already decided by the locked score"])
            self._tally(p)
            return
        if not self.locked and not self._try_reanchor(p):
            self._verdict(idx, "held", self.shown, ["game score held: an earlier point is unresolved"])
            self._tally(p)
            return
        st = self.st
        reasons = []
        exp_side = serve_side(st, self.fmt)
        side_bad = p.serve_side is not None and exp_side is not None and p.serve_side != exp_side
        if side_bad:
            self.contested = True
            reasons.append(f"serve side {p.serve_side} contradicts the point count (expected {exp_side})")
        call_bad = False
        if p.called is not None:
            if p.called == score_call(st, self.fmt):
                reasons.append("callout agrees with serve side and outcomes")
            else:
                call_bad = True
                reasons.append(f"called {p.called!r} is not the shown {score_call(st, self.fmt)!r} (belief not adopted)")
        if p.winner is None:
            self._verdict(idx, "abstained", None, reasons + ["no rally outcome: point not scored"])
            self.locked = False
            self._tally(p)
            return
        if side_bad or call_bad:
            self._verdict(idx, "held", self.shown, reasons + ["score held: evidence does not agree"])
            self.locked = False
            self._tally(p)
            return
        after = advance(st, p.winner, self.fmt)
        self.winner = _game_winner(st, after)
        self.st = after
        self.shown = score_call(after, self.fmt)
        self._verdict(idx, "locked", self.shown, reasons or ["serve side and rally outcome agree"])
        self._tally(p)


def _segment(points, fmt, first_server):
    """Yield (server, [indices]) per game: a new game starts when the server changes, except inside
    a tiebreak the locked replay has reached, where serve rotates within the game."""
    st = initial_state(fmt, first_server)
    i = 0
    while i < len(points):
        server = points[i].server
        idxs = [i]
        i += 1
        if st.tb:
            # tiebreak in progress in the locked replay: consume until the set ends in the replay
            sim = st
            while i < len(points):
                w = points[i - 1].winner
                if w is None:
                    break
                sim = advance(sim, w, fmt)
                if sim.tb == 0 and sim.pts == (0, 0):
                    break
                idxs.append(i)
                i += 1
        else:
            while i < len(points) and points[i].server == server:
                idxs.append(i)
                i += 1
        yield server, idxs
        # advance the segmentation state over this game's accepted-looking winners when possible
        for j in idxs:
            w = points[j].winner
            if w is None or st.done:
                continue
            st = advance(st, w, fmt)


def blind_score(points, fmt, first_server=None):
    """Score a match from serve sides + rally outcomes, callouts as belief only. -> BlindResult.

    `points`: BlindPoint list in play order. `fmt`: a games/sets ScoringFormat (rules/formats).
    Pure replay of the evidence given; nothing is smoothed over and no winner is ever invented.
    """
    if fmt.system != "games_sets":
        raise ValueError(f"blind scoring is defined for games/sets formats, not {fmt.system!r}")
    points = list(points)
    if not points:
        st = initial_state(fmt, first_server or "A")
        return BlindResult([], [], [], (0, 0), True, st)
    first_server = first_server or points[0].server
    state = initial_state(fmt, first_server)
    verdicts, games = [], []
    for game_no, (server, idxs) in enumerate(_segment(points, fmt, first_server), start=1):
        # per-game display state: exact sets/games only while every earlier game is determined;
        # inside a game only pts/server/tb drive sides and calls, so a lagging games count is safe.
        run = _GameRun(fmt, game_no, state, idxs[0])
        for j in idxs:
            run.play(j, points[j])
        verdicts.extend(run.verdicts)
        games.append(GameVerdict(game_no, server, run.winner, run.winner is not None,
                                 ("callout" if run.used_call else "outcomes") if run.winner else None,
                                 run.contested, run.played))
        if run.winner is not None:
            state = run.st
        else:
            # the exact state is unknowable; carry a display state into the next game with the
            # determined counts only (the undetermined game is reported, never guessed).
            nxt = idxs[-1] + 1
            nxt_server = points[nxt].server if nxt < len(points) else server
            state = ScoreState(sets=state.sets, games=state.games, pts=(0, 0),
                               server=nxt_server, ends=state.ends)
    sets, complete = _assemble_sets(games, fmt)
    return BlindResult(verdicts, games, sets, sets[-1][:2] if sets else (0, 0),
                       all(g.determined for g in games), state)


def _assemble_sets(games, fmt):
    """Set scores from determined game winners in order. An undetermined game makes its set
    incomplete (its winner is not counted) but does not stop later determined games counting.
    Set completion mirrors rules.py exactly: two clear games at the target, or target+1 by
    one game ONLY where a tiebreak is actually in effect for that set -- with tiebreak="none"
    (or an advantage final set) 7-6 is not a set win and play continues to 8-6."""
    sets = []
    a = b = 0
    complete = True
    target = fmt.games_per_set
    sets_won = [0, 0]
    for g in games:
        if not g.determined:
            complete = False
            continue
        if g.winner == "A":
            a += 1
        else:
            b += 1
        final_set = sets_won[0] + sets_won[1] == 2 * fmt.sets_to_win - 2
        tb_applies = fmt.tiebreak_at is not None and not (
            final_set and fmt.final_set == "advantage_set")
        set_won = (max(a, b) >= target and abs(a - b) >= 2) or (
            tb_applies and max(a, b) == target + 1 and abs(a - b) == 1)
        if set_won:
            sets.append((a, b, complete))
            sets_won[0 if a > b else 1] += 1
            a = b = 0
            complete = True
    if a or b or not sets:
        sets.append((a, b, complete))
    return sets, complete
