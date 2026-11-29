"""Per-point winner from point evidence.

Confidence scale (0-1, on every result): the number is P(this winner is right) as far as the engine can
tell from the evidence it was given. An abstention carries confidence 0.0 and winner None -- the engine
says "I don't know" instead of guessing. The UI applies the coach bars to these numbers (point winner
98%); the engine never invents a winner it did not measure.

Rules, in order (first matching rule decides):
  1. A user-confirmed winner wins at confidence 1.0.
  2. The ball ended out or in the net and the last hitter is known: the other team wins (an error).
     The confidence grows with the confidence in the ball-end call.
  3. The ball ended in and the last hitter is known: the last hitter wins (a winner). Same confidence
     scale as rule 2.
  4. The ball bounced twice on a known side: the other team wins.
  5. The last shot's own outcome is known ('win' / 'error', e.g. from a shot label): the last hitter
     wins on a win and loses on an error.
  6. A serve-only point (one hit): an ace / unreturned serve -- the serve landed in and no return was
     made -- wins the point for the server. A fault on its own decides nothing (the point continues
     unless it was a double fault, which the serve classifier decides, not this module).
  7. A calibrated model probability p_a: A wins when p_a >= 0.6, B when p_a <= 0.4, abstain between.
  8. Anything else: abstain.

"Whoever hit last lost" is NOT a rule here and is never used: the last hitter wins the point whenever
the ball ends in (a winner, a forced error the other side could not reach, an ace). Evidence with only
a last hitter and no ball-end information abstains.
"""
from __future__ import annotations

OTHER = {"A": "B", "B": "A"}

MODEL_EMIT_MIN = 0.6        # emit A when p_a >= this, B when p_a <= 1 - this
ACE_CONFIDENCE = 0.75       # serve landed in + no return made, from ball tracking


def _ball_conf(evidence):
    try:
        return min(max(float(evidence.get("ball_end_confidence", 0.5)), 0.0), 1.0)
    except (TypeError, ValueError):
        return 0.5


def decide_winner(evidence):
    """-> dict(winner, confidence, method, reasons). `evidence` is a dict; every key is optional.

    Keys: server ('A'/'B'), last_hitter ('A'/'B'), ball_end ('out'/'net'/'double_bounce'/'in'/None),
    ball_end_confidence (0-1), bounce_side ('A'/'B'), last_shot_outcome ('win'/'error'/None),
    serve_in (bool/None), return_made (bool/None), hits (int), p_a (float 0-1), user_winner ('A'/'B'/None).
    """
    ev = dict(evidence or {})
    reasons = []

    user = ev.get("user_winner")
    if user in ("A", "B"):
        return {"winner": user, "confidence": 1.0, "method": "user", "reasons": ["user-confirmed winner"]}

    last = ev.get("last_hitter")
    ball_end = ev.get("ball_end")
    if ball_end in ("out", "net") and last in ("A", "B"):
        conf = round(0.5 + 0.4 * _ball_conf(ev), 3)
        return {"winner": OTHER[last], "confidence": conf, "method": "ball_out_or_net",
                "reasons": [f"ball ended {ball_end} off {last}'s shot"]}
    if ball_end == "in" and last in ("A", "B"):
        conf = round(0.5 + 0.4 * _ball_conf(ev), 3)
        return {"winner": last, "confidence": conf, "method": "winner_ball_in",
                "reasons": [f"ball ended in off {last}'s shot (winner)"]}
    if ball_end == "double_bounce" and ev.get("bounce_side") in ("A", "B"):
        conf = round(0.5 + 0.4 * _ball_conf(ev), 3)
        return {"winner": OTHER[ev["bounce_side"]], "confidence": conf, "method": "double_bounce",
                "reasons": [f"ball bounced twice on {ev['bounce_side']}'s side"]}

    outcome = ev.get("last_shot_outcome")
    if outcome in ("win", "error") and last in ("A", "B"):
        conf = round(0.5 + 0.4 * _ball_conf(ev), 3)
        if outcome == "win":
            return {"winner": last, "confidence": conf, "method": "last_shot_outcome",
                    "reasons": [f"last shot by {last} was a winner"]}
        return {"winner": OTHER[last], "confidence": conf, "method": "last_shot_outcome",
                "reasons": [f"last shot by {last} was an error"]}

    hits = ev.get("hits")
    if hits == 1:
        serve_in, return_made = ev.get("serve_in"), ev.get("return_made")
        if serve_in is True and return_made is False and ev.get("server") in ("A", "B"):
            return {"winner": ev["server"], "confidence": ACE_CONFIDENCE, "method": "ace_unreturned",
                    "reasons": ["serve landed in, no return made"]}
        reasons.append("serve-only point without landing/return evidence")

    p_a = ev.get("p_a")
    if isinstance(p_a, (int, float)) and 0.0 <= p_a <= 1.0:
        if p_a >= MODEL_EMIT_MIN:
            return {"winner": "A", "confidence": round(float(p_a), 3), "method": "model_p_a",
                    "reasons": ["model P(A won) above the emit floor"]}
        if p_a <= 1 - MODEL_EMIT_MIN:
            return {"winner": "B", "confidence": round(1.0 - float(p_a), 3), "method": "model_p_a",
                    "reasons": ["model P(A won) below the emit floor"]}
        reasons.append("model probability too close to 0.5")

    if last in ("A", "B") and ball_end is None:
        reasons.append("last hitter known but ball end unknown (last-hitter-lost is not a rule)")
    if not reasons:
        reasons.append("no winner evidence")
    return {"winner": None, "confidence": 0.0, "method": "abstain", "reasons": reasons}


def annotate_points(points):
    """Set winner fields on point dicts from whatever evidence each point already carries.

    Evidence may sit at the top level of the point dict or under point["evidence"]. A point that
    abstains gets winner None, winner_confidence 0.0, winner_src "model" -- an explicit "unknown",
    never a guess. Points with a user winner keep it at confidence 1.0. Returns the points.
    """
    for p in points:
        ev = dict(p.get("evidence") or {})
        for key in ("server", "last_hitter", "ball_end", "ball_end_confidence", "bounce_side",
                    "last_shot_outcome", "serve_in", "return_made", "hits", "p_a", "user_winner"):
            ev.setdefault(key, p.get(key))
        if p.get("winner_src") in ("user", "confirm") and p.get("winner") in ("A", "B"):
            ev["user_winner"] = p["winner"]
        res = decide_winner(ev)
        p["winner"] = res["winner"]
        p["winner_confidence"] = res["confidence"]
        p["winner_src"] = "user" if res["method"] == "user" else "model"
        p["winner_method"] = res["method"]
        p["winner_reasons"] = res["reasons"]
    return points
