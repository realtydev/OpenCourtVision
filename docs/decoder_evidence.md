# Serve and court-end evidence for the score decoder

Attach a soft observation to the state **before** the segment where it was
observed. For example, a cue from the first serve after a changeover belongs
to that next segment. The decoder can use it to weigh whether a previous
point completed the game.

| Field | Binary observation | When to supply it |
| --- | --- | --- |
| `PointEvidence.server` | `Obs("A", acc)` or `Obs("B", acc)` | An independently identified player or team hits the serve. Use the match's team IDs. |
| `PointEvidence.ends` | `Obs(0, acc)` or `Obs(1, acc)` | Team A is independently identified at one end of the court. Use a fixed court reference and a consistent mapping of the two ends to 0 and 1. |

Keep the field empty when the identity, server, or court orientation is
ambiguous. Supply `first_server` and `ends0` only if independently known.
With an unknown starting assignment, a single cue may establish that initial
assignment while leaving winner probabilities unchanged.

For either binary cue, `acc` is the probability the cue reports the correct
class given the actual state and an applicable source. The likelihood gives
the other class `1 - acc`. It treats errors symmetrically. At `0.50` the
cue is neutral. For exploratory offline evaluation, try `0.60–0.70` for clear
independent observations as a conservative starting range. Treat those numbers
as hypotheses. Measure per-class accuracy and observation coverage on held-out
labeled points before choosing a production weight or increasing it.
If source attribution is uncertain, `p_src` mixes the cue's likelihood with
uniform noise. Avoid treating correlated reports from one camera or identity
estimate as independent corroboration. A user's confirmed winner remains a
hard constraint.

Tennis service alternates after each standard game, while standard-game end
changes occur after odd games. Tiebreaks have separate rules. Players change
ends after game one without a rest, so a long gap is neither necessary nor
sufficient to establish a change of ends. [ITF Rules of Tennis, Rules 5, 10,
14 and 29](https://www.itftennis.com/media/7221/2026-rules-of-tennis-english.pdf).

The current pipeline ranks inter-point gaps using the supplied final set
scores. A gap can suggest a window to inspect. Assigning `ends` still requires
identifying team A and its court end. A server or identity inferred from the
same score or changeover schedule would feed that inference back into the
decoder. For controlled evaluations, labeled server values are already
available through `PointLabels.to_evidence(server_acc=...)`.
