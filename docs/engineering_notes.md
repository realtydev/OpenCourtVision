<!-- Single source of truth for the engineering notes (moved from the agent workspace, 18 Oct 2026). Scrubbed for the repo: no private match labels or per-point label data, no label-derived files, no personal info, no credentials. Aggregate metrics only. Private labels and models trained on them stay in private_labels/ outside git. -->

# Vamos: technical feasibility memo

*Vamos is a working name; the app was formerly called RallyCut. Files stay under `/workspace/rallycut/`.*

**To:** Vo Enterprises CEO, Antony Vo · **From:** engineering (VamosVision owner) · **Date:** 18 Oct 2026 · **Status:** draft v3.9

**Conventions.** **Fact** = verified in our repo or a cited source. **Target** = a goal we commit to measure, not a result. **Estimate** = back-of-envelope, to be measured. All VamosVision accuracy numbers so far come from synthetic data. We have no real-footage accuracy numbers yet.

> **v3.9 update (18 Oct, 05:25, CEO for Antony; Legal steering 05:06/05:07):**
> - **D1 is now forward-only scoring in BOTH builds** (Wingfield EP 3834171 B1 / US 11,908,190 B2). Each point is decided once, when it ends, and then frozen. The engine keeps one committed score: no tree, beam or alternative histories, no backward pass. Only a user tap or voice correction changes a past point; the score after it is then replayed by the rules. Built in `scoring/forward.py`, with a property test that earlier outputs stay byte-identical. The whole-match decoder is now a switch: compiled out of Vamos US, off by default in the full app.
> - **Manual score anchors** are built. Points before an anchor are never re-derived. A mismatch only raises "points a–b don't add up, review?", with suggestions sorted by each point's stored first-call confidence.
> - Sim numbers (a=0.90 + parity + calls, 40 seeds), forward-only vs global decoder: first-call accuracy **0.877 vs 0.978**; score shown right **0.14 vs 0.98**. Tap rate for 99.9%: **~92% vs 10–24%**. With score-check prompts (Legal Q3): **0.993 at 35% taps**, and 99.9% at ~70%. If per-point evidence improves to a=0.95: **99.9% at 27% taps**. On real signals today there is no calibrated per-point confidence, so both scorers need about one tap per point to reach 99.9% (§2.8.9).
> - **US clips:** motion never sets boundaries; it only gates live play. US recall is **0.911/0.613** without motion, or 0.911/0.662 with the live-play gate. The EU keeps motion cues (0.931/0.639).
> - **Both builds:**
>   - filter types come only from score, audio or user tags (tracking-typed playback removed);
>   - player reels come from setup tags + score;
>   - highlights rank from audio + rules, with a score-pressure switch;
>   - no pose-category play trigger;
>   - multi-phone is held in every full-app profile pending a PlayReplay check;
>   - UK keeps no-3D.
> - **Suggested backward fixes, user-confirmed only** (Antony via Legal, 05:28) are built. Later evidence (an anchor, a players' score call, a server/side mismatch in two windows running) produces ONE proposed fix; nothing changes until the user approves. Results:
>   - On the 17 Oct real signals there is **no gain: taps per 100 points to 99.9% are 143 forward-only vs 144 with suggestions**.
>   - In the sim, the main row goes from **92 to 80** taps per 100 points, and from 83 to 62 at a=0.95 with one anchor.
>   - The bottleneck is still the missing calibrated per-point confidence.
> - **Legal rulings 05:41 + Antony 05:46 (v3.9 addendum, 05:54):**
>   - **Q3** score-check prompts ship. **Q2** players' score calls ship as user input. **Q1** hold-until-next-serve stays in code, disabled. Tests cover Q3 (a)–(e) and Q2 (a)–(d).
>   - The **whole-match decoder is now a per-country flag in the full app**. It is OFF in the US, the 18 UPC states, GB, ES and IE, and when the signed config is missing or stale. A match keeps the scorer it started with.
>   - 17 Oct taps per 100 points with calibration + Q2 + Q3 (shipped config): **89 @99%, 143 @99.9%**. Legal estimated ~27.
>   - In the sim, Q3 alone gets **27 taps @99% (0.997)**, and 99.9% at 19 taps when a=0.95. Adding Q2 anchors hides errors from Q3 (§2.8.9).
> - **CI:** the workflow is installed on PR #12. GitHub-hosted runners are used for now; moving the full build to an EU runner is a follow-up.
>
> **v3.8 update (18 Oct, 05:00, CEO for Antony):**
> - **N1–N5 conflict fixes C1–C11 applied** in the scoring design, highlight spec, moment search, these notes and the repo ROADMAP. The ball code follow-ups (`live.py`, `geometry.py`) are not done. `coach_wishlist.md` was checked but not edited.
> - **E1+E3 built**, with E2 as a separate best-variant module and motion-energy cues off by default; tracked-ball events are guarded out of clip selection. PR #12 is a draft and not merged.
> - 17 Oct recall/precision: **0.851/0.566 shipped → 0.911/0.613 audio default → 0.931/0.639 with motion cues** (in-sample; Gate E needs 0.98/0.97).
> - **Two app records** ("Vamos" non-US, "Vamos US" with best-variant code not compiled in), a US symbol-scan CI check, EU-only full CI, and a per-session storefront + coarse-location gate.
> - UK keeps D2; **ES ships a compliant fallback** (no auto-refereeing) until a Spanish counsel read of Foxtenn.
> - Cost ~12–15 agent-days; wk 12 holds with no slack (§2.8.7b, §2.8.8).
>
> **v3.7 update (18 Oct, 04:20, CEO for Antony):** §2.8 reconciled with Legal (`patent_claims_analysis.md`); design intent only, no legal conclusions.
> - **D1 is no longer counted as a '478 claim-17 avoidance.** Legal reads claim 17 as present whenever the overlay is automatic, so we rely on claim-1 elements 1b/1e (D5). D1 stays for accuracy/UX.
> - New design rules **N1–N5** (§2.8.6): setup UI; image-space predictors; no cloud processing in the US build; no "save last N s"; players tagged at setup. D3/D5 are tightened. 11 conflicts are flagged across the notes, the scoring design, the highlight spec, moment search and engine-v2.
> - New **§2.8.7 PlaySight US 10,758,807 edit loop**. Measured on the 17 Oct labels, our audio-only segmenter finds **86/101 points (85.1%)** against a Gate E bar of 0.98. Recommendation: **E1 + E3**, an audio/rule segment log with tracking kept out of clip selection, plus a structure-guided audio gap-fill. That's ~5–7 agent-days and **iOS week 12 doesn't move**, but the recall gap is the risk to watch.
>
> **v3.6 update (18 Oct, 04:06, CEO for Antony):** new **§2.8 patent-aware tracking design** (engineering design intent, not a legal conclusion). It covers:
> - the elements of the independent claims of US 11,893,808, US 10,467,478 and US 11,615,540;
> - a stage × element map;
> - five design-arounds, ranked.
>
> Key calls:
> - the score stays a global rules decode (D1);
> - neural networks output only 2D or audio quantities (D3);
> - **the planned single-camera 3D physics fit and 3D-track speed are dropped**, because they sit closest to '540 (D2). The suggested drag/spin bundle fit would move toward '540, not away;
> - one device and markers only, with no command-triggered buffered transfer (D5).
>
> Cost ~5–8 agent-days (~3 offset); iOS wk 12 unchanged. SwingVision winner accuracy on Antony's 17 Oct labels: **76/95 = 80.0%** (75.2% counting missed points). Legal's `patent_claims_analysis.md` wasn't present, so nothing is reconciled yet.
>
> **v3.5 update (18 Oct, 03:32, CEO for Antony):** new **§3.1.9 on a faster Android**. It covers:
> - the stack call: native SwiftUI and Compose with a shared **KMP core** (decoder, fusion, rules, ranker, review queue, models, sync) through SKIE, with a kill-switch at wk 6;
> - options (a)–(d) and their combinations.
>
> **Recommended: GPU-only + narrow device list + tennis/padel results after the match**, with an agent-only Android stream from wk 8 and iOS keeping priority. This gives **Android ~wk 16–17 (15–18)**, ~7–9 agent-weeks, with low–medium risk to the iOS wk 12 ship. It needs Galaxy S25 + Pixel 9 by wk 7–8, and an organization Play account or a 14-day closed test with 12 testers. The broadening release (NPUs, Xiaomi/OPPO/vivo, live results, pickleball) lands ~wk 20–23. Pending Antony/CEO.
>
> **v3.4 update (18 Oct, 02:57, CEO for Antony):** new **§3.1 on-device VamosVision across phone hardware**. It covers:
> - one export path per platform, with LiteRT `CompiledModel` as the single Android runtime (NNAPI is deprecated) and Android shipping **GPU-first**, with NPUs turned on per SoC through a parity allowlist;
> - INT8/FP16 calls per model and a cross-platform parity gate that extends G-S8;
> 18 Oct 03:33 (Madrid): CEO approved §3.1.9 b+c+d from wk 8 (Android ~wk 16–17, iOS wk 12, iOS wins if behind at wk 10) and the KMP shared core with the wk-6 drop check. S25 + Pixel 9 purchase and Play org registration pending Antony.
> - live vs post-match tiers, and capture **4K30 (T1 iPhone) / 1080p60** by default (this changes the 4K60 default; needs confirming);
> - a min-spec floor of **A16 / SD 8 Gen 2 / Dimensity 9200 / Tensor G4 / Exynos 2500, Android 14, 8 GB**;
> - a 6-phone test matrix.
>
> Android estimate revised to **+8–11 weeks** (GA ~wk 20–23). Huawei/HarmonyOS deferred to v2+.
> 18 Oct 02:58 (Madrid): CEO approved the §3.1 capture defaults (4K30 on T1 iPhones, 1080p60 elsewhere, 4K60 opt-in), floor, tiers, runtimes, Huawei deferral and the weeks 6–9 export spike. Planning basis: v1 iOS-only at wk 12, Android ~wk 20–23 (pending Antony; test-phone purchase is his call).
>
> **v3.3 update (18 Oct, 02:12, Antony):** (1) **Premium cloud backup** (Pro/premium tier): processing stays on-device. After processing, the original/full-res video + analysis files are uploaded; the phone keeps reels + a smaller proxy and re-downloads on demand. (2) **Opt-in cloud processing** for slow phones with fast internet: on-device stays the default and works fully offline. Cloud runs the same engine and model versions, parity-tested. Uploads are encrypted and deleted after processing unless premium backup is on; no training use without opt-in. Not in v1 unless the CEO pulls it in, ~2–3 weeks backend. Pricing for both goes to the CEO (§0.1, §5, §7 #12–13).
>
> **v3.3 update (18 Oct, 02:10, MD answers):** v4 lands within hours (rendering on 303246d), so the Mac slot starts then and the v4-timing open item is closed. Interim callout score path (needs better ASR first). iOS Whisper option for EN/ES. Favorites by match + timestamps. Existing end rules with manual trim as the only exception. Eval ≥ 100 queries with top-1 Wilson 90% LB ≥ 0.85. Cross-match "best first" hidden below 5 matches (§6.1).
>
> **v3.3 update (18 Oct, 02:07, MD/Antony):** moment search (`ocv find` / `ocv reel --query`) scoped in §6.1. M0 Mac CLI at wk 3–4 after the MD's v4 camera work; M1 at wk 8–9; voice + in-app with the assistant at v1.1. ≈ 10–13 agent-days. Point browser + favorites (spec v0.2, `ocv fav` / `ocv compile --favorites`): F0 at wk 3–4, F1 at wk 8–9, iOS at v1 only if it fits, otherwise v1.1. ≈ 10–15 agent-days. Pushback is in `moment_search_spec.md` (Engineering review).
>
> **v3.3 update (18 Oct, 02:01, Antony):** **RF-DETR Nano** (Roboflow, Apache-2.0) adopted as the VamosVision player/racket detector; the ball keeps a dedicated TrackNet-style tracker. Infra: Antony's free Roboflow account for labelling/datasets; Hugging Face paid GPU only when M2 Pro training isn't enough. Follow-up: CoreML/MLX export, latency checked at the player-ID gate (§0.1, §2.1, §2.5.1, §4.2, §6).
>
> **v3.3 update (18 Oct, 01:54, CEO):** planning basis decided: Antony + Grok Bot agents only, no hires, weeks-based timeline (v1 ~wk 12). Android timing still open.
>
> **v3.3 update (18 Oct, 01:51, CEO confirmations):** PDF is now v0.4 with Option P; scoring non-blocking for tennis/padel and required for pickleball full release; assistant stays v1.1; watch links + backup built alongside the iOS port; ~10 h of Antony's rating time noted; 4-player reels depend on the player-ID gate; 4K60 default. Still open, pending Antony: planning basis and Android timing (§0).
>
> **v3.3 changes (18 Oct, 01:46):**
> - **Option P is locked in (Antony):** v1 ships **tennis and padel at ~wk 12 (range 11–14)**. Pickleball ships in v1 as an in-app **beta with an editable score** (entry criteria §4.3.3). **Pickleball full release ~wk 20–22**, after it passes the full Gate E and Gate S. Verdict, gates, timeline (§6, new Option P table), risk #2 and the decisions list are updated.
> - **Aligned with `Vamos_Product_Design.pdf` v0.3** (now in the folder). Conflicts and how each was resolved: §0.2. The PDF is authoritative on product questions. Where it contradicts an engineering feasibility fact, the fact stays and is flagged.
> - **Android timing is open** for Antony. It's no longer a v1.x decision; the estimate stays at +8–11 weeks (§3.1).
> - `mvp_edit_style.md` (MD, draft v1.1) is in the folder, so it's no longer "forthcoming". **`jerk_p95` v3 baseline = 0.333** (smoothed v3 cross-check; float-path metric live in 1bf7e18+), so the gate is ≤ 0.167.
>
> **v3.2 changes (18 Oct, CEO answers + Antony):**
> - **Product doc:** `RallyCut_Product_Design.pdf` is superseded. The reference is now `Vamos_Product_Design.pdf` (from the CEO; v0.3 arrived 01:36, aligned in v3.3, §0.2). The alignment-pass open item is closed.
> - **Engine name:** the engine is **VamosVision** inside the Vamos app (repo/codebase: OpenCourtVision, see §1).
> - **Padel edit gate:** SwingVision launched padel in mid-2026, so padel Gate E compares against SwingVision, with a hand edit as the fallback (§5).
> - **Sign-offs confirmed:** 3 matches per sport, 9 total (§5).
> - **Personal-reel lost-point slider** `loss_weight` (§5.1), with the great-point exemption.
> - **Data plan (§4.3, CEO relaying Antony):** in-app opt-in upload flywheel (consent, uploads, label QC, split hygiene, cadence), the smallest pickleball bootstrap set (Ibiza club or Antony's own games), and **Option P** for the CEO: v1 = tennis + padel with pickleball in beta. Risk #2 is now partly mitigated.
> - **Self-reinforcing data loop (§4.4, CEO relaying Antony):** better edits → more uploads → one-tap/chat labels → gated weekly/monthly retrains → "your reels got smarter". Incentives, active learning, QC, cadence, consent, metrics, cold start.
> - ~~Still open: v3 `jerk_p95` baseline~~ Closed in v3.3: 0.333.
>
> **v3 changes (18 Oct, Antony via the CEO bot):**
> 1. **The MVP's centre is a fun way to record a match and get it edited automatically.** The auto-edit and highlight pipeline is the core: full match cut to points, a highlights reel, and a 9:16 reel. Automatic scoring becomes the scoreboard overlay, and it needs its own gate (§5). Coaching stats are secondary. Edit style is owned by the Media Director (`input_media_director.md` and `mvp_edit_style.md`, draft v1.1) and isn't redefined here.
> 2. **Tennis, padel and pickleball all launch together at v1, with no lead sport.** Every gate has pass criteria per sport, and v1 ships only when all three pass. *(Superseded in v3.3 by Option P: tennis and padel at v1, pickleball in beta.)*
> 3. **New:** a built-in AI assistant for correcting and tagging shots and points (§2.7). There's also a live-ball rule for ball tracking (§2.6).
> 4. **Tennis Coach wish list** (`coach_wishlist.md`) mapped to gates or later stages in §5.1: auto start/stop, 10-s guided setup, padel through the glass, battery/storage guards, quick results ≤ 10 min, per-player reels for tagged players, "(?)" labels, and later Android and group-lesson mode. Adds Gate R.
>
> **v2 (still in force):** line calls are out of scope in every version. In/out is only an internal probability for the last ball of a point, used by the scorer.
>
> **Product doc:** `RallyCut_Product_Design.pdf` (v0.2) is superseded (historical file name kept). The reference product doc is `Vamos_Product_Design.pdf` v0.3 (CEO), aligned in v3.3 (§0.2).

---

## 0. Decisions, product-doc alignment and open items (v3.3)

### 0.1 Decisions in force

| Decision | Source | Where |
|---|---|---|
| App **Vamos** (working name, trademark search pending); engine **VamosVision**; repo/codebase **OpenCourtVision** | Antony / PDF §11.2 | §1 |
| No line calls in any version; final-ball in/out is an internal scorer input only | Antony (v2) | §2.3 |
| Hero = fun record + automatic edit; automatic scoring shown as the scoreboard overlay; coaching secondary (Pro) | Antony / PDF §0 | §5 |
| **Option P:** v1 = tennis + padel at ~wk 12 (11–14); pickleball in-app beta with an editable score; pickleball full release ~wk 20–22 after the full Gate E + S | **Antony, 18 Oct (v3.3)** | §4.3.3, §5, §6 |
| Padel edit gate vs SwingVision (padel GA mid-2026), hand edit as fallback | CEO | §5 |
| Sign-offs: 3 per sport (6 at v1, 9 once pickleball reaches full release) | CEO | §5 |
| Data: opted-in user uploads with corrections as labels are the main source; bootstrap only from Antony's games, one local club, and CC-licensed or creator-permitted YouTube; no scraping | Antony / PDF §6.6 | §4.2–4.4 |
| Personal-reel `loss_weight` slider (default 0.5), with the great-point exemption | Antony | §5.1 |
| Camera: `jerk_p95` on the float path; v3 baseline 0.333 → gate ≤ 0.167. reel_beat end per the MD's option (a) | MD / Engineering | §5 |
| AI assistant v1.1 unless Antony says otherwise (v1 = one-tap corrections + ≤ 3 active-learning prompts) | **CEO confirmed, 18 Oct 01:51** | §2.7 |
| **Detector:** RF-DETR Nano (Roboflow, Apache-2.0) for players and rackets, replacing RT-DETR/D-FINE; the ball keeps a dedicated TrackNet-style tracker. Infra: Antony's free Roboflow account (connector installed, not signed in yet) for labelling and dataset management; Hugging Face paid GPU only when local M2 Pro training isn't enough. Follow-up: CoreML/MLX export for on-device iOS, latency checked at the player-ID gate | **Antony, 18 Oct 02:01** | §2.1, §2.5.1, §4.2, §6 |
| **Planning basis:** Antony + Grok Bot agents only, no hires; weeks-based timeline (v1 ~wk 12, range 11–14; pickleball full release ~wk 20–22) | **CEO decided, 18 Oct 01:54** | §6 |
| **v1 minimum iPhone = 15 Pro** (A17 Pro, 8 GB); ball/tracking latency budget sized to 15 Pro ANE; base 15 / older via later lite model | **Antony, 19 Oct** | §3.1.5, §2.5.3 |
| **Unconstrained research track** (3D ODE, two-phone 3D, speed, global decode, …) on `research/unconstrained`; US stays N1–N5; Legal clears per region before ship | **Antony via CEO, 19 Oct** | §2.5.4 |
| **Bad-footage robustness** first-class in ball assumptions + event harness + scoreboard | **Antony, 19 Oct** | §2.5.3 |
| Scoring: Gate S non-blocking for the tennis + padel launch (editable score); required for pickleball full release | CEO confirmed, 01:51 | §5 |
| Cloud watch links + opt-in rally-only backup built alongside the iOS port (wk 6–9) | CEO confirmed, 01:51 | §5, §6 |
| **Premium cloud backup** (upgrades the backup item above into a Pro/premium tier): analysis stays on-device; after processing, upload the original/full-res video + analysis files (encrypted); the phone keeps reels + a smaller proxy, with re-download on demand. Training use stays a separate opt-in. Pricing → CEO | **Antony, 18 Oct 02:12** | §5, §7 #12 |
| **Opt-in cloud processing** for slow phones with fast internet. **v3.7: EU build only; out of the US build (N3).** On-device stays the default and works fully offline. Cloud runs the same engine and model versions, with a parity test (Gate D tolerances: cuts ±1 frame, identical scores). Uploads are encrypted and deleted after processing unless premium backup is on; no training use without opt-in. Likely premium tier; pricing → CEO. **Not in v1 unless the CEO pulls it in; ~2–3 weeks backend** | **Antony, 18 Oct 02:12** | §5, §7 #13 |
| Per-player (4-player) reels depend on the player-ID gate; shared reel fallback | Engineering call, CEO confirmed | §5.1 |
| 4K60 is the default capture (1080p60 fallback at setup) | Engineering call, CEO confirmed | §2.3, §5.1 |
| Highlight tuning ≥ 5 rated matches per sport: ~10 h of Antony's rating time before v1 (CEO informing him) | CEO noted | §4.2 |
| Product doc = `Vamos_Product_Design.pdf` **v0.4** (Option P; CEO pointing it at memo v3.3 and fixing the Android text) | CEO | §0.2 |

### 0.2 Conflicts between `Vamos_Product_Design.pdf` v0.3 and this memo

*Reviewed against v0.3. The CEO reports v0.4 adopts Option P, cites memo v3.3 and fixes the Android text (not re-read here), so #1, #2 (text) and #20 are being fixed in the PDF.* Rule: the PDF is authoritative on product questions. A later Antony decision beats the PDF. Engineering feasibility facts are kept and flagged.

| # | Topic | PDF v0.3 | Memo (before v3.3) | Resolution in v3.3 |
|---|---|---|---|---|
| 1 | Sports at launch | All three at launch, "decided" (§1.3, §11.2, §11.4) | Three at v1 (v3) | **Option P (Antony's later decision) wins:** tennis + padel at v1, pickleball beta. The PDF needs updating; its §11.3 fallback (lagging sport ships the scoreboard as beta) is close to this **PDF v0.4 adopts Option P (CEO).** |
| 2 | Android | iOS + Android at public launch, flagged for Antony to confirm (§0 #6, §6.5, §11.3) | v1.x | **Open for Antony.** Engineering estimate kept: +8–11 weeks (§3.1) |
| 3 | Schedule and team | Phase A wk 0–8; closed beta months 2–6; launch gate ~month 6; public launch months 6–9; team of ~12–15 FTE plus contractors (§11.4–11.5) | v1 ~wk 12–14 with one founder + agents | **Flagged; engineering estimates kept.** The memo's wk 12 is iOS-only, tennis + padel, on the current team. The PDF's months 6–9 include Android, a closed beta and hiring. The CEO needs to pick the planning basis **Decided (CEO, 01:54): plan against Antony + Grok Bot agents only, no hires, on the weeks-based timeline. The PDF's months 6–9 launch and ~12–15 hires are superseded.** |
| 4 | Scoring as a launch blocker | Scoring ≥ 0.98 / ≤ 10% taps is a launch gate (§6.7, §11.4) | Gate S doesn't block; the overlay becomes editable | **Memo rule kept** (earlier CEO direction), consistent with PDF §11.3's "scoreboard as beta" fallback. Gate S does block pickleball's full release. Confirm with the CEO **CEO confirmed (01:51).** |
| 5 | Edit-quality gates | Pairwise ≥ 0.75, NDCG@10 ≥ 0.80, P@15 ≥ 0.60, pick-rate ≥ 20/30, hard checks; segmentation recall ≥ 0.98, precision ≥ 0.97 (§4.6, §6.7); no blind test vs SwingVision | MD gates incl. 70/60 vs SwingVision, missed ≤ 1%, spurious ≤ 2% | **NDCG/P@15 adopted** into Gate E. Memo's segmentation limits are stricter and stay. The vs-SwingVision test stays (MD gate, CEO-confirmed) |
| 6 | AI assistant | In the MVP: on-device chat + voice (Apple Foundation Models / Gemini Nano), AL prompts (§3, §7) | v1.1; v1 has taps and AL prompts | **Open.** Memo keeps v1.1 per the earlier CEO brief; pulling it into v1 costs +2–3 weeks **CEO confirmed: v1.1 unless Antony says otherwise; v1 has one-tap corrections.** |
| 7 | Personal reels ×4 and hitter attribution | Free personal reel for every tagged player in the MVP; hitter-attribution gate P ≥ 0.95, coverage ≥ 80% (§3, §4.1, §6.7) | Per-player reels only if the player-ID gate passes; otherwise shared reel; 4-player hitter attribution v1.x | **Engineering fact kept, flagged:** per-player reels depend on 4-player ID; decided by the player-ID gate (~wk 9 under Option P). Shared-reel fallback stays **CEO confirmed.** |
| 8 | Default camera placement | Chest-height prop on the fence or a bottle; eval must include it (§5.5, §6.1) | Error budget assumes a 2.5–3.5 m mount (§2.3) | **PDF placement adopted for eval sets. Engineering fact kept:** at chest height the far end is coarser, so final-ball geometry, far-end shot labels and stats are weaker; scoring leans on voice/server signals there |
| 9 | Analysis speed | Full 1-hour analysis ≤ 1× real time on an iPhone 15 Pro-class phone; measure in week 5 | Estimate 10–25 min per match-hour; Gate D ≤ 1.5× incl. render, measure wk 1–2 | Compatible (the estimate is under 1× for analysis). Gate D keeps ≤ 1.5× including the 4K render |
| 10 | Cloud in v1 | Watch links, opt-in rally-only backup (Pro), opt-in cloud Q&A, low-end Android fallback (§3, §6.2, §9) | Cloud out of v1 | **Product scope per PDF:** watch links and opt-in backup are v1 scope. **Engineering flag:** this shares the §4.3.1 backend (~1–2 weeks); inside the wk 12 range only if built in parallel with the port. Cloud Q&A follows the assistant **CEO confirmed: built alongside the iOS port.** |
| 11 | Training uploads | Granular consent: (a) labels + metadata, (b) + short AL clips; ≤ 20 clips (~50 MB) per match, never whole matches (§7.5, §7.8–7.9) | Default rally proxies (~0.2–0.4 GB) + ~10 full-res clips | **Aligned to PDF** (§4.3.1). Engineering flag: less data for segmentation/ranker retraining |
| 12 | Minors | Under the digital age of consent (14 Spain; 13–16 EU) can't opt in; junior content only with parental consent via coach roster (§7.8) | 18+ for training uploads | **Aligned to PDF** (§4.4.5); 18+ kept only as a conservative option for counsel |
| 13 | Other players | Tagged players notified, can opt out; faces blurred in training clips (§7.8) | Train vision only if all identifiable players consent | **Aligned to PDF**, with a counsel flag (an opt-out may not meet GDPR consent for non-users) |
| 14 | Pro credit for corrections | ~1 Pro week per ~30 prompts/corrections; not conditional on training opt-in (Art. 7(4)); not for minors | ~25 accepted labels; QC on uploaded labels | **Aligned to PDF** (§4.4.1) |
| 15 | Bootstrap sources | Antony's games, one local club, CC-licensed or creator-permitted YouTube with a provenance register; no scraping (§6.6) | "YouTube is out" | **Aligned to PDF** (§4.2) |
| 16 | Highlight tuning data | ≥ 3 matches for a first fit; ≥ 5 matches / ≥ 150 pairs per sport before tuned (§4.6) | 3 per sport | **Aligned** (§4.2). About +5 h of Antony's time per sport (~+10 h for tennis + padel before v1) **CEO noted; telling Antony.** |
| 17 | Capture format | 4K60 or 1080p120 (§6.5) | 4K60 default, 1080p60 fallback | Memo kept; 1080p120 noted as an option. Engineering fact: 1080p halves far-ball pixels (§2.3) **CEO confirmed 4K60 default.** |
| 18 | File size | "An 86-min 4K match is ~3.4 GB" (§6.2, quoting this memo) | Same figure in §3, but §5.1 uses ~0.4 GB/min for 4K60 HEVC (~36 GB per 90 min) | **Engineering fact flagged:** 3.4 GB is Antony's *exported* file. Native 4K60 capture is ~10× larger, so storage guards and upload estimates use ~0.4 GB/min |
| 19 | Rally share of match time | ~15–20% | ~20–25% (keep-rallies-only) | Minor: the 17 Oct match is 15–20 min of rally in 86 min (≈ 17–23%). Use ~17–25% |
| 20 | References to this memo | Cites memo v2 staging (tennis first, Android v1.x); risk #3 says Engineering recommended tennis first (§1.3, §11.1, App. [Eng]) | v3.3 | **PDF out of date:** should cite v3.3 (Option P, Android open) **CEO is fixing in v0.4.** |
| 21 | Pricing assumptions | Free generous (unlimited on-device recording, personal reels free); Pro €4.99–6.99/mo or €39–49/yr; assistant cost €0.03–0.40 per user/mo (§7.9, §9) | No pricing; cloud-LLM cost ~$0.01–0.5 per user/mo (§2.7) | No contradiction. Pricing is the PDF's; memo cost figures are consistent |
| 22 | Quick-results "one fix" and Tier-1 shots | "1 fix" for everyone; Tier-1 shots for all sports at MVP, confidence-gated (§3, §3.1) | One fix only if its label types pass Gate C | Compatible (both confidence-gated). Engineering rule kept: when nothing passes, the fix card is omitted |
| 23 | Naming | Vamos (working), VamosVision engine, OCV codebase; Phase A "(OCV)" | Same since v3.2 | Consistent. Old "RallyCut" names kept only for file names and historical notes |
| 24 | Consistent items | Line calls never; live scoreboard later; group-lesson mode v2; SwingVision padel GA mid-2026; on-device first | Same | No change |

### 0.3 Open items

**Pending Antony:**
1. **Android timing:** at launch per the PDF/Coach, or later; +8–11 weeks (estimate) on top of v1.

**Other open items:**
2. **Pickleball bootstrap source** (wk 1): Ibiza club (B) or Antony's own games (A); club availability not checked. `footage_sources.md` (01:49) adds CC BY pickleball as a training top-up (mostly one Canadian venue), so own recordings can focus on held-out sets and local conditions.
3. **Counsel**: other-player opt-out under GDPR, minors' ages per country, YouTube terms for CC files, DPIA, patents (FTO incl. auto-edit, not yet searched).
4. **Incentive rates and pricing** (CEO): Pro-credit rate, Pro price, **premium backup and cloud-processing pricing/quotas** (cost estimates in §7 #12–13). Whether cloud processing goes into v1 (+2–3 weeks backend).
5. **Reel-beat tail U1**: listed open in PDF §11.3; the highlight spec uses the MD's rule. Confirm with the PDF owner.
6. **Player-ID gate (~wk 9)** decides per-player reels at v1 (rule confirmed; result pending).

**Closed 01:54 (CEO):** planning basis (Antony + agents, weeks-based). **Closed 01:51 (CEO):** scoring as a blocker, assistant timing, v1 cloud scope, PDF update (v0.4), Antony's rating time noted.

---

## 1. Executive summary

**Verdict: feasible. Under Option P (Antony, 18 Oct), v1 ships tennis and padel at ~wk 12 (range 11–14), with pickleball as an in-app beta with an editable score; pickleball reaches full release at ~wk 20–22, after the full edit and scoring gates.** Week numbers assume one founder + agents (§0.2 #3). A free, iOS-first app that turns a phone recording of a tennis, padel or pickleball match into a great auto-edit can be built on **VamosVision**, the Vamos engine (OpenCourtVision is the repo/codebase name, `voantony/OpenCourtVision`; `ocv` in commands and paths): the full match cut to points, a highlights reel and a 9:16 reel, with an automatic scoreboard overlay. The edit pipeline is VamosVision's most mature part (audio hits, rally cuts, lossless 4K cuts, story ranking, the reel camera). Scoring and stats build on it, but they don't block the release, because if scoring misses its gate the overlay ships as an editable score.

**The three hardest problems**
1. **Edit quality people prefer over SwingVision's, in three sports.** That means points cut with nothing chopped off, no warmup, a ranking that matches taste, and a camera that doesn't jerk. Point segmentation is the base, and today we produce 152 segments for 101 real points on 17 Oct. Padel (glass rebounds that sound like hits) and pickleball (paddle/plastic sound, coloured balls, gym lines) each need their own tuning.
2. **Pickleball data.** Antony plays tennis doubles and padel in Ibiza and probably has no pickleball footage. No cleanly licensed public pickleball video set exists (§4). We record a small bootstrap set ourselves (§4.3.2); then in-app uploads take over. Under Option P this is off the v1 critical path, but it gates pickleball's full release.
3. **Ball tracking across three balls and three courts**, which feeds point ends, the reel camera, scoring and stats. The ball is 2–12 px and blurred, padel glass reflects it, pickleballs come in many colours, and balls from neighbouring courts get in the way (§2.6).

**Recommended path**

| Phase | What | Why |
|---|---|---|
| A. Mac engine (now → ~wk 5; pickleball to ~wk 7) | Gate E (auto-edit) passing for tennis and padel on the M2 Pro at full resolution; pickleball beta entry gate (§4.3.3). Scoring decoder with three rule sets in parallel | Fastest iteration. The edit pipeline already exists here |
| B. iPhone v1 (~wk 6 → ~wk 12) | Port to Core ML / AVFoundation, with a live incremental pipeline for 10-min quick results. Gates R and D for tennis and padel. Scoreboard overlay automatic per sport if Gate S passes, otherwise editable; pickleball beta always editable | Free app with no GPU bill. Private by default |
| C. After v1 | Pickleball beta (6–8 weeks) → pickleball full release ~wk 20–22. AI assistant (v1.1, CEO confirmed), live score on watch, coaching stats as they pass the caption gate | Not on the v1 critical path |

---

## 2. CV stack per component

### 2.0 What VamosVision already has (OpenCourtVision repo, verified in `/workspace/tennis-tools-repo`)

| Area | Status in repo | Branch |
|---|---|---|
| Audio hit onsets (1.5–6 kHz), rally grouping, warmup cutoff, lossless 4K cuts, highlights | Stable core, tuned on real doubles recordings. Synthetic benchmark: clean P/R 1.0, noisy recall 0.42 | `main` |
| Spoken score callouts (`scoring/callouts.py`, mlx-whisper large-v3-turbo, EN/ES keyword parser, resyncs and flags unreachable scores) and changeover detection from gaps (`scoring/games.py`) | Works on clear calls in tests. **On the 17 Oct match: 0 of 152 rows carry a recognised callout, so the timeline is all "?"** | `main` |
| Story ranking, 9:16 ball-follow reel (HSV+motion, optional TrackNet on `mps`) | WIP. TrackNet weights not shipped | `main` |
| Pose (MediaPipe / Apple Vision), strokes, doubles label schema (arXiv 2507.02906), `Event` verify gate, `ocv eval`, hit windows, content-hash `StageCache` | Synthetic-only. One tracked player per run, and forehand/backhand assumes the near-end player | `feature/federer-inspired` (PR #7) |
| SwingVision importer and audit (`ocv-sv-audit`), point end ≥ last contact + 2 s | Uncommitted work in progress | `feature/swingvision-import` (local) |
| Court homography | Manual 4-corner input only (`pose/court.py`) | PR #7 |
| Media Director's fused TrackNet+HSV, virtual camera, verification module (homography, bounce, rules with confidence) | On Antony's Mac (`~/Videos/Video Projects/tools/`). **Not in the repo yet** | n/a |
| Score decoder (HMM), server/side detection, point-ending classifier, padel, pickleball, 4-player tracking, direction, formation | Not started (schema/eval only) | n/a |

### 2.1 Component table

Licence column: ✅ OK for proprietary use, ⚠️ check terms or provenance, ⛔ blocked.

| Component | Recommended | Alternatives | Licence | Expected accuracy | On-device cost (estimate) |
|---|---|---|---|---|---|
| **Court detection + homography** | Own heatmap keypoint net (TrackNet-style, 14 tennis points) + classical line-fit refinement + RANSAC homography. Manual 4-tap fallback | Classical Hough lines only. [TennisCourtDetector](https://github.com/yastrebksv/TennisCourtDetector) as a reference design | Own weights ✅. TennisCourtDetector has **no licence** and YouTube-sourced data ⛔ (ideas only) | Reference point: that repo reports 0.96 precision at a 7 px threshold on broadcast frames. **Target:** reprojection ≤2 px at 1080p, auto-success ≥95% of setups | Once per session plus drift checks. Negligible |
| **Ball tracking** | Own TrackNetV2/V3-style multi-frame heatmap net trained on our footage, then a Kalman/IMM tracker, then offline RTS smoothing + piecewise-parabola fit between hits/bounces | [TrackNetV3](https://github.com/qaz812345/TrackNetV3) (MIT, licence covers checkpoints, but trained on badminton). [WASB-SBDT](https://github.com/nttcom/WASB-SBDT) (MIT code). Apple `VNDetectTrajectoriesRequest` (parabola detector, fixed camera) | Own weights ✅. TrackNetV3 code and checkpoints ✅ but training-data provenance ⚠️. yastrebksv/TrackNet repo: **no licence** ⛔ | Literature: TrackNet reports P 95.3 / R 75.7 / F1 84.3 in 10-fold CV on broadcast tennis ([paper](https://arxiv.org/abs/1907.03698)). Amateur phone footage will be worse until we fine-tune. **Target:** visible-frame recall ≥0.85 (ROADMAP M3) | Heaviest model. Runs only during rallies (~15–20% of match time) at 512×288 |
| **3D from one camera** | Bounce point = ground-plane homography (z=0). In-air height and speed from a physics fit (gravity + drag) between hit and bounce | Second phone at the other end (SwingVision supports 1–2 devices, per its [ITF report](https://www.itftennis.com/media/15294/pat-25-037-approval-report-swingvision.pdf)) | n/a | Height is weakly constrained. Report it only as a band | Cheap | **v3.6: superseded by §2.8 D2 (no 3D track or speed in v1; design intent: avoid US 11,615,540 G4/G5).**
| **Player + racket detection / tracking (2 and 4 players)** | **RF-DETR Nano** (Roboflow, Apache-2.0; adopted by Antony 18 Oct) fine-tuned on "player on court" + racket, on every platform; iOS via CoreML/MLX export (latency checked at the player-ID gate). Apple Vision body pose stays for pose. Then a ByteTrack-style tracker with court-side/role constraints (2 per side, so swaps are bounded) | RT-DETR / D-FINE (previous picks, now fallbacks). BoT-SORT (MIT) | [RF-DETR](https://github.com/roboflow/rf-detr) Nano Apache-2.0 ✅ (per Antony; confirm the checkpoint's licence in `THIRD_PARTY_NOTICES` at import). [RT-DETR](https://github.com/lyuwenyu/RT-DETR) Apache-2.0 ✅. [D-FINE](https://github.com/Peterande/D-FINE) Apache-2.0 ✅. [ByteTrack](https://github.com/FoundationVision/ByteTrack) MIT ✅. Ultralytics YOLO **AGPL-3.0** ⛔. BoxMOT **AGPL-3.0** ⛔. Check pretraining-data terms of any checkpoint ⚠️ | NUS thesis: far-court players are the failure mode (YOLOv11+DeepSORT tracked a far player in 0.1–43% of frames on NCAA footage). **Target:** ID kept ≥95% of frames for the near pair, hitter attribution ≥0.90 (ROADMAP M2) | Only in hit windows + sparse keyframes. Low |
| **Pose** | Apple Vision `VNDetectHumanBodyPoseRequest` (2D, multi-person) on iOS. MediaPipe Pose Landmarker on Mac/Android | RTMPose via [mmpose](https://github.com/open-mmlab/mmpose)/[rtmlib](https://github.com/Tau-J/rtmlib) (Apache-2.0) for far players. Vision 3D pose is single-person only ([docs](https://developer.apple.com/documentation/Vision/VNDetectHumanBodyPose3DRequest)) | Apple Vision system framework ✅. MediaPipe Apache-2.0 ✅. RTMPose Apache-2.0 code, check weights' datasets ⚠️. YOLO-Pose ⛔ | Far players degrade badly in all published pipelines. Treat far-end pose as low-confidence by default | ±0.75 s around each hit, 4 crops. Low |
| **Shot classification** | Two-branch model: hitter crop CNN (ResNet/MobileNet, ImageNet-pretrained, per the NUS thesis) + temporal pose features (±0.5 s) + ball direction from the track. Rules from `labels/schema.py` reject impossible combinations | Pose-only heuristics (current PR #7) as a cold-start labeller | Own weights ✅. Thesis code has **no licence**, so ideas only ⛔ | Thesis held-out results with a single-image CNN: serve vs non-serve 100% (pro) / 90.4% (NCAA), forehand/backhand side 75% / 70%, formation 93% / 86% ([arXiv 2507.02906](https://arxiv.org/abs/2507.02906)). Small data (~2k samples), so treat these as rough reference only | Per hit. Low |
| **Hit detection** | Audio onset (existing) fused with hitting-wrist speed peak and ball direction change. Needs ≥2 sources to verify (existing gate) | Audio-only padel hit model (Ghent CVPRW'24 reports F1 0.92) | Own ✅ | **Target:** P ≥0.95, R ≥0.90 at ±80 ms (ROADMAP M1). Padel needs racket-vs-glass discrimination | Audio is near free |
| **Bounce detection** | Change in vertical velocity sign in the fitted track + audio transient + ground-plane proximity. Classifier on track features | TrackNet "bounce" label as an auxiliary head | Own ✅ | **Target:** F1 ≥0.85 at ±80 ms (M3) | Cheap (post-track) |
| **Final-ball outcome** (scorer input, never shown as a call) | Last bounce position with a propagated covariance (homography + detection + timing) → P(out). Net-hit and double-bounce detectors. No return after an in-bounce → winner | n/a | n/a | See §2.3. **Target:** outcome class ≥0.90 on points it labels, calibrated probabilities | Cheap |
| **Scoring (scoreboard overlay)** | Fused per-point winner likelihood (final-ball outcome, last hitter, voice calls, server/side behaviour) → rules-aware HMM decoder over `SportProfile` (tennis, padel golden point, pickleball side-out/rally). Final score optional. See §2.4 | Apple on-device speech (`SFSpeechRecognizer`, on-device mode) + small keyword spotter instead of Whisper on iOS | mlx-whisper MIT ✅. Whisper weights MIT ✅. Apple Speech system framework ✅ | **Target:** ≥0.98 on auto-scored points, ≤10% needing a tap | Speech only in short pre-serve windows. Decoder negligible |
| **Speed** | Average speed between contact and bounce from the fitted 3D track, **labelled "average"**. Optional estimated peak via drag model, labelled as an estimate | n/a | n/a | SwingVision also uses trajectory-based speed, which reads below radar peak (radar measures the peak just after contact). **Target:** within ±10% of a radar gun's *average-equivalent* on a 50-serve check | Cheap | **v3.6: superseded by §2.8 D2 (no 3D track or speed in v1; design intent: avoid US 11,615,540 G4/G5).**

### 2.2 Per-sport models (court, ball, audio, rules)

All three sports are first-class in the engine (pickleball ships as a beta at v1 under Option P). One `SportProfile` dataclass (geometry, keypoints, ball prior, audio model, event set, scoring rules, label set) goes through the pipeline instead of module constants.

| | Tennis | Padel | Pickleball |
|---|---|---|---|
| **Court geometry** | 23.77 × 10.97 m (doubles), net 0.914 m at centre | 20 × 10 m enclosure. Glass back walls (3 m) and side-wall sections, metal mesh above and along the sides to 3–4 m. Net 0.88 m at centre | 13.41 × 6.10 m, non-volley zone ("kitchen") 2.13 m each side of the net. Net 0.864 m at centre |
| **Court detection** | 14-keypoint heatmap net + line-fit + RANSAC homography | Floor-line keypoints (service lines, centre line, back-glass base) **plus wall planes**: back and side glass are known vertical planes, fitted from the glass/mesh edges and floor-wall seams. Gives a 3D enclosure model, not just a floor homography | Keypoints on the 2-inch lines + kitchen line. **Disambiguation:** courts are often painted over tennis courts or gym floors, so choose the line set that fits pickleball dimensions (13.41 × 6.10 ratio + kitchen at 2.13 m) and reject tennis/basketball lines. Manual 4-tap fallback is always offered |
| **Ball prior** (configurable per match, auto-calibrated from the first confirmed detections) | Yellow-green felt, Ø 6.54–6.86 cm | Yellow (white allowed) pressurised rubber, Ø **6.35–6.77 cm**, lower internal pressure than tennis, bounce 135–145 cm from 2.54 m ([FIP rules](https://www.padelfip.com/wp-content/uploads/2024/11/FIP-Rules-of-Padel.pdf)). Slightly smaller and slower, plus glass reflections (double images) | Perforated plastic, Ø **7.29–7.54 cm**, 26–40 holes, **any single uniform colour** (yellow, orange, pink, white, green…) ([USA Pickleball](https://usapickleball.org/docs/rules/USAP-Equipment-Standards-Manual.pdf)). **The colour prior must be set per match:** the user picks it, or it's learned from the first serves. Slower, less blur, more spin-driven swerve |
| **Audio signature** | Strings on felt: sharp transient, energy 1.5–6 kHz (current VamosVision onset band) | Solid-face racket: duller "thock". **Ball off the glass and off the mesh make transients that look like hits** (issue seed 05). Needs a hit vs glass vs mesh vs floor classifier and the wall-plane geometry to separate them | Hard paddle on hollow plastic: higher-pitched, very short "pop", louder. Neighbouring courts are close and loud, so classify by sound and also by the location of the matching visual contact on *our* court. Needs its own onset model and thresholds |
| **Sport-specific events** | Serve (overhead), lets, double faults | **Underhand serve** (bounce, then strike at or below waist). Wall rebounds (legal after the bounce), ball off the glass back over the net, *salida de pista* (out-of-court play when allowed) | Underhand serve, two-bounce rule, kitchen volley faults, dinks/resets |
| **Main CV risks** | Far baseline resolution | Camera usually behind glass (reflections, smudges). Rebound transients. The ball goes out of frame over the walls | Coloured balls on coloured courts, gym lines, neighbouring-court balls, short fast kitchen exchanges |

### 2.3 Final-ball geometry error budget (scorer input only)

Line calls aren't a product feature. This budget matters only for the **last ball of a point**, where "out or in?" feeds the scorer. Assumptions: phone on the back fence 3 m behind the baseline, lens about 3 m up, main lens horizontal FOV about 70°. Ground distance per pixel along the court ≈ θ·(d²+h²)/h, where θ is the angular pixel size.

| Line (distance from camera) | Depth cm/px at 1080p | at 4K | Est. 1σ bounce error at 60 fps | at 30 fps |
|---|---|---|---|---|
| Near baseline (~3 m) | ~0.4 | ~0.2 | ~3–5 cm | ~6–10 cm |
| Near service line (~8.5 m) | ~1.7 | ~0.9 | ~4–6 cm | ~8–12 cm |
| Net (~15 m) | ~4.9 | ~2.5 | ~6–10 cm | ~10–15 cm |
| Far service line (~21 m) | ~9.9 | ~4.9 | ~10–20 cm | ~20–30 cm |
| Far baseline (~27 m) | ~15.5 | ~7.8 | ~15–35 cm | ~30–50 cm |

*All estimates from geometry. Sidelines are better: lateral resolution is about 1–2 cm/px even at the far end.* Error sources: (a) at 60 fps a 20–30 m/s ball travels 35–50 cm between frames, so the bounce instant must be interpolated from the pre- and post-bounce parabola fits; (b) the homography keypoint error of 1–2 px gets multiplied by cm/px; (c) blur and ball-centre bias; (d) ball compression and skid at contact.

**Policy:** the final bounce becomes a probability, P(out) = Φ(margin/σ), not a verdict. Most rally-ending balls aren't close (nets, double bounces, balls well out or clear winners), so this rarely decides a point alone. When it does and the margin is under about 2σ, other signals decide (the players' own "out" call, who walks to serve next), or the point goes to confirmation. 4K60 is the default capture.

### 2.4 Automatic scoring (scoreboard overlay; own gate)

**Principle.** Holistic: audio and vision are equal inputs, and neither is primary. Each point gets a probability of who won it from several independent signals. A rules-aware decoder then picks the most likely *whole-match* score sequence, which fixes single-point mistakes. Anything still unsure is asked, never guessed silently.

**Signals per point** (each gives a likelihood for "server's side won", or a direct observation of the score state):

| Signal | Modality | What it tells us | Status in VamosVision |
|---|---|---|---|
| Last ball outcome: final bounce position vs lines with σ (§2.3), ball into net (sudden stop/drop at net plane plus net-cord sound), double bounce on one side, no return after an in-bounce (winner), serve fault ×2 (double fault) | Vision + audio | Who lost the rally, with a confidence | Pieces exist (tracker, bounce, verify module on the Mac). Outcome classifier not built |
| Last hitter's side | Vision (+ audio onset timing) | Combined with the outcome: "side X hit last and it went out" means side Y won | Needs ball direction + player tracking |
| Players' voice: "out", "let", "fault", "good"; score calls ("thirty–fifteen", "4-2-1" in pickleball, Spanish "quince–nada", "iguales", "ventaja") | Audio (on-device speech) | A direct observation of the outcome or the score state | `scoring/callouts.py` (EN/ES keyword parser + mlx-whisper). **Weak today: 0 of 152 rows with a recognised callout on 17 Oct.** v1 uses Apple on-device speech with a constrained grammar plus a small keyword-spotting model |
| Between-point behaviour: who walks to the baseline to serve, server switching deuce/ad box, who collects balls, changeover (long pause + both sides cross), new server at a game boundary | Vision (+ audio silence/footsteps) | The server identity and side observe the score state directly (deuce vs ad court means an even vs odd point count in a game; a server change means the game ended; a changeover means an odd game count) | Changeover gap heuristic in `scoring/games.py`. Server/side detection not built |
| Celebration / frustration cues (fist pump, racket drop, "c'mon") | Vision + audio | Weak prior only. Never decides alone | Not built |

**Decoder (HMM / constrained Viterbi).**
- **State:** sport and format, set, games, points (or tiebreak points), serving side, server within the team (doubles order), ends, and flags (no-ad/golden point, tiebreak, match tiebreak, pickleball server 1/2, side-out vs rally scoring).
- **Transitions:** the exact rules, plus small-probability "missed point" and "phantom point" transitions so point-segmentation errors (we currently produce 152 segments for 101 real points) don't break the chain.
- **Emissions:** the per-point winner likelihood, plus state observations (server identity and side, changeovers, spoken scores, and the optional final score as an end constraint).
- **Output:** the best score sequence with per-point posteriors. One wrong point makes later observations contradict it (the wrong server at the next game, the wrong deuce/ad box, a spoken "15–30" that's impossible), so the decoder flips the cheapest point to fix it.
- Re-decode on every new point when live. Run a full forward-backward pass post-match.

**One rules engine, three rule sets** (`SportProfile.rules`; every option is configurable at match setup, with defaults by region):

| | Tennis | Padel | Pickleball |
|---|---|---|---|
| Game scoring | 15/30/40, advantage or **no-ad** | Advantage, **golden point** (no-ad, receiving pair picks the side), or **Star Point** (FIP 2026: two advantages, then a deciding point; [FIP](https://www.padelfip.com/2025/12/between-innovation-and-tradition-introducing-the-star-point-the-scoring-system-that-appeals-to-everyone/)) | **Side-out** to 11, win by 2 (15/21 options); only the serving side scores. **Rally scoring** variant (2026 provisional rule: a point every rally, including the receiver winning game point; [USA Pickleball change doc](https://usapickleball.org/docs/rules/USAP-Rulebook-Change-Document.pdf)) |
| Sets / tiebreaks | Tiebreak at 6–6 (serve 1-2-2…, change ends every 6 points), 10-point match tiebreak | Same as tennis, with an optional third set without a tiebreak | Best of 1/3/5 games. Ends switch at 6 in the deciding game (side-out to 11) |
| Server rotation (doubles) | Serve alternates teams each game; order within a team is fixed per set | Same as tennis. Serves start from the right and go diagonally | **Server 1/2:** both partners serve before side-out, except the first serving team of the game, which starts at "server 2" ("0-0-2"). The server switches sides after each point won. Spoken score = server score, receiver score, server number |
| How a rally is lost (the outcome classes the decoder uses) | Ball out, into the net, double bounce, double fault | Ball hits the opponent's glass/mesh **without bouncing first** (lost); **bounce then any wall is legal**; ball hits your own mesh or floor after your hit (lost); double bounce; serve: fault if it bounces in the box then hits the **mesh** before the second bounce, or if struck above the waist | Out, net, double bounce. **Kitchen fault:** volleying with a foot in the zone or on its line, including momentum after the volley. **Two-bounce fault:** volleying the serve or the return. Serve fault (not diagonal, lands in the kitchen including the line) |
| Extra observations | Changeover after odd games | Same, plus the receiver-side choice on golden/Star point (observed from positions) | **Spoken score before each serve** by convention: a very strong speech signal. The server's side (right on an even score in side-out) is directly observable |

Wall-aware outcome detection for padel needs the enclosure model (§2.2) and the glass/mesh audio classifier. Kitchen faults need foot keypoints vs the kitchen line at volley contacts, and are only labelled as the cause when confidence is high (otherwise "unknown error").

**Low-confidence fallback.** If the posterior is under the threshold (start at 0.9, tune on eval), the point goes to confirmation:
- **Live:** a watch/phone haptic plus a two-button tap (Us / Them) in the pause before the next serve, defaulting to the decoder's best guess if ignored.
- **Recorded:** a post-match review queue showing a 5-second clip per unsure point, sorted by how much it changes the score.
- A user correction is a hard observation, and the decoder re-runs, so one tap can fix a whole game.

**Targets** (on held-out, hand-labelled matches, per sport):

| Metric | v1 target | Later |
|---|---|---|
| Point-winner accuracy on points we *don't* ask about (auto-scored) | ≥0.98 | ≥0.99 |
| Points needing confirmation | ≤10% | ≤5% |
| Overall point-winner accuracy after confirmations | ≥0.995 | 1.0 |
| Game and set score correct at every changeover, no final-score input | ≥90% of matches | ≥97% |
| Same, with the final score entered (SwingVision's setup) | 100% final score, ≥0.97 per point | n/a |
| Taps per 100 points (live) | ≤10 | ≤5 |
| Point segmentation (segments ↔ real points) | Recall ≥0.98, precision ≥0.97 | n/a |

**How we measure (17 Oct match first, then ≥3 more matches per sport):**
1. **Ground truth:** hand-label the winner and server of each of the **101 points** in `/workspace/swingvision/shots.xlsx` from the 4K video (~1 h, Label Studio). SwingVision's winners are **not** ground truth. Replaying them reproduces all 15 game scores (0 inconsistencies), but they were fitted to a typed-in final score, and 16 of 72 disagree with SwingVision's own last-shot In/Out.
2. **Align** our points to labelled points by time overlap (start within ±3 s); report missed and extra segments.
3. Report, for **us and SwingVision side by side:** point-winner accuracy (all points and auto-scored only), confirmation rate, game scores correct at each changeover, and a confusion breakdown by how the point ended (out / net / winner / double fault / unknown).
4. Run each signal alone (last ball only, speech only, behaviour only), then fused, then fused + decoder, so we can see what each contributes. Add `ocv eval --scoring` for this.
5. **Baseline today:** our score timeline is all "?" (0 recognised callouts, 152 segments vs 101 points). That's the known weakness to fix first.

---

### 2.5 Player identity and efficient ball tracking (Antony, 18 Oct 2026)

> "you should be able to identify in such a way where commonalities can rule out different players' outfits and physical features to identify who's who. and also have a way to follow the ball efficiently. it's a yellow ball that is the same size"

Design only; not built yet. Apache-2.0/MIT code only (no BoxMOT, no Ultralytics).

**2.5.1 Who's who in doubles**

*Detector (v3.3, 02:01):* RF-DETR Nano gives the per-frame player and racket boxes that feed the appearance profiles and assignment below. Racket boxes also help hitter attribution and contact checks. The ball stays on the dedicated TrackNet-style tracker (§2.5.2, §2.6). Labels and datasets live in Antony's Roboflow account. Training runs on the M2 Pro, with Hugging Face paid GPU only if that isn't enough. **The player-ID gate (~wk 9) also checks RF-DETR Nano's on-device latency after CoreML/MLX export.**

| Item | Approach | Acceptance metric |
|---|---|---|
| Player tagging at setup (v3.7, N5) | At setup the user taps each player once on a frame (one tap per player; who is me / partner / opponents). No appearance auto-clustering into identities. After tagging, an appearance descriptor of each *tagged* box (clothing CIELAB histogram, bbox aspect) is used only for frame-to-frame continuity (flag for counsel) | Tagging ≤ 10 s for 4 players; continuity ID ≥ 0.95 of player-frames on 3 matches |
| Assignment | Hungarian algorithm per frame on cost = appearance distance + motion gate (Kalman-predicted court position; infeasible jumps get infinite cost) | ID accuracy ≥ 0.95 of player-frames over a rally (M2 target); ID switches ≤ 1 per 10 points |
| Rule constraints | Teammates stay on the same side between changeovers; sides swap after odd games; doubles serve rotation fixed for the set; receiver on deuce/ad side by score. Used as hard gates on assignment and to fix it after the fact | Server identity accuracy ≥ 0.98 per point; zero assignments that break a side or rotation rule |
| Re-ID after occlusion / net crossings | Hold the track as "lost", re-match on appearance + rules when it reappears; carry `id_uncertain` flag with a calibrated score. Uncertain IDs never feed captions (verify gate) | Re-ID correct ≥ 0.95 after occlusions; flagged-uncertain IDs are wrong ≥ 5× more often than unflagged (flag is informative) |

**2.5.2 Following the ball efficiently**

| Item | Approach | Acceptance metric |
|---|---|---|
| Colour prior (v3.7, N7 flag) | Yellow-green ball mask in HSV and Lab, with per-match auto-calibration from confirmed detections (dusk, clay, indoor light). Used only as a recall aid for the TrackNet heatmap, **never as a clip trigger** (Hudl '986); retire once TrackNet passes | Candidate recall ≥ 0.95 of labelled ball frames inside the ROI |
| Known size (v3.7, N2) | Row-based pixel-diameter bands: expected ball diameter per image row, learned per mount from confirmed detections (no fitted 3D height); reject blobs outside the band (motion blur stretches one axis, so check the minor axis) | False candidates per frame cut ≥ 50 % with ≤ 1 % loss of true balls |
| ROI search (v3.7, N2) | Constant-acceleration Kalman in image pixels (gravity appears as image-y acceleration; no physics/drag model) predicts the next position; search only that window. Bounce handling: on a predicted ground crossing, branch to a reflected trajectory with restitution; racket hits re-seed from the audio onset | Ball visible-frame recall ≥ 0.85 (M3); bounce F1 ≥ 0.85 at ±80 ms |
| Re-acquire | Full-frame TrackNet (MIT, TrackNetV3, fine-tuned on our tennis labels) only when the track is lost for > N frames or confidence drops | TrackNet runs on ≤ 20 % of frames on a typical match |
| Audio fusion | Hit onsets from the audio stage mark contact times: expect a velocity change there, open a wider ROI around the hitter's racket, and confirm the event with two sources | Contact timing within ±80 ms on ≥ 0.90 of labelled hits |

**Expected speedup and how to measure it.** ROI search touches ~5–10 % of pixels and TrackNet runs on a minority of frames, so we expect roughly 3–8× faster ball tracking than full-frame TrackNet on every frame at the same resolution. This is an estimate, not a measurement. Measure on the M2 Pro at full resolution: fps of the ball stage (ROI+re-acquire vs TrackNet-every-frame) on the same clips, plus recall and position error against labelled ball frames via `ocv eval`. Ship only if recall is within 2 points of the full-frame baseline.

**Roadmap (19 Oct, not built): Core ML / Neural Engine export of our own ball tracker.** Export our own ball-tracker U-Net (the heatmap net from PR #17, `feature/ball-tracker`) to Core ML at half precision (FP16) with the Neural Engine as the compute unit, and benchmark it on the M2 Pro against the same model on the GPU (Metal) and CPU: fps at our input size, first-frame latency, and heatmap agreement with the PyTorch model (peak position within 1 px on the held-out 17 Oct clips) before it replaces anything. The idea comes from RallyVision, a public repo with no licence, so we take only the idea and none of its code. They reported 52 fps on the Neural Engine against 18.6 fps on the GPU on an M3 Pro, which we haven't checked ourselves. Using our own network also keeps us clear of the unconfirmed TrackNet checkpoint licence. Things to watch: layers the Neural Engine doesn't support silently fall back to GPU/CPU (check the compute plan per layer), and FP16 can shift the heatmap peak, so the 1 px check is the gate.

---

### 2.5.3 Ball-net assumptions to question (19 Oct; CEO starter list, challenged)

*Goal: optimise detection/tracking for **point-winner calibration** (priority 1), not per-frame F1. Eval harness: `tools/ball_tracker/event_harness.py` (event recall + timing by depth/surface + bad-footage column + latency). Held-out points 51–101 stay clean. N1–N5 hold for US/UK product outputs.*

| # | Assumption (CEO starter) | Keep / change | Evidence (17 Oct tennis; 9 Oct padel where noted) | Action |
|---|---|---|---|---|
| 1 | The ball is a single-frame blob | **Change.** At 30 fps it is often a streak; occluded by players/net/glass | Heatnet already stacks 3 frames + in-model diffs (PR #17). Far contacts are the PW bottleneck | Keep multi-frame input; train a streak/heatmap target, not a point. Do not regress to single-frame YOLO (also AGPL) |
| 2 | One resolution / full-frame downscale is enough | **Change.** Tiny far balls need native pixels | YOLO/full-frame far ≈ 0%; far crop 92% (detector bench). Physics3d held-out SV-3D recall 0.79 with top-6 peaks | Default capture 4K30 on 15 Pro (§3.1); inference = court-ROI / tiles at native res; detector at lower rate + cheap propagation |
| 3 | We need every-frame tracks | **Change.** Score/edit need **hits, bounces, dead-ball** | S6 bounce final-correct was 3/15-class; shot recall 0.79 helps PW less than last-bounce precision | Optimise **event recall + timing (±1 frame)**; audio as hit prior. Per-frame F1 is secondary |
| 4 | Smooth physics between detections | **Change at events.** Hits/bounces/padel glass break smooth motion | 2D filter drops recall to 0.24 when it over-smooths; audio-anchored breaks restore turns (opt `base_audio`) | US: image-space arcs with **forced breaks at audio onsets** (N2). Unconstrained: 3D ODE with bounce joint fit (§2.5.4) |
| 5 | One ball in frame | **False.** Spare balls, other courts, white shoes/lines/lights | Static hard-neg reject (`reject_static`) cuts still blobs; live-ball rule (§2.6) already drops unlinked arcs | Hard-negative set in training + static reject at track time |
| 6 | Train domain = user domain | **Must prove.** Cross-domain or we overfit Ibiza fence cams | 17 Oct fence hard court vs 9 Oct padel glass are different failure modes | Cross-domain eval + correction flywheel + high-confidence physics pseudo-labels (train half only) |
| 7 | On-device budget fits any recent iPhone | **Sized to 15 Pro ANE** (Antony 19 Oct) | Gate D already named 15 Pro-class; base 15 is lite later | Small own heatmap U-Net (non-AGPL), FP16 Core ML, ROI temporal, detector subsampled. Benchmark ms/frame + battery on 15 Pro |
| 8 | Far side is “just harder” | **First-class.** This *is* the PW gap | Far team boxing fixed coverage but hitter cues still ~coin-flip; far depth bin in harness | Measure every metric **by depth**; two-phone near-proxy upper bound ~+SwingVision gap (§2.5.5) |
| **R** | **Good footage is enough** (Antony 19 Oct) | **Reject.** Vamos must work on **really bad recordings** from many people/setups | Existing `benchmarks/robustness.py` covers edit under shake/crop; ball/PW need the same | **Bad-footage split** is first-class in this memo and in `event_harness.py` (below) |

**Bad-footage benchmark (first-class).** Conditions: low/odd angle, low phone height, behind fence/mesh/padel glass, shaky/moving/handheld, night/low light, backlight/sun glare, compression/low bitrate, partial court, zoom changes, mount in frame, wind/crowd audio. Sources: 17 Oct / 9 Oct, other matches under `~/Videos/Video Projects/`, CC BY set (`footage_sources.md`). Gaps filled with **synthetic degradations** on held-out clips (`opencourtvision.robust.perturb.degrade_candidates` + geometric `suite()`). Report **point-winner and event recall per condition**; prefer fixes that hold across conditions (auto court re-calibration on motion, stabilisation, train-time augmentation). Scoreboard gets a **bad-footage** row/column next to Unconstrained / EU / US / SwingVision.

**N1–N5 vs physics3d (plain).** PR #18’s tracker fits a real **3D ODE** (gravity + drag + Magnus) and can emit court-metre trajectories, bounce P(in) and speed. As **product outputs** that violates **N2 / D2** for US/UK builds. Settled (Antony via CEO, 19 Oct): 3D solver + speed live under **§2.5.4 Unconstrained**; US ships **2D-only** image-space tracks. Internal latent 3D that never leaves the module is still too close to '540 G4/G5 for the US artefact — do not package `physics3d` in Vamos US (`scripts/build_variant.py` EXCLUDE_US + denylist).

**Top 3 optimisations (measured; chosen for PW).** Implemented on `feature/ball-net-opt` (stacked on #18); summary numbers only in git:

1. **Top-6 heatmap peaks vs top-1** (`p3` vs `p3_top1`): held-out SV-3D shot recall **0.786 vs 0.446** (+34 pts). Directly feeds last-contact ball presence.
2. **Audio-anchored arc breaks** (`base_audio`): US-safe 2D filter may turn at audio onsets instead of demanding two smooth outliers — targets hit/bounce event timing for S6.
3. **Static hard-negative reject** (`base_hardneg`): drops still spare balls/shoes before arc fit — targets false tracks that poison live-ball and hitter cues.

Cross-check with Antony’s bounce marks (`bounce_labels.json`, private) when present; do not wait on them. Event harness also reports per-depth and per bad-footage condition.

---

### 2.5.4 Unconstrained research track (19 Oct; Antony via CEO)

Best-possible engine **with no patent regard**, mining public competitor patents (SwingVision, Infinity Cube, Maiden, PlaySight, Wingfield, Foxtenn, Sony) for ideas and improving on them. Covers: 3D ball trajectory, two-phone 3D fusion, shot speed, backward-correcting score decoding, motion-based clip boundaries, pose triggers, auto court calibration. **Line calls stay out.**

| Rule | Engineering |
|---|---|
| Separate module | `opencourtvision/research/unconstrained/` (+ design note). Never in the US build |
| CI | `scripts/build_variant.py` EXCLUDE_US includes `opencourtvision/research` and `ball/physics3d*.py`; `ci/us_build_denylist.txt` extended; `scripts/scan_us_build.py` unchanged entrypoint |
| Ship gate | Nothing ships until Legal clears each feature per region |
| Scoreboard | **Unconstrained** column beside EU / US / SwingVision (§2.8.4b). First entry = physics3d best config (SV-3D recall 0.786, bounces/point 0.53, EU-S6-tied 67.3% PW, ~4 ms/frame box) |
| Licence | No AGPL |

---

### 2.5.5 Two-phone recording (design only; does not slow single-phone wk-12)

Optional second phone at the **opposite end**, joined into one edit. Effort ~2–3 agent-weeks after single-phone PW is useful; earliest **~wk 14–16**. Does not block wk 12. Legal clearance: `eu_uk_clearance.md` **§10** (19 Oct). The **Unconstrained** track (§2.5.4) may ignore these switches; shipping builds must encode them.

**Region switches (shipping builds)**

| Concern | US | EU (ex-ES) | Spain | UK |
|---|---|---|---|---|
| Sync | Clock sync over the pairing link (NTP-style on capture PTS) **or** a known chirp matched against a **stored template**. **Never** cross-correlate / window-match the two recordings' audio (Maxon '647/'148) | Clap/tone **cross-correlation OK** | Same as EU for sync | Cross-correlation OK |
| Angle choice | Point rules only (e.g. serving end, audio-decided end). **No** tracked-position / visibility-driven cuts; no class dwell timers; no forced wide cutaways | Same | Same | Same |
| Reframing | Full frame or **fixed calibrated crop** per phone. **No** auto-reframing virtual camera across two phones until ~**May 2030** (Keemotion). §2.4 virtual cam stays single-phone only | Same until May 2030 | Same | Same |
| Device roles | Each phone starts locally. **No** master phone sending record/stop keyed by match/device ID ('943). No command-pulled pre-roll buffer | Same (harmless) | Same | Same |
| Playback filters | **No** play-by-type from tracking (PlaySight '825/'378; E1/E2) | Same | Same | Same |
| Analysis / scoring | Per-view 2D + GBDT/rules fusion OK | Per-view 2D + fusion OK | **Multi-angle video only**, OR fusion with **auto-scoring off** (Foxtenn ES 2680393 step c/e) | Per-view 2D only (D2) |
| Two-view 3D | **None** (Maiden US 12,154,284 + '540/'808) | Allowed **behind a feature flag**; re-check Sony/PlayReplay at grant | **None** (Foxtenn step c) | **None** (Maiden GB) |

**Product sketch (safe path)**
1. Pair over LAN/QR (no match-ID pairing that trips N1). Each phone records on its own start.
2. US fine-sync = clock exchange ± optional template chirp. Non-US may use hit-sound cross-correlation.
3. One timeline; hard cuts at point boundaries; angle from **point rules**, not tracks.
4. Each phone's near half feeds 2D PW features; fuse with rules/GBDT. No line calls.

**Upper-bound far-side gain (simulation):** 17 Oct majority ≈ 59%, SwingVision ≈ 83%. If a far phone made far evidence SV-quality, PW upper bound ≈ **83%** (~+24 pts vs majority, ~+16 vs EU S6 67%). Measure once paired captures exist.

---

### 2.5.6 Match-state classifier for one-tap recording (priority 2, after PW)

*Antony / CEO 19 Oct. Top priority after point-winner calibration. Closely tied to PW: one-tap recording must keep **real points** and drop casual play.*

**States:** `{warm_up, match_point, between_points, changeover, break_casual, post_match}`. Product gate: keep `match_point` for the edit; reject the rest. **False reject of a real point ≈ 0** (worse than an extra clip).

**Cases:** warm-up; rallying while a player is away (2 of 4 hitting); hitting after the match ends. Labels: 17 Oct fixture has **101 point + 65 non_point** (CEO cited 42/145 — we eval on the committed fixture counts; reconcile if a narrower non-point subset is intended). Also test on 9 Oct padel.

**CEO signals — challenged + measured (17 Oct, with prelabels contacts; `benchmarks/results/matchstate_17oct.json`):**

| Signal | Challenge | Measured alone (point recall / non-point reject / taps/100) |
|---|---|---|
| Serve ritual | Needs toss/receiver pose; pause+first-hit proxy over-keeps feeds | Weak alone without pose |
| Formation (all 4 in doubles) | Blocked on player-ID gate; dur+hits proxy | **0.881 / 0.538 / 41.6** best single proxy today |
| Server rotation | Circular with PW/score; soft prior only | server_known keeps everything (1.0 / 0.0) |
| Cooperative rhythm | Good warm-up rejector but kills real points if used alone | 0.614 / 0.754 / 54.5 — too many false rejects |
| Between-point / changeover | ≥60 s gaps precise but rare | 0.921 / 0.215 / 58.4 |
| Audio callouts | Historically ~0 recognised on 17 Oct; still worth KWS | not yet informative |
| Score / post-match | After decoded match end → post_match; needs working decoder | score_state 0.941 / 0.062 / 66.3 |

**US model:** rules + ridge/GBDT over hand features (`opencourtvision/matchstate/`, N1–N5). Unconstrained may add pose/Viterbi. **v0 keep-gate (recall-biased rules):** point recall **0.98** (2 false rejects), non-point reject only **0.03** — safe but not yet useful. Next: fuse formation proxy + warm-up cover + post-match with a recall floor ≥ 0.99, then padel 9 Oct.

**Scoreboard row (§2.8.4b):** Match-state keep-gate — non-point reject %, false-reject points (count), taps/100.

**Priority order (CEO, 19 Oct):** (1) point-winner calibration → (2) this classifier → (3) tracker opts + bad-footage + Unconstrained column → (4) two-phone note.

---

### 2.6 Live-ball rule (ball tracking)

Ball tracking counts **only the live ball**. A live ball is (a) in flight on an image-space quadratic arc (constant image-y acceleration within a per-row band; v3.7 N2: no gravity/drag physics fit), or an image-space bounce/wall rebound, (b) linked to a contact, meaning an audio onset plus a hitter's pose/racket near the start of the arc, and (c) on *our* court, meaning the arc's ground track lies inside our court/enclosure model plus a margin. Ignored: balls lying on the ground or in pockets, balls being bounced before a serve (except the padel/pickleball serve bounce in its own window), balls rolling or flying in from neighbouring courts, and balls in feeders or hands. A candidate track that never links to a contact on our court is dropped before it reaches point segmentation, the reel camera or scoring. **Acceptance:** stray-ball false tracks ≤ 1 per 10 points on labelled multi-court footage (padel and pickleball clubs especially). Live-ball recall on contacts stays within 1 point of the unfiltered tracker.

---

### 2.7 Built-in AI assistant (correct and tag shots and points): architecture

**Role.** A chat or voice helper on the match screen ("that was a backhand volley, not a forehand", "tag all my lobs", "who won point 37?", "go to the break point in game 7"). It's a controller over the match timeline. It isn't a source of facts. **Scheduled for v1.1.** v1 ships tap-based corrections, which use the same edit API.

**(1) Model choice**

| Option | Latency | Privacy / offline | Cost | Fit |
|---|---|---|---|---|
| **Apple Foundation Models (on-device, ~3B, 2-bit)** | Low, no network | Data stays on the phone. Works offline | $0 marginal. No app-size increase (it's in the OS) | Built-in guided generation (`@Generable`) and tool calling. **4,096-token context** and not built for reasoning ([WWDC25](https://developer.apple.com/videos/play/wwdc2025/286/)), so we keep the prompt small and use tools for everything. Only on Apple Intelligence devices (iPhone 15 Pro and later). Apple also offers its server model via Private Cloud Compute with 32K context ([WWDC26](https://developer.apple.com/videos/play/wwdc2026/319/)); terms and limits still to be checked |
| Small open-weights model (3–4B, 4-bit) via MLX (Mac) / llama.cpp (iOS, Android) | Medium on the phone, plus heat | On device, offline | $0 marginal, but a **~2 GB download** and RAM pressure while video analysis runs | Works on Android and older iPhones. We own updates and evaluation. Check each model's licence (Apache/MIT only) |
| Cloud API (small model) | ~0.5–2 s per turn, network required | Timeline data (event JSON, not video) leaves the device. Needs consent, a DPA, EU data residency where offered, and no-training terms | ~$0.01–0.5 per user per month (below) | Best language understanding, including mixed EN/ES voice input |

**Recommendation:** on-device first (Apple Foundation Models where available), with an **opt-in cloud fallback** for unsupported devices or hard queries. Voice uses Apple on-device speech. The assistant only ever sees event JSON, never video frames.

**(2) Tools: every edit is a structured, reversible command.** Read tools: `get_point(id)`, `list_events(filter)`, `get_score(at)`, `search(query)`. Write tools: `relabel_shot(event_id, field, new_value)`, `set_point_winner(point_id, side)`, `set_point_bounds(point_id, start, end)`, `tag(target_id, tag)`, `untag`, `exclude_from_reel(point_id)`. UI tool: `seek(t)`. Write tools return a typed `Edit{edit_id, target_id, field, old, new, actor:"assistant", turn_id, ts}`, appended to an edit log (event sourcing). The UI shows each edit as a chip with **Undo**. Edits that touch more than one target (bulk tagging, score changes) need a confirmation tap before they apply. The model never writes free text into labels: values are validated against the sport's label schema (`labels/schema.py` rules), and invalid ones are rejected.

**(3) Grounding.** Answers about the match are built from tool results only, and they cite event or point IDs that the UI turns into tappable links. Stats are computed by code (`get_stats`), never generated by the model. If the cited events are unverified or below the confidence threshold, the answer says "unsure" and offers the clip. An answer with a claimed number but no tool call behind it is blocked by a post-check.

**(4) Corrections become training data.**
- Each user edit becomes a label with provenance: `{source: user|assistant-confirmed, user_id_hash, model_version, original_confidence, ts}`.
- Relabels become negative/positive pairs. Highlight picks and reel A/B choices become **preference pairs** for the highlight ranker (`highlight_algorithm.md` §7).
- **Active learning:** after each match, ask **at most 3–5 questions**, choosing the shots and points that are lowest-confidence and most informative ("Was this a volley? [clip]"). This fits with the scoring review queue (§2.4).
- **On-device personalisation:** per-user calibration (handedness, player appearance, the user's padel-shot vocabulary) and small adapters stay on the phone. This is always allowed and is never uploaded.
- **Pooled retraining** happens **only with explicit opt-in** (off by default, separate from the terms of service, revocable, with deletion on request). Uploads are event labels plus short clips, never full matches unless the user chooses. Label quality controls: per-user agreement scoring against model and peer labels, down-weighting of noisy users, and a held-out set labelled by us only.

**(5) Cost per user per month** (**estimate**). Assumptions: an active user analyses 4 matches/month with 15 assistant turns per match (60 turns). Each turn ≈ 8k input tokens (system prompt and tool schemas, mostly cacheable, plus tool results) and 0.6k output tokens, so ≈ 0.48M input + 0.036M output per month. Heavy user = 3×. Prices checked 18 Oct 2026, standard tier, no caching discount:

| Option | Price (per 1M in / out) | Active user / month | Heavy user |
|---|---|---|---|
| Apple Foundation Models on-device | $0 | **$0** | $0 |
| Open-weights via llama.cpp/MLX | $0 (battery, ~2 GB download) | **$0** | $0 |
| Gemini 2.5 Flash-Lite ([pricing](https://ai.google.dev/gemini-api/docs/pricing)) | $0.10 / $0.40 | **≈ $0.06** | ≈ $0.19 |
| OpenAI gpt-5-nano ([pricing](https://developers.openai.com/api/docs/pricing)) | $0.05 / $0.40 | **≈ $0.04** | ≈ $0.11 |
| OpenAI gpt-5-mini | $0.25 / $2.00 | **≈ $0.19** | ≈ $0.58 |
| OpenAI gpt-5.4-mini | $0.75 / $4.50 | **≈ $0.52** | ≈ $1.57 |

Cloud voice transcription would add cost; we use Apple on-device speech instead. Google now steers new projects from 2.5 Flash-Lite to newer Flash-Lite models whose prices I didn't check. Even a mid-size cloud model costs under about $1.60/month for a heavy user, so cost doesn't decide this. Privacy and offline use do.

**(6) Risks.**
- **Hallucinated edits:** mitigated by typed tools, schema validation, a confirmation tap for bulk or score edits, undo, and an edit log. Target: 0 unconfirmed multi-target edits and ≥ 0.98 intended-edit accuracy on a 200-command test set per sport.
- **Label noise from users:** provenance, agreement scoring, down-weighting, never training on unconfirmed assistant edits, and our own held-out sets.
- **Privacy:** GDPR (Spain/EU users). Lawful basis is consent for uploads, with a DPA and EU residency for any cloud LLM. Footage shows other people (opponents, bystanders), so pooled uploads need the other players' consent or blurring. **Children:** junior players are common in all three sports. Under GDPR Art. 8 the age of digital consent in Spain is 14 (Spanish data-protection law LOPDGDD). Under-14 accounts get no uploads and no cloud assistant; for US users, COPPA applies under 13. Counsel to confirm.

---

### 2.8 Patent-aware tracking design: beat SwingVision, stay clear of three patents (v3.6; CEO for Antony)

*This is engineering design intent only. It is **not** a legal conclusion and not a freedom-to-operate opinion. "Touches" means our design has a feature that resembles a claim element; it says nothing about infringement. Counsel decides. I read the claims on Google Patents on 18 Oct 2026; the element lists below are my paraphrase.*

#### 2.8.1 Independent claims and their elements

**US 11,893,808 B2 (SwingVision; active, adjusted expiry 2041-07-21).** Independent claims are 1 (mobile device), 10 (system, single camera) and 16 (method).
- **E1:** a camera (mobile device or single camera) captures a 2D image/live video showing part of a *reference visual feature* (e.g. court lines) and part of an *object of interest*.
- **E2:** a **neural network trained to extract or recognize a 3D property** of the object within the 3D space of the event.
- **E3:** it does so **by correlating the arrangement of the object's pixels and the arrangement of the reference feature's pixels** to that 3D property.
- Dependent claims of note:
  - 5/12: the 3D property relates to a *scoring* event;
  - 6/13: a statistical event;
  - 8/9: 3D location or 3D motion;
  - 20: trained on 2D images plus 3D measurements.

**US 10,467,478 B2 (Infinity Cube; active to 2037-08-09; the family has US litigation, S.D. Cal. 3:22-cv-00547).** Independent claims are 1 (method), 18 (medium) and 19 (system).
- **F1:** a mobile device with a camera generates images of a real space containing an object.
- **F2:** the object's position is tracked **at a control device**, from images received from the mobile device.
- **F3:** the control device monitors the position for an **event conforming to a rule** (rule + position in real space).
- **F4:** an indication that the event was detected is generated.
- **F5:** **on receipt of a transmit command, the mobile device sends the control device a *buffered* set of images captured during a buffer time before the command.**
- Dependent claims of note:
  - 2–4: map image coordinates to real coordinates, compute a trajectory, find the impact or hit point;
  - 6: mask, noise and movement filters;
  - 12: speed;
  - 13: user-adjusted system-generated court lines;
  - 16: bounce in/out statistics;
  - **17: automatically update a displayed score on a scoring event.** Claim 17 depends on claim 1, so it carries F5. *Correction to §7 #5, which listed claim 17 as if it stood alone.*
- *The continuation US 11,048,943 B2 has not been read. Flag for counsel.*

**US 11,615,540 B2 (Maiden AI; active, anticipated expiry 2042-04-27).** Independent claims are 1 (method), 7 (method, broadest) and 17 (system).
- **G1:** input video from a camera (claim 1: a single camera of a user device, with a ball "being thrown").
- **G2:** a **camera projection matrix mapping 2D pixels to a 3D representation**. Claims 1/9/20 generate it from at least 2 points with a fixed dimensional relationship, per frame or keyframe in claim 1.
- **G3:** candidate 2D ball image locations found with a neural network or a computer-vision algorithm.
- **G4:** an **optimization using a 3D ball physics model** + the projection matrix + a subset of the candidates, producing a **3D track**. Claim 1 adds inlier detection.
- **G5:** the **3D track is provided to a user device** (claim 1 adds metrics; claim 17 a graphical representation on a display).
- Dependent claims of note: 6/16 (bounce, spin, swing, air resistance), 14 (30 fps), 15/18 (metrics overlaid).
- *Sibling: the multi-camera US 12,154,284 B2. Not read; flag for counsel.*

#### 2.8.2 Our stages × claim elements (T = touches, P = partial, N = no)

**Readings:**
- **A:** the design in this memo up to v3.5.
- **B:** after the design-arounds in §2.8.3.

| Stage (current source) | E1 | E2 | E3 | F1 | F2 | F3 | F4 | F5 | G1 | G2 | G3 | G4 | G5 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **Ball detection** (engine-v2 `ball/`: TrackNetV3 2D heatmap, ROI/Kalman, size + court gates, live filter; 2D image-space quadratic windows) | T | N | N | T | P¹ | N | N | N | T | P² | T | N | N |
| **3D / bounce, A** (§2.1 plan: "in-air height and speed from a physics fit (gravity + drag)"; speed "from the fitted 3D track") | T | N | N | T | P¹ | P | P | N | T | T | T | **T** | **T** |
| **3D / bounce, B** (engine-v2 as built + D2: bounce = 2D trajectory break + audio, position by z = 0 homography, no 3D track) | T | N | N | T | P¹ | P | P | N | T | P² | T | N | N |
| **Court mapping / calibration** (14-keypoint net + RANSAC homography; `Calibration(H, K, dist, …)` self-calibration; 4-tap fallback) | T | N | N | T | N | N | N | N | T | **T** | N | N | N |
| **Shot / event detection** (audio onsets + wrist speed + ball direction change; RF-DETR Nano 2D boxes; 2D pose) | T | N | N | T | P¹ | P | P | N | T | N | P | N | N |
| **Final-ball outcome, A** (wk 5 "final-ball outcome classifier", architecture not fixed) | T | **P³** | **P³** | T | P¹ | T | P | N | T | P | T | N | N |
| **Final-ball outcome, B** (D3: calibrated model over geometric features) | T | N | N | T | P¹ | T | P | N | T | P² | T | N | N |
| **Score updates** (`scoring/decoder.py`: rules HMM/Viterbi + forward-backward over fused evidence, anchors, taps; overlay = decoded path) | N | N | N | T | P¹ | P⁴ | P | N | N | N | N | N | N |
| **Highlights** (`story/ranking.py` audio/rally features; `reel/` 2D ball-follow camera; favorites by timestamp) | N | N | N | T | N | N | N | **N⁵** | N | N | N | N | N |

**Notes:**
1. Analysis runs on the same phone that recorded. Whether one phone counts as both the "mobile device" and the "control device" is a question for counsel.
2. The ground homography (2D↔2D plane) and the height-lifted gating planes resemble G2. K/pose in `Calibration` is a full projection. This is unavoidable; it's neutralised only if G4/G5 stay absent.
3. A CNN that takes frames (ball + court lines) and outputs in/out would read on E2/E3 (the '808 spec lists "landing outside a service court" as a 3D property).
4. Final-ball in/out is one evidence term inside a global decode. The score isn't updated directly by a detected event, it's editable, and it's confirmed by taps.
5. N as long as no live "challenge"/"like" from a watch or second device pulls buffered video (D5).

**Clean already:** highlights; score updates (no F5, no 3D, not event→score); shot/event detection; and engine-v2 ball detection *as built*, which uses only 2D image-plane fits and no 3D track.

**Touching (reading A):** the *planned* 3D physics fit and 3D-track speed against '540 G4/G5; the planned final-ball classifier, if pixel-based, against '808 E2/E3; and court calibration against '540 G2, which is unavoidable and neutralised by D2.

**The CEO's example design-around would move us *toward* '540.** A single-camera physics trajectory fit with drag and spin, bounce found as a discontinuity, is close to claim 7/17 element for element (G2 + G3 + G4, plus claim 6/16's spin and air resistance) once the 3D track is shown or used for metrics. It does avoid '808 E2/E3. Design intent: avoid G4/G5 entirely in v1.

#### 2.8.3 Design-arounds (each also aims to be more accurate)

- **D1 (v3.9, replaces the global-decode D1 in BOTH builds): forward-only scoring.** Design intent: avoid the Wingfield EP 3834171 B1 / US 11,908,190 B2 elements of retroactive score correction (backward scoring over a tree of probability-weighted candidate scores). This follows Legal's rules of 18 Oct, 05:06:
  - Each point is decided **once, when it ends**, from that point's live cues. These are the winner likelihood fused from ball track, hit audio and in-point voice, plus p_point. Ball tracking may be used here.
  - Uncertain cues inside one point may be weighed before the commit. After the commit the point is frozen.
  - The engine keeps **one committed score state**: no tree, beam or set of alternative histories, no hindsight smoothing, no Viterbi backtracking.
  - Corrections come only from the user, by tap or voice. The score from that point on is then replayed deterministically through the rules, and no other winner is re-chosen.
  - Low-confidence points prompt the user before the commit.
  - Code:
    - `scoring/forward.py` (`ForwardScorer`), `scoring/rules.py` (shared state machine) and `scoring/engine.make_scorer`;
    - the whole-match decoder (`scoring/decoder.py`, `variants/full/scoring_global.py`) is a switch kept for a possible EP opposition (deadline ~15 Jan 2027). It is not packaged into Vamos US and is off by default in the full app (`Profile.scorer="forward"`).
  - Results and Legal questions: §2.8.9.
- **D2. Ground-contact-only geometry, with no 3D ball track.** This replaces the §2.1 rows "3D from one camera" (in-air physics fit) and "Speed (fitted 3D track)".
  - **Bounce:** a break in the 2D *image-space* trajectory (velocity reversal + curvature jump), fused with an audio bounce onset. Sub-frame timing comes from intersecting the two image-space segments.
  - **Bounce position:** the z = 0 ground homography, which is exact for a ball on the ground, with σ propagated (§2.3). Hit position comes from the hitter's ankle midpoint on the homography.
  - **Speed:** v1 shows none. If it's ever wanted, a 2D "average ground speed" (hit-to-bounce ground distance ÷ flight time) is a counsel question first.
  - **Overlays:** 2D image-space trails only.

  Design intent: avoid '540 G4 and G5. *Accuracy:* for in/out, the bounce position is all that matters. z = 0 is the least-biased single-camera estimate; a drag/spin fit adds model error at exactly the far end where ball pixels are fewest. Audio + 2D break timing improves the bounce instant (~±8 ms vs ±16 ms frame quantisation at 60 fps, estimate).
- **D3. Neural networks output only image-plane or audio quantities.** That means 2D heatmaps, boxes, keypoints and audio classes. Every court-frame or 3D property (in/out, depth, speed, height, winner) comes from explicit geometry + rules + calibrated statistical models over those features.
  - The wk 5 final-ball outcome model is therefore a calibrated logistic/GBDT over: bounce court coordinates and σ, net-plane stop, double bounce, next-serve side and walk-off behaviour.
  - No end-to-end video→outcome network, and no training on 3D measurements.
  - The ball net is trained on 2D labels only; the court net outputs court keypoints only.

  Design intent: avoid '808 E2/E3 (and claim 20). *Accuracy:* explicit-σ geometry calibrates per mount and degrades gracefully on badly mounted cameras, a stated requirement. A pixel-level outcome net trained on our small data would not.
- **D4. Multi-frame court bundle:** a homography refined over many frames (line tracking, drift epochs, §5 of the scoring design) rather than a single keyframe. Keypoint error drops from ~1–2 px to ≲0.5 px (estimate), which cuts the far-baseline σ roughly in half (§2.3). Design intent: G2 stays (it can't be avoided), but it's never combined with G4.
- **D5. One device, no command-triggered buffered transfer.**
  - Analysis runs on the recording phone after the match.
  - A watch or second phone sends only *timestamp markers* (favorite, challenge-to-review), stored in the capture phone's own log; no video moves in response to a command.
  - Cloud upload is a user-started upload of the finished file from that same phone, with no rolling pre-trigger buffer.
  - Best-point push sends rendered clips after analysis.

  Design intent: avoid '478 F2/F5.

**Ranking:**

| Rank | Design-around | Expected winner-accuracy gain (estimate) | Distance from claim elements | Cost (agent-days) | Effect on iOS wk 12 |
|---|---|---|---|---|---|
| 1 | D1 (v3.9: forward-only + taps; global decode is a full-app switch, off) | v3.9: forward-only costs accuracy: sim 0.88 first call vs 0.98 global; see §2.8.9 | *v3.7:* not a patent lever (Legal); '478 rests on D5 | 0 extra (built; rest already in wk 5–9) | None |
| 2 | D3 2D-only nets + geometric outcome model | Moderate: +1–3 pts via calibration and mount robustness; fewer confident errors | High ('808 E2/E3 absent) | 1–2 (design rule, output-head check in CI, review checklist) | None |
| 3 | D2 ground-contact-only geometry | Small–moderate: +0.5–1.5 pts, on the points decided by a close final ball | High ('540 G4/G5 absent) | 3–4, offset by dropping the planned physics fit (~2–3) → net ~+1 | None |
| 4 | D4 multi-frame court bundle | Small–moderate: far-end bounce σ about halved | Low (G2 stays) | 3–5 (mostly already in scoring-design §5) | None if kept in §5 |
| 5 | D5 single-device, markers only | None (neutral) | High ('478 F5 absent) | 0.5–1 | None |

**Total new work:** ~5–8 agent-days, roughly 3 of them offset by work we drop. **The week-12 iOS plan doesn't move.** What we give up: no 3D ball track, no height and no speed number in v1. The memo never made speed a v1 promise; the §2.1 "Speed" row is now deferred pending counsel.

#### 2.8.4 Yardstick: Antony's 17 Oct labels (read-only)

`private_labels/2026-10-17_doubles.labels.json`:
- **Contents:** 145 segments, of which 101 are points and 42 non-points, all winners labelled by Antony; the final score is 6-1 6-2.
- **What SwingVision gets right:**
  - 95 of the labelled points carry SwingVision's winner, imported via `make_seed.py`.
  - **76/95 agree = 80.0%** (Wilson 95% CI 70.9–86.8%). That confirms the reported ~80%.
  - SwingVision has no point at all for 6 real points (and one SwingVision point maps to a non-point). Counting the misses as wrong gives **76/101 = 75.2%** (CI 66.0–82.6%).
  - Its errors lean towards team A: 12 times it said A and B won, 7 times the reverse.
- **Caveat:** the SwingVision→segment mapping is time-based, so a few disagreements could be alignment errors, not SwingVision errors.
- **Our real-footage winner accuracy on this match is being measured by another worker, so none is quoted here.** The bar is **> 80% fully automatic** and **≥ 99.9% with asks**.

#### 2.8.4b Eval scoreboard vs SwingVision (18 Oct, 17 Oct labels; regenerate with `benchmarks/scoreboard.py`)

> **Forward-only now applies to BOTH builds (PR #12, Wingfield):** each point is committed once and only user edits change it. So **"EU unaided ≥ 98%" means first-call accuracy**, with no backward re-inference in either build.

**Truth:** Antony's 101 labelled points (`private_labels/`, not committed).
- **SV boundaries:** SwingVision's exported clips were located in the raw video by audio cross-correlation (97/97 clips, monotonic, median r = 0.92).
- **Serve and last-contact times:** SwingVision shot *times* snapped to our audio hits.
- **Bias:** 65/101 labelled boundaries are our shipped segmenter's seeds left untouched, so the "vs labelled segment" row flatters ours. The serve/celebration/dead-time rows don't depend on that.
- **SV baseline cross-check:**
  - Recall: 95–97/101 found (§2.8.4 time map; clip overlap).
  - Winner accuracy: 80–83% (76/95 in §2.8.4; 83/100 here).
- **US and EU columns are identical today:** same segmenter, no auto winner.
- **PR #12 segment log (not in the table):** 0.911/0.613 default, 0.931/0.639 with motion cues (§2.8.7b).
- **Milestones:** wk 0 ≈ 19 Oct 2026.

| Stage | SwingVision | Ours now, US build | Ours now, EU build | Target | Milestone |
|---|---|---|---|---|---|
| Point detection: recall / precision | 97/101 = 96.0% / 100% | 88/101 = 87.1% / 57.9% | 87.1% / 57.9% | ≥ 98% / ≥ 97% | Gate E, wk 5 (~23 Nov) |
| Boundaries vs labelled segment (signed mean; median \|err\|) | start +6.4 s (3.5), end −5.5 s (2.1) | start +0.5 s (0.0), end +1.0 s (0.0) *(seed bias)* | same | \|err\| ≤ 1 s | Gate E, wk 5 |
| Cut-off serves (clip starts < 0.5 s before contact) / cut-off celebrations (ends < 1.5 s after last contact) | 1 / 0 of 97 | 3 / 10 of 88 | same | 0 / ≤ 1% | Gate E, wk 5 |
| Dead time per point (outside serve − 2 s … last contact + 3 s) | 0.2 s (clip 9.1 s) | **12.8 s** (clip 22.6 s) | same | ≤ 1 s | Gate E, wk 5 |
| Non-points in the points reel | 0 of 97 | **64 of 152** (40 on faults/lets) | same | ≤ 2% (MD) | Gate E, wk 5 |
| Winner accuracy, unaided (first call) | 83/100 = 83% (82% of 101) | n/a: no vision winner yet | n/a | ≥ 98% EU, first call | Gate S, wk 12 (~11 Jan 2027) |
| Score shown correct on overlays (before each point) | 69/100 = 69% | n/a: editable score | n/a | ≥ 98% EU, first call | Gate S, wk 12 |
| Taps per 100 points to reach 99.9% | no confirm flow: review all ~100, fix ~18 | 100 (every point tapped) | 100 | ≤ 5 US (forward-only) | Gate S, wk 12 |

**After: smart dead space (PR #13, draft, not merged; details §2.8.7c, §2.8.7d).**
- **Matching (18 Oct):** clips are now matched to points by the played window, serve − 0.5 s to last contact + 0.5 s, instead of the labelled span. A label that wraps an earlier fault no longer pairs the fault clip with the point and then counts the real rally clip as a non-point. Use `--matcher label` for the old numbers.
- **Halves:** tune = points 1–50, test = 51–101.
- **v4.1 defaults:** 0.8 s fault lead-in; US motion gate on (keep/drop only).
- **v4.2 (18 Oct):** v4.1 plus rally chaining, with the pause between chained runs skipped by a jump cut. Audio only. On by default.

| Row (all · tune · test) | Recall / precision | Cut-off serves / celebrations | Dead time per point | Non-points |
|---|---|---|---|---|
| SwingVision | 96.0 / 100 · 94.0 / 100 · 98.0 / 100 | 1 / 0 | 0.2 s | 0 of 97 |
| Shipped (before) | 85.1 / 56.6 (was 87.1 / 57.9) | 1 / 9 (was 3 / 10) | 12.4 s (was 12.8) | 66 of 152 (was 64) |
| PR #12 US | 91.1 / 61.3 (was 92.1 / 62.0) | 0 / 8 (was 3 / 8) | 11.4 s | 58 of 150 |
| **v4.2 US, gate on (default)** | 87.1 / 66.2 · 90.0 / 73.8 · 84.3 / 59.7 | 6 / 6 · 1 / 3 · 5 / 3 | **5.9 s** · 5.0 · 6.8 | 45 of 133 |
| v4.2 US, audio only | 88.1 / 61.0 · 92.0 / 68.7 · 84.3 / 54.4 | 6 / 6 | 5.8 s | 57 of 146 |
| v4.2 EU (motion cues, no tracks yet) | 85.1 / 66.2 · 88.0 / 73.3 · 82.4 / 60.0 | 8 / 5 · 2 / 3 · 6 / 2 | 6.0 s · 5.2 · 6.9 | 44 of 130 |
| v4.1 US, gate on | 83.2 / 65.6 · 86.0 / 72.9 · 80.4 / 59.4 | 6 / 7 · 1 / 3 · 5 / 4 | **5.8 s** · 4.7 · 6.9 | 44 of 128 |
| v4.1 US, audio only | 84.2 / 59.4 · 88.0 / 67.7 · 80.4 / 52.6 | 6 / 7 | 5.7 s | 58 of 143 |
| v4.1 EU (motion cues, no tracks yet) | 81.2 / 64.1 · 84.0 / 71.2 · 78.4 / 58.0 | 8 / 6 · 2 / 3 · 6 / 3 | 5.9 s · 4.9 · 7.0 | 46 of 128 |
| *v4.0 US, old label matcher (for reference)* | *91.1 / 64.3* | *9 / 15* | *7.0 s* | *51 of 143* |

**What the new matcher moved:**
- SwingVision's row did not change.
- Our smart builds:
  - recall fell 6–7 points;
  - cut-off celebrations halved (15 → 7);
  - cut-off serves fell (9 → 6).

  The old matcher had credited fault and pick-up clips as "points" that cut off the real rally. Those clips now count as misses or non-points, which is the honest view.
- Shipped and PR #12 rows: each moved by about 1–2.
- Dead time: 7.0 → 5.8 s. About 0.6 s of that is the shorter fault lead-in.

**Top auto-edit levers by expected gain (from these errors):**
1. **Clean boundaries.** Snap each clip to serve − 2 s … last contact + 3 s.
   - Removes ~12.8 s per point: 18.8 min of a 45.4 min points reel (41%).
   - Keep cut-off serves at 0 (we have 3) and celebrations at ≤ 1% (we have 10).
   - The audio hits needed already exist, so this is the cheapest big win.
2. **No non-points in reels.**
   - 64 non-point clips, 12.3 min (27% of the reel); 40 of them are faults or lets.
   - Fixes: a fault/let audio classifier plus the PR #12 fault attach.
3. **Correct overlay scores.**
   - Shown on all 101 points, but blocked on a vision winner. SwingVision manages 69% here.
   - Under forward-only, one wrong commit stays wrong until edited, so first-call winner accuracy is the whole game.

**Cost of the design-around (forward-only vs whole-match decoder), 18 Oct, PR #12 / v3.9.** Evidence for the Wingfield opposition decision (decide by early Dec; EPO opposition deadline ~15 Jan 2027).

| | Forward-only | Decoder |
|---|---|---|
| Sim (101 pts): first-call accuracy | 0.88 | 0.98 |
| Sim: score shown correct | 0.14 | 0.98 |
| Sim: taps per 100 points for 99.9% | 92 (80 with suggestions; 62 with stronger evidence + 1 anchor) | 10–24 |
| Real 17 Oct: first-call accuracy | 82% | 81% |
| Real 17 Oct: taps per 100 points for 99.9% | 143 (144 with suggestions) | n/a: no per-point confidence yet |

- CEO, 18 Oct 05:41: internal week-12 target is ~99% at ~35% taps, forward-only in both builds, until calibrated per-point confidence lands. Not a public claim.
- Next measure: taps per 100 points at 99% and 99.9% on the 17 Oct labels, once the calibrated point-winner confidence exists.

**Robustness block (v4.4, 18 Oct; `benchmarks/robustness.py`, 17 Oct labels, 101 points).**
- Geometric perturbations are applied on the analysis side (frames, motion grid, tracks, court fit), with no re-encode.
- naive = camera handling off; handled = `robust/` on.
- taps/100 = (missed + non-points) per 100 points.
- dB = maximum change in clip boundaries vs the clean run.

| Perturbation | US naive rec / taps | US handled rec / taps | EU naive rec / taps / dB | EU handled rec / taps / dB | Mode |
|---|---|---|---|---|---|
| clean | 0.842 / 63.4 | 0.842 / 64.4 | 0.822 / 64.4 / 0 | 0.822 / 68.3 / 0 | full (19 real camera moves re-fit) |
| shake | 0.337 / 79.2 | 0.852 / 74.3 | 0.337 / 78.2 / 0 | 0.852 / 74.3 / 0 | audio |
| drift | 0.842 / 63.4 | 0.842 / 62.4 | 0.822 / 67.3 / 0 | 0.822 / 67.3 / 0 | full |
| bumps | 0.842 / 62.4 | 0.842 / 62.4 | 0.822 / 66.3 / 0 | 0.822 / 66.3 / 0 | full |
| pan (10%, 60 s) | 0.842 / 60.4 | 0.852 / 74.3 | 0.822 / 65.3 / 0 | 0.852 / 74.3 / 0 | audio (gap) |
| crop left 30% | 0.802 / 64.4 | 0.812 / 65.3 | 0.802 / 69.3 / **22.3 s** | 0.812 / 68.3 / 0 | partial |
| crop right 30% | 0.792 / 60.4 | 0.812 / 65.3 | 0.772 / 66.3 / 0 | 0.792 / 68.3 / 0 | partial |
| crop bottom 30% | 0.842 / 60.4 | 0.852 / 68.3 | 0.822 / 66.3 / 0 | 0.822 / 70.3 / 0 | partial |
| far-left corner 20% | 0.842 / 62.4 | 0.842 / 62.4 | 0.822 / 65.3 / 0 | 0.822 / 65.3 / 0 | full |
| mount right | 0.842 / 61.4 | 0.832 / 64.4 | 0.822 / 64.4 / 0 | 0.812 / 70.3 / 0 | full; mask IoU 0.87, high confidence |
| mount right + bumps | 0.842 / 59.4 | 0.832 / 60.4 | 0.822 / 64.4 / 0 | 0.812 / 62.4 / 0 | full |

- **US audio-only:** recall 0.852, 60 non-points, 74.3 taps/100, and boundary change **0.0 s under every perturbation**. US boundaries hold by construction.
- **US with the motion gate:** boundary change is 0.0 everywhere too, because keep/drop never moves a boundary.
- **Results:**
  - Handled removes the two failures: shake (recall 0.34 → 0.85) and EU boundary jumps on a 30% side crop (22 s → 0).
  - Crops of 10–20% and the far corner need nothing.
  - Cost: +1 to +6 taps/100 when vision drops to partial or audio.
- **Gaps:**
  - Continuous pans fall back to audio (+14 taps). Fix: continuous re-alignment instead of event re-fits.
  - The handled clean EU run is +4 taps after the real re-fits.
  - The EU track-based checks (ball/players under perturbation) wait for the 17 Oct tracks (PR #12 worker).
  - The mount is simulated; the real 9 Oct padel run is pending.

**Robustness v4.5 (18 Oct, c3652d3 on `feature/robust-camera`, draft PR #15): continuous frame-to-frame camera tracking.**
- Replaces one-off event re-fits: keyframe-chained phase correlation (snaps back to the match-start reference whenever its peak is ≥ 0.2), shake = jitter around a median-smoothed path, NCC check against the keyframe every 3 samples, re-anchor after failed checks. Old logic kept behind `CAM["CONTINUOUS"]=False`.
- Same 17 Oct run, handled columns (taps/100, US / EU; recall unchanged unless noted):

| Perturbation | v4.4 handled | v4.5 handled | Mode v4.5 |
|---|---|---|---|
| clean | 64.4 / 68.3 | 64.4 / **65.3** | full |
| pan (10%, 60 s) | 74.3 / 74.3 | **69.3 / 70.3** | **full**, reliable 0.003 → 0.989 |
| drift | 62.4 / 67.3 | 61.4 / 67.3 | full |
| bumps | 62.4 / 66.3 | 62.4 / 65.3 | full |
| mount right | 64.4 / 70.3 | 64.4 / 68.3 | full |
| mount right + bumps | 60.4 / 62.4 | 60.4 / 64.4 | full |
| shake, crops, far corner | unchanged | unchanged | audio / partial / full |

- US boundary change still 0.0 s everywhere; EU boundary change 0 under every handled case.
- **Gap:** pan is ~5 taps above clean (non-points 55 vs 50 clean, 45 naive). Ego-motion energy subtraction and whole-cell re-alignment were tried and did not help (pan 70.3 / 70.3, clean 66.3 US with ego); not shipped. Likely the synthetic pan's energy term (unshifted background gradient) is physically inconsistent; check on a real panning video before tuning further.
- **Tracks path:** `benchmarks/robustness.py --tracks <pw_tracks seg dir> --motion … --start …` perturbs the real ball/feet tracks (conf ≥ 0.5) and checks the camera handling undoes them; writes `robustness_tracks.json`. Mac queue job `rob_eu_tracks` re-queued 18 Oct ~07:56 CEST (waits on tracks_17oct, padel_prelabels and ≥ 25% free memory).

**Reel camera v4.5 (18 Oct, 37302d7 on `feature/swingvision-import`, draft PR #8): MD md-v4 `crop_height_check` fixed.**
- Cause (the v4.1 diff was already in; 0.985 was the v4 figure): calm-zoom inflated the hitter+receiver span union across the court, the ball-lost fallback widened to 0.9, gate widening overshot, and misdetected balls entered the spread.
- Fix: per-role gate-window spread (±0.1 s, ball only within racket reach) with 0.5 s hold (hysteresis); soft gate widening (≤ 0.1 per re-plan); no wide fallback when gates exist. New stats: far partner / any player out of frame, player sliced by crop edge.

| 17 Oct reel, 3443 frames | v4.4 | v4.5 |
|---|---|---|
| Mean crop height (check 0.75–0.85) | 0.932 | **0.834** |
| Frames ≥ 95% height (check < 25%) | 41.9% | **24.0%**, check passes |
| Excl. wide frames: mean / ≥ 95% | 0.920 / 31.6% | 0.804 / 10.5% |
| Ball in crop | 91.1% | 86.6% |
| Players clipped (vertical) / sliced by edge | 0.9% / 19.5% | 2.4% / 25.2% |
| Far partner / any player out of frame | 41.7% / 71.4% | 50.0% / 78.3% |

- Unchanged: hitters and receivers clipped 0/28, jerk 0.033 (limit 0.167), subject never out of frame, no no-cut slices. The tighter crop costs framing of the far partner; MD to judge.


**Point winner v1 stages (18 Oct, c4f5369 on PR #12; `tools/point_winner/pw_stages.py`, results in `benchmarks/results/point_winner_stages_17oct.json`).**
- Protocol (§2.9): fit on points 1–50, test on 51–101, then swap; the two test halves are pooled into 101 out-of-fold first calls. Each stage is a ridge logistic regression over its layers' features with Platt scaling inside the fit half. Forward-only; the L4 score state is the confirmed one. US drops pose-keypoint features (N3). Ends mapping is calibrated from the fit half.
- Inputs (S0): the 17 Oct end-window tracks (TrackNet tennis ball, YOLO11s-pose at 640 px, 144/144 segments, Mac job done 08:37 CEST), our own audio contacts and bounces, and one court homography per camera view from the pre-labels.
- taps/100 = least-confident points asked first until the errors left are within target (99%: ≤ 1 of 101; 99.9%: 0).

| Stage | US: first call / ECE / taps@99% / taps@99.9% | EU: first call / ECE / taps@99% / taps@99.9% | Fixed / broken vs previous (US · EU) |
|---|---|---|---|
| SwingVision | 83/100 = 83%, no confidence | same | |
| Majority (always A) | 59.4% | 59.4% | |
| S1 L2 alone | 61.4% / 0.189 / 98 / 99 | same | |
| S2 + L1 rule core | 61.4% / 0.119 / 98 / 100 | same | 11/11 · 11/11 |
| S3 + L4 prior | 59.4% / 0.132 / 98 / 100 | same | 0/2 · 0/2 |
| S4 + L3 reactions | 60.4% / 0.116 / 99 / 100 | 61.4% / 0.133 / 96 / 98 | 2/1 · 5/3 |
| S5 fusion + calibration | 58.4% / 0.113 / 99 / 100 | 62.4% / 0.129 / 97 / 100 | 3/5 · 2/1 |

- **Result: no usable winner signal yet; every stage is within about 3 points of the 59.4% majority baseline, far below SwingVision's 83%.** Per-half accuracy swings 49–70%, so the gaps between stages are noise on 50 test points.
- **Why (S0 inputs, not the method):**
  - YOLO11s-pose on 640×360 frames never finds the far team: 0% of 9,070 pose frames (near team 78%). L2 (who hit last) and L3 (who reacts) are one-sided.
  - The window is anchored on the labelled segment end (end − 6 s … end + 3 s). On 43 of 101 points the last contact is more than 6 s before that end, so the deciding shot is outside the tracks.
  - Ball at our last audio contact: 73/101 points; a bounce after it: 29/101. The audio contact count is polluted by pre-serve bounces and neighbouring courts, so serve parity carries nothing (server wins 41%, parity 54%).
  - Diagnostic only (not a product number): swapping in SwingVision-snapped last-contact times gives 57–61%, so better timing alone doesn't fix it (`point_winner_stages_17oct_diag_sv_last_contact.json`).
- **Next (S0 v2 on the Mac, nice):** anchor the window on our own last audio contact (−4 s … +3.5 s); run players on the far half at native 4K (tiles or imgsz 1280, RF-DETR for the product path); TrackNet on a far-court crop. Then re-run these stages unchanged.

**Point winner stages on the S0 v2 tracks (18 Oct ~11:55 CEST, 7ae25c3 on PR #12; results in `benchmarks/results/point_winner_stages_17oct_v2.json`).** Same script and protocol, unchanged; only `--tracks` points at the v2 segments (Mac queue job `tracks_17oct_v2`, 101/101 points, done 11:27 CEST, ~46 s/seg). The v1 numbers above reproduce exactly from the same inputs.
- S0 coverage, v1 → v2: last contact inside the window 94 → 97/101; ball at the last contact 73 → 76; **both teams boxed at the last contact 0 → 68**; bounce after the last contact 29 → 29.

| Stage | US: first call / ECE / taps@99% / taps@99.9% | EU: first call / ECE / taps@99% / taps@99.9% |
|---|---|---|
| S1 L2 alone | 61.4% / 0.137 / 98 / 99 | same |
| S2 + L1 rule core | 61.4% / 0.128 / 99 / 100 | same |
| S3 + L4 prior | 59.4% / 0.113 / 95 / 97 | same |
| S4 + L3 reactions | 58.4% / 0.096 / 97 / 99 | 58.4% / 0.066 / 99 / 100 |
| S5 fusion + calibration | 57.4% / 0.117 / 99 / 100 | 56.4% / 0.084 / 98 / 100 |

- **Result: still no usable signal.** 56–61% first call in every stage, US and EU, against 59.4% for always calling A and 83% for SwingVision; 95–100 taps per 100 points. Seeing the far team did not move the number.
- **Why:** the hitter cues contradict each other. Where both exist, the box cue agrees in sign with the ball-side cue on 68% of points, with the ball-direction-after cue on 53% and with the direction-before cue on 52%, so "who hit last" is close to a coin flip. The L1 ending has a bounce on only 29/101 points and ball samples on under 30% of the post-contact window for 29% of points.
- **Next bottleneck: the ball track around and after the last contact** (TrackNet at 640×360). Next step: TrackNet on a native-resolution far-court crop plus a short ball-trajectory model at the contact, measured as hitter-side accuracy against a few dozen hand-tagged last hitters before re-running the stages.

**Diagnosis of the 56–61% (18 Oct ~12:20 CEST, 58ebd28 on PR #12; `benchmarks/results/point_winner_17oct_v2_diagnosis.json`).**
- **Anchor, not the tracker, is the main cause.** Our "last audio contact" is more than 1 s from SwingVision's last shot on 54/97 points, and more than 3.5 s late on 42 of them: players feeding and bouncing balls after the point. So the window often looks at the wrong moment.
- **Merge bug (fixed with a test).** The far-crop merge wrote through numpy views and erased near-team boxes. `pw_merge.merge_far` now copies first; tracks repaired (v2r). On v2r: S1–S5 58–59% US/EU. With SwingVision's last shot as the anchor (diagnostic only): 66%.
- **View 0 homography was off by metres** and bench spectators (x ≈ −3.5 m) were boxed as players. Fix: manual 7-point court fit (`tests/fixtures/court_17oct_view0_manual.json`, residual ≤ 0.1 m, the app's court-setup tap) and a court polygon (2.8 m side, 5.5 m behind the baseline) for player boxes.
- SwingVision's own per-point times are noisy (±0.5–0.7 s); its winner agrees with the labels on 66 points (SV66), used as the timing reference.

**Rally end from the ball path + hard deductions (18 Oct ~14:00 CEST, 3463592 on PR #12; `point_winner_stages_17oct_v2r_s6.json`).**
- **S0 v3 (Mac queue `tracks_17oct_v3`, running):** whole-point track (first audio hit −2 s … end +0.5 s), chunked streaming, view-0 manual court. Cost ~6 s per video second, **~3.2 h for 101 points** (2 h was the estimate). The old buggy `pw_tracks_v2.py` on the Mac is renamed, not deleted.
- **Rally end (`pw_rally.py`):** the normalised ball row forms a sawtooth during a rally (max = near contact, min = far contact). The detector looks for zig-zag turning points that leave fast (≤ 0.6 s) and lie near a player on that side, groups them into rally-like clusters and takes the last real shot. Post-point feeding is rejected because it is slow and doesn't alternate.
  - **Preliminary gate, 13 SV66 points of the first 19 v3 segments:** within 0.5 s 5/13 and within 1 s 7/13, vs last audio hit 3/13 and 5/13. Too few points for a verdict; the full gate runs on v3 (66 points). Failure modes: rally ball lost for >3 s mid-rally (end found early), a faulted serve hit back, serve not identified.
- **Hard deductions (`pw_rules.py`, S6, overrides S5 when it fires; each rule abstains unless sure).** Measured on the v2r tracks (end windows only, so the ball rules are handicapped):

| Rule | Fires | Precision | Overrides? |
|---|---|---|---|
| Next serve: break length (>60 s ⇒ changeover) + score state | 11 | **1.00** | Yes (EU); US flag only |
| Next serve: + observed serve side/box | 4 | 0.50 | No (needs v3 serve frames) |
| Ball never crosses the net after the last shot | 27 | 0.52 | No |
| Serve phase: ace / unreturned | 8 | 0.25 | No |
| Last bounce out / in (well-fit views) | 3 / 4 | 0.67 / 0.75 | No |
| Celebration pose, arms up (EU) | 1 | 1.00 | No (too few) |

- Only rules with ≥ 0.95 precision on ≥ 10 fires may override. **EU S6 66.3% first call (S5 59.4%), taps/100 85 @99%, 88 @99.9%** (S5: 96 / 99). **US S6 55–57% (unchanged; next-serve is only a flag, D1), taps/100 92 @99%, 96 @99.9%** (S5: 96 / 100).
- The view-0 court fix moves S5 by ≤ 2 points (within noise on 101 points).
- **Waiting on v3 (ETA ~16:15 CEST):** the full rally-end gate on SV66, S1–S6 with `--anchor rally`, the observed next-serve side/box rule, re-measuring the ball rules (net, bounce, serve phase), and further rounds.

#### 2.8.5 Reconciliation with Legal (v3.7)

Legal's first pass is `/workspace/rallycut/patent_claims_analysis.md`, written 18 Oct, about 04:10–04:40 CEST. Where we differ, **Legal's reading governs**. Element labels follow Legal ('478 1a–1e, '808 1c/1d, '540 7a–7e).

| # | Topic | §2.8 v3.6 said | Legal says | Change made |
|---|---|---|---|---|
| 1 | '478 claim 17 | D1's global decode keeps claim 17 at a distance | Weak. Claim 17 reads on any automatic score overlay. Distance comes only from claim 1: 1b (tracking at a separate control device) and 1e (buffered transmit-on-command) | D1 is re-labelled accuracy/UX only. '478 rests on D5 + N3/N4 |
| 2 | Court-line UI | Covered by D4. A 4-tap fallback was allowed with no UI rule | The '478 continuation US 11,048,943 claim 20 covers user-adjusted, system-generated court lines **with no separate device needed**. Claims 1/18/21 cover match-ID + device-ID pairing | New rule **N1** |
| 3 | Size gate / predictor | D2 had no 3D ball track, but §2.5.2 kept "homography + estimated height" | Use row-based size bands. Predictor and live-ball rule stay image-space | New rule **N2** (stricter than D2) |
| 4 | Cloud | D5 allowed a user-started upload of the finished file | Keep cloud processing out of the US build until counsel construes "buffered". If it ships: track on-device, upload results + video only | New rule **N3** (stricter) |
| 5 | Buffers / markers | D5: markers only | Same. Also: no "save last 15/30/60 s" buttons (PlaySight US 10,616,651) and no buffer transfer | New rule **N4** |
| 6 | Player ID | Not covered | Tag players at setup, don't auto-cluster (NEX US 10,748,376) | New rule **N5** |
| 7 | Scope | Three patents | Adds PlaySight '807 (high), NEX '376, Hudl '986, Sony '676 (score-pressure weights), Zepp '608 | '807 → §2.8.7. Hudl/Sony flagged below |
| 8 | D2/D3 | Agreed | Agreed. Also notes '808 validity weaknesses and that the '478 suit was dismissed without prejudice in 2023 | No design change. Counsel's call |

The questions from v3.6 that are still open for counsel:
- whether one phone can be both the "mobile" and the "control" device;
- 2D average ground speed;
- US 12,154,284 / US 11,048,943 scope;
- whether watch timestamp markers are acceptable.

#### 2.8.6 Design rules N1–N5 (Legal's numbering, written as engineering rules)

Two existing rules are tightened at the same time:
- **D3+:** neural nets output only 2D or audio quantities. The final in/out decision is a calibrated logistic regression or GBDT, never a net, and nothing is trained on 3D sensor data.
- **D5+:** one device. There is no separate control device, and pre-command video is never buffered and sent anywhere.

The rules:
- **N1. Setup UI.** Auto-fit the court, then the user accepts or retries. The manual path is 4 taps on the raw frame *before* any system lines are drawn. The overlay only confirms; to redo, the user taps again. Users never drag or nudge system-drawn lines. No pairing by match ID or device ID. Design intent: avoid '943 cl. 20 and cl. 1/18/21.
- **N2. Image space.** The ROI predictor (§2.5.2) and the live-ball rule (§2.6) are constant-acceleration / quadratic fits in image pixels. The size gate uses **row-based pixel-diameter bands** learned per mount, not a fitted 3D height. Design intent: keep '540 7c–7e absent.
- **N3. No cloud processing in the US build** until counsel says otherwise. If it ships elsewhere, tracking still runs on the phone, and only results + the finished video are uploaded. Premium backup (v3.3: upload after on-device processing) is unaffected. Design intent: avoid '478 1b/1e.
- **N4. One automatic ring buffer**, on the capture phone only: auto start/stop, ~15 s (§5.1). No "save last N s" buttons, and the buffer is never transferred. Favourites mark existing points by timestamp. Design intent: avoid '478 1e and '651.
- **N5. Players are tagged at setup**: one tap per player on a frame. After that, IDs follow from boxes + court position + rules (side, rotation, changeovers). No appearance auto-clustering. Design intent: avoid NEX '376.
- *Also from Legal:*
  - **N6** (point segmentation mostly from audio) is designed out in §2.8.7.
  - **N7:** clip and ball triggers use the TrackNet heatmap, not a colour-filter → erode → contour pipeline. Design intent: avoid Hudl '986.

**Conflicts in existing designs and what changes** (cost in agent-days; **v3.8: applied** in the specs, notes and ROADMAP; ball-code follow-ups in `live.py`/`geometry.py` still open):

| # | Where | Conflict | Change | Cost |
|---|---|---|---|---|
| C1 | Notes §2.5.2 "ROI search" row; `ocv-engine/ROADMAP.md`:46 | "Kalman / ballistic model (gravity, drag)" | Text → "constant-acceleration Kalman in image px" (the code in `ball/tracker.py` already does this) | 0.1 |
| C2 | Notes §2.6 live-ball (a); `ball/live.py`:13 | "ballistic arc (gravity + drag fit)"; acceleration check "× g at that depth" | Image-space quadratic + an image-y acceleration band per row | 0.5 |
| C3 | Notes §2.5.2 "Known size"; ROADMAP:45; `ball/geometry.py` CourtGate (lifted-homography height hypotheses) | estimated height | Row-based size bands (N2) | 1–2 |
| C4 | Notes §2.5.2 "Colour prior" (HSV/Lab mask); `ball/hsv.py` | Close to Hudl '986 if it ever triggers clips | Use it only as a heatmap-net recall aid, never as a clip trigger. Retire it once TrackNet passes | 0.5 |
| C5 | Notes §2.5.1 appearance profile; ROADMAP:35; scoring design l.269 (outfit-colour clusters + re-ID) | auto-clustering | N5 tap-to-tag at setup; appearance used only for frame-to-frame continuity after tagging (counsel to confirm) | 2–3 (setup UI), partly offset |
| C6 | Scoring design §6.5, l.17, **l.429 "v1.1 (~wk 13–15) cloud processing mode"**, l.485; notes decisions table (opt-in cloud processing), §3.1.3, §3.1.5 floor, risk #13 | cloud processing | Out of the US build (N3). v1.1 cloud mode is non-US only, or deferred. The below-floor fallback in the US becomes "record + import only". Saves ~wk 13–15 work | −(5–8) |
| C7 | Scoring design §5 / `calib/` 4-tap fallback; notes §5.1 "10-s guided setup" | No UI rule yet; risk of drag/nudge corrections | N1 flow (taps on the raw frame first; redo = re-tap) | 0.5–1 |
| C8 | Notes §2.4 watch/phone Us/Them taps; §5.1 live score on watch (post-v1) | OK if they carry markers only | Keep marker-only. No video ever moves on a watch command | 0 |
| C9 | Highlight spec §3.3 score-pressure multiplier | Sony '676 (point-excitement weights) | Flag for counsel. §2.8.7 E2 can turn it off | flag |
| C10 | Highlight spec §2.1 vision signals (`shot_difficulty`, `defensive_get`, `erne`, padel smash set: track/pose → events → ranking → clips) | '807 b→f (§2.8.7) | Keep them behind the E2 flag | see E2 |
| C11 | `moment_search_spec.md`: query → point log → clips; score-aware chips wk 8–9 | No "save last N s" found. Favourites (heart / double-tap, trimmed in/out, content hash + timestamps) are OK under N4. **But** query-selected playback from a log is '807 cl. 1+3 when the log holds tracking-derived events | Index moment search on the E1 segment log + favourites + transcripts. Score-aware chips go to counsel | flag |

The ring buffer (§5.1, ~15 s, automatic) and the premium backup comply as written.

#### 2.8.7 PlaySight US 10,758,807: alternatives for our edit loop (design only)

**Claims read** (Google Patents, 18 Oct; cached at `work/patents/US10758807B2_claims.txt`). Independent claims 1 (method) and 20 (system) have six elements:
- **a.** receive a video stream of a sport session;
- **b.** automatically track the motion of an object in it (the claim names no specific object, so players count);
- **c.** *based on the tracked motion*, identify a sequence of basic events;
- **d.** identify a complex event from those basic events;
- **e.** generate a log that synchronizes at least two of the identified events with the video;
- **f.** select and play parts of the video showing those events, *using the log*.

Relevant dependent claims:
- 2–4: user selection, query, selection by type;
- 5: recommendation;
- 6–8: abridged video and cuts between parts;
- 11–12: forced/unforced errors;
- 14: an event list you can jump through;
- 19: game-status change.

What our product can and can't drop:
- **a, e and f are inherent** to an auto-editor: every clip list is a log, and every reel is selected parts.
- **The lever is the b→c link:** clip events must not be *identified from tracked motion*.
- Today's plan meets every element: the engine-v2 ball/pose track → hits/bounces → points → `points.json` → cuts and highlight selection.

**Measured on the 17 Oct labels** (read only; seed from `labeler/seed_2026-10-17.json`). Our segmenter (`pipeline.py`, audio hits → rallies, with no ball tracking) proposed 152 segments:
- **Recall: 86/101 points = 85.1%** (Wilson 76.9–90.8%).
  - The 15 misses: 12 added from SwingVision's ball-tracked points, 1 added by Antony, 2 only partly covered.
  - 8 points were fragmented and had to be merged.
- **Precision:**
  - 41 of the 42 X segments (faults/lets) came from audio;
  - 16/152 segments (10.5%) were junk that Antony deleted;
  - so only 95/152 segments were points before point/non-point classification.
- **For comparison:**
  - SwingVision's tracking had a point for 95/101 (94.1%);
  - audio ∪ SwingVision fully covers 98/101.
- **Boundaries can't be scored:** the labels kept the seed boundaries (median shift 0 s).
- **Gate E** needs recall ≥ 0.98 and precision ≥ 0.97.

| Option | Design | Element design-intent avoids | Accuracy / UX cost (17 Oct where measured) | Agent-days | iOS wk 12 |
|---|---|---|---|---|---|
| **E1** Audio/rule segment log | Clip in/out and the point list come only from audio hit onsets + rhythm rules + global frame-motion energy (no object tracking). Ball and player tracking never create, split, merge or drop a segment | c (and so d–f for motion-derived events) | **85.1% recall as built** (fails 0.98); 16 junk; 41 X need audio point/non-point classification. ~15 missed points/match is a visible UX hole on its own | 0 (built) + 1 (enforce in code: tracking can't write `segments`) | At risk alone (Gate E) |
| **E2** Score and vision kept out of selection | The decoder (D1) drives only the score bug and cards. Clip selection and highlight ranking read only the E1 segments + audio/rally features (`story/ranking.py` today). The vision features in highlight §2.1 and the §3.3 score pressure sit behind a flag | d, and f's "selected using the log" for tracking-derived events; also reduces Sony '676 (C9) | Can't be measured yet (0 favourites in the 17 Oct labels). Expect a weaker highlight ranking on difficulty/defensive gets; full cut unaffected. The vision features were T0/planned anyway | 2–3 | None |
| **E3** Structure-guided audio gap-fill | Use game structure (final score, legal point counts per game, changeover gaps) to find under-filled games, re-scan the audio there at lower thresholds; small audio classifier for fault/let/junk; rule-based merge of fragments. The rest goes to a "(?) missed point here?" one-tap review | c (keeps E1 strict) | Target ≥ 0.95 auto recall, ≥ 0.98 with the one-tap review (estimate, testable on 17 Oct once the audio cache is on the box). UX: ~2–5 taps/match | 4–6 | None if done wk 2–5 (already Gate E work) |
| E4 Tracking as verifier only (Legal N6 literal) | Audio proposes segments; the ball track only re-scores or rejects them | Partial on c: tracked motion still decides what stays | Fixes most of the 16 junk and X; doesn't fix recall | 2–3 | None |
| E5 No log: time-index playback | Play by timestamps, with no per-event list | Doesn't work: any segment list is a log (e/f) | — | — | — |
| *Baseline* | Tracking-derived segments (the SwingVision-like engine-v2 plan) | none | ~94% recall from tracking alone (SwingVision); best accuracy | 0 | None |

**Recommendation: E1 + E3**, with E2 built as a flag (counsel picks the default).

Why:
- It is the only option where clip events don't come from tracked motion, and it's testable on footage we already have.
- Tracking still feeds the score decoder, camera framing and overlays.

Cost and schedule:
- **~5–7 agent-days, +2–3 for the E2 flag.** C6 saves ~5–8.
- **iOS wk 12 doesn't move.**

Risks:
- **Recall:** 0.85 measured vs 0.98 needed. **Decision point wk 5:** if E3 auto recall is below 0.95, the choice is between more one-tap review and E4, and goes to the CEO + counsel.
- **Expiry:** '807 runs to ~2033-02-21 (Legal). *v3.8:* the family horizon is **~Mar 2034** via US 10,518,160 (`playsight_validity.md`), and '378 is broader. So this is a product-lifetime design rather than a temporary workaround.

#### 2.8.7b Built and measured (v3.8, 18 Oct; PR #12, draft, not merged)

**Code:** `opencourtvision/editloop` on branch `feature/edit-loop-audio-segments` (worktree `/workspace/ocv-editloop`, based on `feature/engine-v2`).

**Measurement setup.** 17 Oct doubles against Antony's labels (read only, not copied, not committed):
- Matching is greedy 1:1 by overlap.
- **Recall** = labelled points matched ÷ 101.
- **Precision** = segments matched to a point ÷ all segments.
- **X** = segments matched to a labelled fault or let.
- **Frag** = extra segments inside a point.
- **Junk** = segments that overlap nothing labelled.
- **Everything is in-sample on one match** (thresholds tuned on it), so it needs a second labelled match before it counts.

| Step | Segments | Recall | Precision | X | Frag | Junk |
|---|---|---|---|---|---|---|
| S0 shipped segmenter (audio; padding merges points) | 152 | **0.851** | 0.566 | 41 | 10 | 15 (9.9%) |
| S1 E1: points from audio onsets; padding never merges two points | 181 | 0.911 | 0.508 | 41 | 29 | 19 |
| S2 + E3 structure gap fill (lone serve onsets in in-game gaps / after faults) | 186 | 0.921 | 0.500 | 41 | 30 | 22 |
| S3 + audio fault attach (≤ 2 onsets, next serve ≤ 15 s) — **default** | 150 | 0.911 | 0.613 | 28 | 15 | 15 (10.0%) |
| S4 + motion-energy cues (flag on: gate 14 dB E3 candidates, drop idle-court segments) | 147 | **0.931** | **0.639** | 25 | 14 | 14 (9.5%) |

**Findings:**
- Most of the S0 recall loss came from padding merging two points into one segment. That merge was made worse by the 18 Oct editorial tail change: re-running the current code gives 0.812.
- Audio alone tops out at about 0.92. The 7 remaining misses are:
  - lone-onset serves too quiet to separate from noise (aces, service winners, double faults);
  - points whose hits run within 6 s of the previous point's.
- Motion energy at 192×108 / 6 Hz:
  - doesn't separate a fault pause from a between-points pause;
  - finds no missed points by itself;
  - does gate E3 candidates and drop idle-court junk.
- Pose (serve stance) is the next cue to try. It wasn't run: a 4K pose pass over 86 min is not cheap.
- The motion pass itself was one launch on the Mac: about 25 min at about 17–50% CPU, an 84 MB npz.

**Against the Gate E bar (recall ≥ 0.98, precision ≥ 0.97), both are short.** To close the gap:
- the "(?) missed point here?" one-tap review;
- a fault/let audio classifier (X = 25);
- pose cues behind the flag.

Decision point stays wk 5.

#### 2.8.7c Why SwingVision and we miss: error buckets, smart dead space and rallies-only mode (v4.0, 18 Oct; branch `feature/smart-dead-space`, draft, not merged)

**Setup.** 17 Oct doubles, Antony's 101 labelled points (read only, not copied). Times are raw-video times. Error lists come from `benchmarks/scoreboard.py` matching. SwingVision's serve and last-contact times are snapped to our audio hits. Tuning used the first 50 points (to 49:59) and the test set is the last 51. Everything is still one match.

**SwingVision: 4 missed points, all about short or misjudged serves**
- Short points that got no exported clip: 2 (an ace and a 2-shot point).
- Serve calls wrong:
  - 1 point logged as a double fault, but the rows show a second serve In.
  - 1 point where the serve was called Net then Out, and the rally after it was logged as dead "none" shots.

**SwingVision: 17 winner errors**
- **No point ending detected (8).** No detail is recorded and the winner is guessed.
- **Last ball or last hitter wrong (6).** The winner or error is credited to the wrong doubles team.
- **Serve fault or let misjudged (3).**
- **Boundaries.** Clips are tight but the tail is short: the median clip ends 0.9 s after the last contact, and 83 of 101 end less than 1.5 s after it (audit). Reactions get cut.

**Ours, shipped segmenter (152 segments)**
- **Missed points (13):**
  - Padding merged the point into a neighbour (9).
  - Serve-only point too quiet to make a segment (4).
- **False segments (64):**
  - First-serve fault shown as its own clip: 23.
  - Pick-up, walk-back, ball-bounce and feed hits between points: 23. About 8 of these happen on an idle court, which is likely other-court hits.
  - Changeover or set-break hitting: 11.
  - Fragments of a point: 7.
- **Dead time, 12.8 s per point:**
  - 5.8 s before the serve: the fixed 4 s lead plus pre-serve bouncing.
  - 7.2 s after the point: the fixed tail plus pick-up hits grouped within 6 s.
  - 25 of 101 serves (mostly the far server) are 12–14 dB onsets, under the 14 dB hit threshold, so the "first hit" was often the return.
- **Cut-off serves (3).** In each, the clip that matched was the post-fault fragment.
- **Cut-off celebrations (10):**
  - 4 points were split mid-rally.
  - 6 had a short tail while the reaction peaked 1–5 s after the last contact.

**Fix: `opencourtvision/editloop/smart.py`.** Default `--segmenter smart`. Boundaries come from audio only; no ball tracking.
- **Point anatomy.**
  - Runs are split at pauses over 3.0 s, using loud and quiet onsets together.
  - A leading short run followed by a pause of at least 5.5 s is a first-serve fault. It is merged into the point as a short leading part, never shown as its own clip.
  - The played rally continues across gaps of up to 3.5 s. Later runs (pick-up, walk-back) are dropped.
- **Start.** Search back up to 2.2 s for a quiet serve at 9 dB or more. The clip starts 0.7 s before the quiet serve, or 1.6 s before the first loud hit.
- **End.** The last contact plus 2.8 s.
  - The tail extends only when the broadband level is at least 6 dB above the pre-serve level (cheering, shouting, high-fives). It is capped at the last contact plus 4 s.
  - The tail never runs into the next point.
- **Non-point rules.**
  - Fault merged into the next serve within 16 s.
  - A short run within 7 s after a point is pick-up.
  - A short run with 40 s of silence on both sides is break hitting.
- **Builds.**
  - US: optional motion live gate. It only drops idle-court clips and never moves a boundary.
  - EU: motion may also admit candidates (`admit_candidates`). Boundaries are still audio only, because no ball track was run on this match.

**Before/after.** Recall and precision are counted by the scoreboard's overlap matching.

| | SwingVision | Shipped (US = EU) | PR #12 US | **Smart US** | Smart US + motion gate | PR #12 EU | **Smart EU** |
|---|---|---|---|---|---|---|---|
| Recall / precision | 96.0% / 100% | 87.1% / 57.9% | 92.1% / 62.0% | **91.1% / 64.3%** | 89.1% / 70.3% | 94.1% / 64.6% | **88.1% / 69.5%** |
| Non-points | 0 / 97 | 64 / 152 | 57 / 150 | **51 / 143** | 38 / 128 | 52 / 147 | **39 / 128** |
| Dead time per point (clip) | 0.2 s (9.1) | 12.8 s (22.6) | 11.8 s (21.5) | **7.0 s (15.3)** | 7.1 s | 12.1 s | **7.2 s (15.6)** |
| Cut-off serves / celebrations | 1 / 0 | 3 / 10 | 3 / 8 | **9 / 15** | 8 / 15 | 4 / 7 | **10 / 15** |

- **Smart US by half:**
  - Tune half: 92.0% / 70.8%, 6.1 s dead, 2 / 6 cut-offs.
  - Test half: 90.2% / 59.0%, 7.9 s dead, 7 / 9 cut-offs.
- **Fault snippets.** Fault lead-in parts count as dead time: 1.3 s per point.
- **Verdict.**
  - Dead time drops by 45%.
  - Precision gains are modest.
  - **Cut-offs got worse.** When a played run is chosen wrongly, the clip loses the serve or the ending. Bigger fixed padding (lead 3 s, tail 4 s) doesn't fix that and only adds dead time.
  - Below the Gate E bar on every row.

**Rallies-only mode** (`--mode rallies`, schema `ocv.rally_list.v1`, `editloop/modes.py`)
- **Pipeline.** The same smart rally boundaries, with no score engine, winner, game or set state, or prompts. The US build uses no motion at all.
- **Rally times.** `start_s` and `end_s` identify the padded clip. `first_hit_s` and `last_hit_s` carry the detected
  contact times in source seconds, including equal timestamps for a single hit. Older lists are still readable.
- **Reel order.** By rally length, or by a rank built from hits, length and reaction, with no won/lost term.
- **`suggest_mode`.** It recommends rallies-only when:
  - fewer than 24 rallies follow a reset;
  - under 50% of strong rallies follow a reset of at least 12 s;
  - the rallies look like practice (median over 12 hits, more than 30% of rallies at 20 hits or more, or play share over 50%);
  - the video starts in play.
  
  It only recommends; the user chooses.
- **Results on 17 Oct.**
  - The full match is suggested as `match`. The first 14 min of warm-up and a 10-min mid-match cut are suggested as `rallies`.
  - Rally boundaries against the labelled points: recall 91.1% and precision 62.6% in both builds (tune 92.0% / 68.7%, test 90.2% / 57.5%).
- **CC footage pre-labeller.** `tools/cc_footage` tags `video_kind` as full_match or partial_or_practice and sets `label_mode`. `--retag` backfills the tags without decoding. The running Mac job was not touched.

**Still left**
- Choosing the played run, which drives the cut-offs. Candidates:
  - a learned onset classifier (hit vs bounce vs pick-up);
  - an audio fault/let classifier;
  - EU ball cues for point end.
- Quiet serve-only points (4).
- Idle-court hits from other courts.
- A second labelled match.

#### 2.8.7d Learned onset / fault classifiers: tried, do not generalise yet (v4.1, 18 Oct; PR #13, experimental, not wired in)

**What was built** (`opencourtvision/editloop/learned.py`, `benchmarks/train_point_classifiers.py`):
- Audio + timing only, numpy, N1-sized: a GBDT (40–60 trees, depth 2–3) or logistic regression. US-compliant.
- Every onset ≥ 8 dB counts, so quiet far-side serves are included. Features cover level, rise, 60 ms spectral shape and timing context.
- Models:
  - p(in play) separates hits and bounces from pick-ups, walk-backs and feeds;
  - p(serve);
  - a stretch model sorts point vs fault/let vs junk.
- Hybrid mode keeps the v4.0 candidates and uses the models only to re-place serve and last contact, plus an optional point/non-point filter.
- Weights come from the private labels and stay in `private_labels/models/`, never committed.

**Split-half results** (train on one half, test on the other; cross = each half scored by the model trained on the other):

| Variant | Recall / precision | Cut-off serves / celebrations | Dead time | Non-points |
|---|---|---|---|---|
| v4.0 smart US (rules) | 91.1% / 64.3% | 9 / 15 | 7.0 s | 51 |
| Learned standalone, train A → test B | 60.8% / 93.9% | 3 / 4 (of 31) | 5.4 s | 2 |
| Learned standalone, cross | 50.5% / 91.1% | 3 / 12 | 4.2 s | 5 |
| Hybrid refine, cross | 91.1% / 64.3% | 14 / 16 | 5.3 s | 51 |
| Hybrid refine (never shrink), cross | 91.1% / 64.3% | 8 / 14 | 7.2 s | 51 |
| Hybrid refine + point filter, cross | 67.3% / 89.5% | 6 / 7 | 5.0 s | 8 |

- In-sample, the models look good: 84–86% recall at 100% precision, with 1 cut-off serve and 1 cut-off celebration.
- Out of sample, they lose a quarter to half of the recall. Onset accuracy drops from 0.87–0.90 in-sample to 0.77–0.82 on the other half.
- **50 points per half are too few** to learn what a fault, a pick-up or a far serve sounds like on this court.

**Why the cut-offs survive.** I checked all 22 cut-off points (smart US) by hand and against the Media Director's review list (`demo_2026-10-17/verify/review_list.md`, 86 flags; labels win, including the 17 SwingVision winner disagreements):
- **The truth is not the problem.** I re-scored with the Media Director's serve/last-contact table (`verify/point_table.json`, frame-checked where flagged) in place of SV shot time + 2 s. Ours is unchanged: US 9 / 15, tune 2 / 6, test 7 / 9; dead time 6.5 s. SwingVision goes from 1 / 0 to **1 / 21**: its clips end tight, and the SV-derived contacts hid that.
- **12 of 22 are segmentation flags in the review list:**
  - a labelled point split across a pause into two segments: 6;
  - no segment at all: 2;
  - two points merged: 3;
  - the audio "serve" well before the verified serve, after pre-serve bouncing or a fault: 3 (worst 14.6 s early).

  These need rally chaining across a pause and a better fault/serve decision, not padding.
- **10 are padding or fault decisions:**
  - a first serve read as a fault when it was the point (1);
  - a start clamped by the previous clip's tail (2);
  - tail too short after the last detected hit (2).

  A longer lead on serve-less clips (`LEAD_NOSERVE` 1.6 → 2.0 s) changed nothing.
- **Non-points:** the review list's 25 "swingcut segment not in labels" flags (faults, lets, warm-up, between-point hitting) match our non-point buckets in §2.8.7c.

**18 Oct 06:05 calls (MD for Antony) and the rally-chaining build (v4.1):**
- **Learned models stay local.** Weights derived from the private labels live in `private_labels/models/` only.
- **Fault lead-in:** a 0.8 s jump cut: fault serve − 0.55 s, then 0.8 s (toss, contact, call). It was 2.7 s or more. Dead time falls 0.6 s per point with no test-half regression. Default.
- **US motion gate: on by default** (`live_gate`, whenever a motion file is given). It keeps or drops whole clips only: an idle court drops a clip, and it never adds, splits, merges or moves anything. US boundaries stay audio-only, which keeps the build compliant with the N rules and the '807/'160 design intent. Rallies-only mode in the US stays audio only.
- **Scoreboard:** matches by the played window (§2.8.4b).
- **Rally chaining.** Rules, not weights (one match), tuned on points 1–50 and checked on 51–101:

  | Rule | Tune | Test | Kept? |
  |---|---|---|---|
  | `KEEP_HITS` = 3, `CHAIN_MAX` = 6 s: a later run of ≥ 3 hits within 6 s of the played run is the rest of a paused rally (a split point) or the real point after a played-out fault | recall 86 → 90%, dead 4.7 → 6.1 s | recall 80.4 → 86.3%, precision 59.4 → 61.1%, celebrations 4 → 3, serves 5 → 5, **dead 6.9 → 8.1 s** (+1.2 s on the same matched points, too) | v4.1: off (dead time regressed) |
| **v4.2: the same chaining with a jump cut over the pause.** The pause (gap > `EXT_GAP`, from 1 s after the last hit to 1 s before the next) is skipped. With keyframes, the resume snaps back to a keyframe, and the renderer cuts and concats the spans. `KEEP_HITS` = 4 picked on tune (dead 5.03 s vs 5.14 s at 3). | recall 86 → 90%, dead 4.7 → 5.0 s | recall 80.4 → **84.3%**, dead 6.87 → **6.76 s**, serves 5 → 5, celebrations 4 → 3. EU: recall 78.4 → 82.4%, dead 6.98 → 6.86 s, cut-offs 6 / 3 → 6 / 2 | **On by default.** Passes all three test-half conditions (recall up, dead time no worse, cut-offs not up). Audio only in both builds. |
  | `POINT_GAP` (split a candidate at an inter-point gap; ≥ 9.7 s on 17 Oct, so tried at 9–12 s) | no effect | no effect | Kept, inert: E1 already splits at that gap |
  | `LEAD_NOSERVE` (longer lead when no serve onset is found) | no effect | no effect | Kept, inert |

  - Not built: the side-switch / server-end prior (server end flips each game; the far server's serve is quiet). Not cheap: it needs game boundaries from the score engine, and one match can't validate it.
  - The next segmentation round waits for Antony's extra SwingVision matches (singles and doubles).
- **EU tracks:** at report time, `~/VamosFootage/17oct_tracks/` is being written by the PR #12 worker (run in progress, no track files yet), so the EU build has no ball/player tracks.

**Next:**
1. More labelled matches. The CC footage pre-labels go through human review first; aim for ~500 points before retraining.
2. Score on serve…last-contact windows as well as label spans, so the split-point artefact stops counting twice.
3. Use the 17 Oct ball/player tracks for the EU build once the PR #12 worker writes them (`~/VamosFootage/17oct_tracks/`; not there at 18 Oct report time).

#### 2.8.8 Two app records, region builds and the module/flag table (v3.8; CEO for Antony; design intent, not legal conclusions)

**Decision.** Based on Legal (`company_base_options.md` §11, `patent_claims_analysis.md` §0.6) and `playsight_validity.md`. Runtime flags are not enough, so we ship two app records:
- **"Vamos"** (full app, every non-US storefront);
- **"Vamos US"** (US storefront only). Patent-sensitive code is **not compiled in**, so the US binary has no dormant full code.

A "remote flip" for the US now means **shipping a US app update** once Legal clears a feature.

The PlaySight family ('807, '378, '160 to ~Mar 2034, '825 multi-camera) drives US rows. The EU and rest of world are unaffected by it. Two exceptions inside the full app:
- **UK:** D2 stays (Maiden GB 2621269 B).
- **ES:** the full build waits for a Spanish counsel read of Foxtenn ES 2680393 B1 (automatic refereeing). **Spain is Antony's home and first market, so a compliant ES configuration ships ready for wk 12.**

**Build structure.**

*Shared code* sits in common modules:
- iOS: SPM package `VamosCore`. KMP `commonMain` for the Android core.

*Best-variant code* sits in `VamosFull`:
- SPM target / KMP source set `fullMain`;
- linked only into the "Vamos" Xcode target / Gradle flavour;
- the "Vamos US" target links `VamosCore` + `VamosUS`, the US implementations of the same protocols.

*No `#if` dormant branches.* The best variant is a separate module or target, never a compile flag inside a shared file. The Python engine mirrors this:
- `opencourtvision/variants/full` is excluded by `scripts/build_variant.py --variant us`;
- common code never names it (plugin discovery).

**CI.**
- `scripts/scan_us_build.py` scans the US artefact (for iOS: the US `.ipa` and `nm -gU` of its binary) for every symbol in `ci/us_build_denylist.txt`, and fails on any hit.
- Tests: `tests/test_variant_build.py`, `tests/test_editloop_guard.py`.
- **Full-build CI, test devices and model hosting are EU only:**
  - an EU self-hosted runner (label `eu`); `build_variant.py` refuses a full build when `OCV_CI_REGION=US`;
  - EU-region model bucket/CDN for the full variant's models;
  - US-variant models can be served anywhere.
- v3.9: the workflow is installed as `.github/workflows/variants.yml` on PR #12. Both jobs run on GitHub-hosted runners for now. **Follow-up:** move the full build to an EU self-hosted runner. **Flag:** the box this work ran on has no known region; if it's US-hosted, full-variant tests must move to the EU runner.

**Region gate inside the full app.** Implemented in `editloop/build.py` `session_profile` as a design reference:
- **Inputs:** storefront (StoreKit `Storefront.countryCode` / Play country) **plus** a per-session on-device check at each recording or analysis start, never IP alone.
- **Privacy:**
  - iOS reduced accuracy (`CLLocationManager`, `.reducedAccuracy`), resolved to a country on the device;
  - nothing sent to a server; precise location never requested or stored;
  - only `(session id, decision, reason code)` is logged, as evidence of the control.
- **Reason shown up front:** "Vamos checks your approximate location on this phone to switch on features that depend on the country you're in."
- **Device in the US:** restricted session, equal to the Vamos US feature set. Banner: "Some features aren't available in your current region."
- **Location denied or unknown:** the same restricted session, for patent-sensitive features only. Everything else works, and one tap reopens the permission. If there are US signals (SIM, locale, timezone), the banner says so.
  - *Design call for the CEO:* restricted-on-denied is the conservative default. The alternative (full when the storefront is non-US and there are no US signals) is friendlier but weaker as a control. → Legal.
- **US storefront account in the full app:** blocked, with a pointer to "Vamos US".

**Module / flag table** (code location → behaviour per build). "Full" = best variant linked in. **Every "flag" cell goes to Legal; nothing here is decided by engineering.**

| Item | Module (common / best variant) | US ("Vamos US") | UK | ES (wk-12 fallback) | Rest of world |
|---|---|---|---|---|---|
| E1 audio point segmentation, E3 gap fill, fault attach | common `editloop.segment` | on | on | on | on |
| Tracked **ball** events → clip selection | common guard `editloop.provenance` + tests | **never** | **never** | **never** | **never** |
| Tracking-derived segmentation (ball/player track creates clips) | best: `TrackingSegmenter` | **not compiled** | off (E1 kept; would need UK review) | off | available, but E1 recommended |
| E2: score in clip selection (v3.9: vision rank features off in every build; highlights rank from audio + rule features) | best: `variants/full/selection.score_aware_select` | **not compiled** (audio-only `editloop.select`) | score on, vision off | score on, vision off | score on, vision off |
| Score-pressure weighting (highlight §3.3; Sony EP 4236307 A1 / GB 2616012 A pending) | common switch `Profile.score_pressure` → `editloop.select.story_score_arg` / `strip_pressure`, full `score_aware_select` | off | on, **switchable**; flag | on, switchable; flag | on, switchable; flag |
| **Typed filters/chips from ball or player tracking** (aces, winners, forehand/backhand, volley, lob, smash, save/dig, "Has verified highlight", bloopers, tracking-typed milestones, Serve/Return games from pose) | v3.9: **removed** (`typed_filter_by_tracking` deleted); `editloop.select.typed_filter` refuses tracking/pose/vision type sources | **never** | **never** | **never** | **never** |
| Typed filters from the **decoded score** (Won/Lost, "5-4 down", break/set point) | common index + US module | off until **Legal** clears; then ship a US update | on | on | on |
| Typed filters from **audio** (Long rallies by onset count, ace = lone serve onset, "longest rally" leaderboard) | common | off until **Legal**; then US update | on | on | on |
| Typed filters from the **user** (favourites, setup tags, "my points") | common | on; **flag** | on | on | on |
| Personal reels per player | v3.9 common `editloop.select.player_reel`: setup tags (team, serve order) + decoded score (served / team won), never tracked presence | on; **flag** | on | on | on |
| Vision rally cues (motion energy; pose hook) | common `editloop.motion` | off by default; when on, **live-play gate only** (`live_gate`: drops whole idle clips; never adds, splits or trims; '807/'160); **flag** | off by default; motion boundaries allowed (`motion_boundaries`) | same as UK | same as UK |
| 3D ball trajectory / height / 3D speed (D2) | best: `Ball3DTrajectory` (not built) | **not compiled** | **off (Maiden GB 2621269 B)** | off until built + ES read | allowed (not built in v1) |
| NN court-frame outputs (D3) | best (not built) | not compiled | allowed (none in v1) | allowed | allowed |
| **Automatic refereeing** (live/auto in-out calls presented as rulings) | best | per D3 design-around; flag | on | **off until Spanish counsel reads Foxtenn ES 2680393 B1** | on |
| Score bug / decoded score overlay | common | on (D1, accuracy only) | on | on; **flag for the ES read** (whether score awarding counts as refereeing) | on |
| Multi-phone capture / two-device buffer transfer | best: `MultiPhoneCapture`, `TwoDeviceBufferTransfer` | **not compiled** ('825, '478) | **held** (v3.9, PlayReplay EP 4323076 A1 check) | **held** (PlayReplay; Foxtenn MEDIUM–HIGH) | **held** (EU-wide; non-EU RoW could reopen after the check) |
| Cloud processing | best: `CloudProcessingClient` | **not compiled** (N3) | on (§6.5) | on | on |
| **Scorer** (v3.9 D1): forward-only, point decided once at point end, frozen; user taps/voice only | common `scoring/forward.py`, `scoring/rules.py`, `scoring/engine.make_scorer` | on | on | on | on |
| Whole-match decoder (Viterbi + forward-backward; Wingfield opposition switch) | best: `variants/full/scoring_global.py` + `scoring/decoder.py` | **not compiled** | off (`scorer="global"` switch) | off | off |
| Legal Q1 pending-until-next-serve (`pending_commit`) / Q2 players' score calls as voice corrections (`voice_edits`) / Q3 score-check prompts (`score_checks`) | common flags in `ForwardScorer` | off; **flag** | off; flag | off; flag | off; flag |
| Suggested backward fixes (ONE proposed fix; applied only on user approval, as edits with source "suggestion") | common `ForwardScorer.suggest/approve` (`Profile.suggested_fixes`) | on once the UI exists (Antony via Legal, 05:28); flag | on | on | on |
| **Whole-match decoder per country** (automatic forward + backward correction; Antony via Legal 05:46, list 05:59) | best: `variants/full/scoring_global.py` + common gate `scoring/region_config.py` (`decoder_allowed`, `MatchScoring`, signed `ConfigCache`) | **not compiled** | **OFF** | **ON** (EP lapsed; Spanish register to confirm) | ON only if BOTH storefront and location are allowed under a valid signed config. OFF: 18 UPC states, GB IE CH LI MC CZ SK HU HR GR CY TR AL MK SM. ON: ES NO IS PL RS ME BA MA MD TN KH GE LA + non-EPC storefronts. Missing or stale config = OFF; a match keeps the scorer it started with |
| Manual score anchors (user-typed score; mismatch → review flag; suggestions sorted by stored first-call confidence) | common `ForwardScorer.set_anchor` | on; flag | on | on | on |
| Pose-category play triggers (auto start/stop from pose classes; Sony EP 4212218 B1) | none (test `test_no_pose_category_play_trigger`) | **never** | **never** | **never** | **never** |
| Setup UI (N1), image-space predictor (N2), one ring buffer / no "save last N s" (N4), one-tap tagging (N5), heatmap not colour pipeline for triggers (N7) | common | on | on | on | on |

**Coach wishlist check** (`coach_wishlist.md`, read only and not edited). US-build effects:

| Wishlist item | US build |
|---|---|
| §1 #1 setup | Follows N1 |
| §1 #2 auto start/stop | Follows N4 |
| §1 #5 "rallies in the cloud" | Backup after on-device processing only (N3) |
| §1 #8 tagging | Follows N5 |
| §1 #9 milestones from tracking | Not compiled |
| §1 #10 longest-rally leaderboard (audio) | Flag |
| §2 #1 top 3 / #4 best shot | Audio-ranked |
| §2 #6 personal reels | Flag |
| §2 #7 bloopers | Not compiled |

**Cost of two app records + two pipelines (agent-days, estimate):**

| Work | Agent-days |
|---|---|
| SPM/KMP split into Core / Full / US modules + two Xcode targets / Gradle flavours | 3–4 |
| Two app records: bundle IDs, subscription groups, StoreKit config, ASO/screenshots per app, two TestFlight tracks | 2 |
| CI: EU runner for the full build, US-artefact symbol scan on `.ipa` + `nm`, two release lanes | 2–3 |
| Region gate (storefront + per-session coarse location, copy, denial path, evidence log) | 2–3 |
| ES fallback configuration + UK D2 profile + their tests | 1 |
| EU model hosting + region-pinned download | 0.5–1 |
| Second App Review submission and fixes | 1 |
| **Total** | **≈ 11.5–15** |

**iOS week 12: still holds, but with no slack left.**
- **What it costs:** ~12–15 agent-days spread over wks 6–11. The module split has to start by wk 6, before the iOS port hardens. Later, it means refactoring shipped code.
- **Real risks:**
  1. **Two App Review cycles.** Submit both by wk 11. The location-permission prompt gets review scrutiny.
  2. **Spain:** if Spanish counsel hasn't read Foxtenn by wk 11, Spain launches on the ES fallback (no auto-refereeing). That is a smaller headline feature in the first market, but not a slip.
  3. **Recall:** Gate E recall (0.93 vs 0.98) is the bigger schedule risk than the app split.
- If any of those fails late, the honest fallback is **"Vamos" (non-US) on wk 12 and "Vamos US" one to two weeks later**, rather than slipping both.


#### 2.8.9 Forward-only scoring (D1, v3.9): measured, plus Legal questions (design only; no legal conclusions)

**What is built** (PR #12, branch `feature/edit-loop-audio-segments`; draft, not merged):
- `scoring/forward.py` `ForwardScorer`:
  - `point_ended(ev)` commits the point once, from that point's own evidence;
  - `user_edit(i, winner)` applies a tap or voice correction and replays the score forward;
  - `set_anchor(state)` sets a manual score anchor;
  - `anchor_and_review(state)` runs the anchor plus the review loop.
- `scoring/rules.py` holds the state machine, split out of `decoder.py`. Both scorers build on it.
- `scoring/engine.make_scorer(profile)`.
- **Tests** (`tests/test_forward_scoring.py`, `tests/test_v39_rules.py`):
  - **Property test:** 60 random matches × 2 policies, with and without prompts. Evidence is streamed one point at a time. After every later point, all earlier commits and states must be **byte-identical** (pickle), with no user edit.
  - Voice edits are the only changes, and each one is logged.
  - A user edit recomputes the score deterministically.
  - An anchor sets the running score and never changes earlier points. An inconsistent anchor raises a flag and leaves earlier points unchanged; the suggestions are sorted by stored confidence.
  - Import guard: `forward.py` never touches the decoder, and has no beam, Viterbi or alpha names.
- **US artefact:** `scoring/decoder.py` and `variants/full` are excluded. The CI denylist adds the decoder symbols. A US artefact asked for `scorer="global"` still returns `ForwardScorer`.

**Manual anchors** (Antony via Legal, 05:07):
- The user types the score at any point. From there it is user-set truth, and scoring continues forward.
- Earlier points are never re-derived. A mismatch only raises "points a–b don't add up to your entered score, review?".
- **For Legal to check: the suggestion list is ONLY a sort of the committed points in the flagged span by each point's own stored first-call confidence, lowest first.** No alternative score history is built, scored or weighed. The user fixes points by tapping; a suggestion the user picks is applied as a user edit.

**Simulation** (`benchmarks/sim_forward_scoring.py`):
- Same truth and the same simulated evidence as `sim_scoring_decoder.py`: 40 seeds × 101 points, true winners real, evidence simulated.
- Point accuracy is the first call, without taps.
- Taps @99.9% = the smallest prompt rate over a τ sweep whose pooled point accuracy is ≥ 99.9%. For the global decoder it is the posterior sort / the confirm loop (batch 3).

| Scenario | Global decoder (full switch): acc / score right / taps@99.9% | **D1 point-end (default)**: acc / score right / taps@99.9% | + score checks (Q3): acc (taps) / score right / taps@99.9% | Pending to next serve (Q1): acc / score right / taps@99.9% |
|---|---|---|---|---|
| a=0.80 + parity | 0.859 / 0.73 / 76% (55%) | 0.788 / 0.09 / 99% | 0.960 (47%) / 0.93 / 89% | 0.752 / 0.18 / 95% |
| a=0.90 + parity | 0.926 / 0.87 / 54% (46%) | 0.871 / 0.13 / 93% | 0.988 (40%) / 0.96 / 72% | 0.825 / 0.33 / 77% |
| **a=0.90 + parity + calls 60%** | **0.978 / 0.98 / 10.5% (24%)** | **0.877 / 0.14 / 92%** | **0.993 (35%) / 0.99 / 70%** | 0.880 / 0.62 / 46% |
| a=0.95 + parity + calls 60% | 0.991 / 0.99 / 2.9% (17%) | 0.924 / 0.35 / 83% | **0.999 (27%) / 1.00 / 27%** | 0.945 / 0.77 / 65% |
| a=0.90 + calls + other courts (gated) | 0.980 / 0.96 / 16% (26%) | 0.883 / 0.17 / 96% | 0.993 (39%) / 0.99 / 70% | 0.891 / 0.58 / 78% |
| Weak geometry a=0.75 + calls | 0.934 / 0.90 / 47% (36%) | 0.736 / 0.06 / 95% | 0.974 (61%) / 0.97 / 75% | 0.783 / 0.30 / 87% |
| **No ball curve:** audio winner a=0.70 + calls 80% | 0.948 / 0.80 / 31% (34%) | 0.693 / 0.05 / 96% | 0.726 (7%) / 0.12 / 94% | 0.595 / 0.04 / 99% |

- **Calibration:** point-end confidence ECE is 0.02–0.03. In the sim that holds by construction; real calibration still has to be fitted.
- **Why point-end loses:**
  - Point accuracy sits below the evidence accuracy *a* because a wrong running score can end the match early, so later points become skips.
  - Score shown right collapses (0.14) because one wrong point carries forward until a user edit.
  - Parity cues (server, side) say almost nothing about who won the point that just ended. They only describe the state before the next point, so under strict point-end they can't be used except as a prompt (Q3).
- **Q2 voice corrections** (score checks on): 0.973 at 31% taps, score right 0.97, on the main row.
- **No ball curve:** in the audio winner + calls scenario, voice corrections reach 0.865 (score right 0.82) vs 0.693 at strict point-end. The EP margin path costs roughly 0.1–0.2 point accuracy vs ball-based evidence.
- **One anchor before point 50** (point-end, main row):
  - 98% of matches flagged; span 50 points; **22 review taps** per match;
  - score right rises from 0.14 to 0.53;
  - 99.9% still needs ~86% taps with the anchor plus prompts.

**Real signals, 17 Oct** (`benchmarks/eval_forward_labels.py`; 144 labelled segments, 101 points; in-sample):
- Evidence: SwingVision winner + server (prior 0.90 for every point) and gated callouts. There is no vision winner of our own yet.

| Config | First-call point acc | Score shown right | Taps to 99.9% (0 errors) | One anchor at segment 65 |
|---|---|---|---|---|
| Global decoder, SV + calls | 81.2% | 58.4% (final wrong) | 108 asks (τ 0.999) | n/a |
| **D1 point-end, SV + calls** | **82.2%** | **68.3%** (final right) | 144 (every segment) | flagged, span 65, 65 review taps → 93.1% / 50.5% |
| + score checks (Q3) | 82.2% (0 prompts fired) | 68.3% | 144 | 65 review taps → 97.0% / 91.1% |
| + voice corrections (Q2) | 82.2% (3 voice edits) | 63.4% | 145 | → 93.1% / 83.2% |
| Pending to next serve (Q1) | 73.3% | 59.4% | 133 | → 80.2% / 56.4% |
| Calls only (no ball curve), point-end | 22.8% | 0% | 144 | n/a |

- **Reading.** Real per-point evidence today has **no per-point confidence**: SwingVision gives a hard winner, and we score every point at 0.90. Every point therefore looks equally uncertain, prompts can't target errors, and both scorers need about one tap per point for 99.9%.
- On this match forward-only does no worse than the global decoder on first-call accuracy (82% vs 81%) and score shown right (68% vs 58%). That is because the global decoder's strength, parity + calls, is weak on these real callouts.
- **The lever is first-call accuracy with a calibrated confidence:**
  - our own per-point winner from ball + hit audio + in-point voice;
  - point-end detection (E1/E3);
  - a fitted calibration.
- At sim a=0.95 with Q3 prompts, 99.9% costs ~27% taps.

**US clip recall without motion boundaries** (17 Oct labels, current version):
- **0.911 / 0.613** (S3, audio only);
- 0.911 / 0.662 with the motion live-play gate, which drops whole idle clips only;
- EU with motion cues: 0.931 / 0.639.

**Legal questions** (flags, off by default; nothing decided here):
- **Q1. Pending to next serve:** could the between-point window count as "point end"? Numbers are above: it beats point-end on score shown right in the sim (0.62 vs 0.14), but not on real signals.
- **Q2. Players' own score calls as voice corrections:** does an ambient score call by our players count as a user voice correction?
- **Q3. Score-check prompts:** the shown score is checked against the next point's cues, and only the shown state is evaluated. A user prompt then follows. Is a prompt triggered by later cues acceptable? This is the biggest accuracy gain under D1.
- **Claim elements the pending-commit idea (Q1) might still touch**, Wingfield EP 3834171 B1 claim 1 / US 11,908,190 B2, for Legal to map:
  1. "Determine a playing field / a person / objects from camera data": unchanged by D1. The full build uses court, player and ball detection.
  2. "Flight curve of the object" and "using the flight curve to identify an event": present wherever ball tracking feeds the point winner. Avoided only on the no-ball-curve path (audio + voice).
  3. "Scores computed during the game": yes, a live running score is shown.
  4. "Corrected by backward scoring": Q1 commits once after the next serve's cues and never revises. Whether showing "(?)" and then committing counts as correcting a computed score is the question. We never display a provisional winner.
  5. (a) "Results tree of possible scores, each with a plausibility probability": Q1 scores the at most three immediate successor states of the one committed state (A / B / not a point) against the next cues. It is not a tree of histories, but it is a small set of weighted candidates for one step.
  6. (b) "Each checked for compatibility with detected events": the next-serve cues (server, side, call) are checked against each successor state.
  7. (c) "The rest checked for plausibility using the probabilities": the argmax over weighted options.
  8. "The real score is output": yes.
  9. Claim 2, 4-corner homography: our N1 setup uses court lines and a tap fallback. Map separately.
  10. Claim 8, net-post camera: not our setup (phone behind the baseline).
- **Same mapping, short form, for Q2, Q3 and anchors:**
  - Q2 compares the call with the shown score and with the last point flipped (two candidates, one step).
  - Q3 evaluates only the shown state. A mismatch prompts the user, who answers.
  - Anchors compare the typed score with the replay of committed winners. Suggestions are sorted by stored confidence only.

**Suggested backward fixes, user-confirmed only** (Antony via Legal, 05:28; both builds; `Profile.suggested_fixes` on in every profile (approved); the approve UI is still to build):
- **Trigger** (rule and consistency checks only). One of:
  - a manual anchor that the replay of committed points doesn't reach;
  - a gated players' score call that doesn't match the shown score;
  - an observed server / serve side (cue accuracy ≥ 0.9) that disagrees with the shown score in **two consecutive** pre-serve windows.
- **The ONE proposed fix:**
  - It is the smallest set (≤3) of committed points whose A↔B flip makes the replay pass a boolean consistency check.
  - Candidates are taken lowest stored first-call confidence first; ties go to the point nearest the conflict.
  - A score call only searches the current game. Other conflicts search back to the last anchor (≤40 points).
- **Message:** "points 12–15 look wrong, fix them?".
- **Nothing changes until the user approves.** `approve()` applies the fix as user edits with `source="suggestion"`, and the score from there on is replayed. `decline()` changes nothing.
- **For Legal (Wingfield EP claims 1/7, US claim 2):**
  - No tree or ranked set of probability-weighted score histories is kept.
  - Nothing is renormalised over candidate scores.
  - The only ordering is a sort by each point's stored confidence. The check is boolean.
  - Nothing is rewritten silently.
- **Tests:**
  - a committed point never changes without an explicit user action (property test, with and without a user present);
  - a suggestion leaves the state untouched until approved, and a decline changes nothing;
  - approving a suggestion equals the same manual edits;
  - an anchor suggestion is one fix and waits for approval.

| Taps per 100 points to reach 99.9% (one approve fixing several points = 1 tap) | Forward-only, no suggestions | + suggested fixes | + suggestions + one anchor at mid-match |
|---|---|---|---|
| **17 Oct real signals** (SV + calls; 101 points, 144 segments) | **143** | **144** (2 shown, 1 approved fixing 3 points; first-call point accuracy 82.2% → 85.1%, but score shown right 68% → 29%, see below) | anchor: no fix of ≤3 points exists (span 65); the review fallback takes 65 taps |
| Sim a=0.90 + parity + calls 60% | 92 | 80 (no τ: accuracy 0.912 at 16.5 taps) | 81 |
| Sim a=0.95 + parity + calls 60% | 83 | 73 (no τ: 0.950 at 15.6 taps) | **62** |
| Sim a=0.90 + calls + other courts | 96 | 88 | 88 |
| Sim no ball curve, a=0.70 + calls 80% | 96 | 143 (bad fixes declined still cost taps) | 111 |

- **Reading:**
  - On the real match, suggestions don't move the 99.9% tap cost. Our evidence has no per-point confidence (every SwingVision point is 0.90), so neither the τ prompt nor the lowest-confidence fix can target the errors.
  - The one approved fix corrected 3 points but made the *shown* score worse (68% → 29%). Two earlier compensating errors had been cancelling out. A correct local fix can expose a deeper mismatch, which the next anchor or call then flags.
  - In the sim, suggestions save 10–20 taps per 100 points. The best result under D1 is still score-check prompts (Q3): 27 per 100 at a=0.95.

**Legal rulings 05:41 and the per-country decoder (05:46).**
- **Q3 score-check prompts: SHIP** (`score_checks=0.1` in every profile):
  - (a) Whether to prompt is decided ONLY from the one shown state against the next point's cues: a likelihood ratio vs uninformative, or a clear gated call that differs from the shown score. Alternatives are never enumerated or weighted to decide.
  - (b) At most one obvious fix, computed after the decision. Nothing changes without a tap or spoken yes.
  - (c) No auto-accept: an unanswered prompt leaves the score unchanged.
  - (d) Every answer is logged (`ForwardScorer.log`).
  - (e) Options are fix / keep / free edit.
- **Q2 players' spoken score calls: SHIP as user input** (`voice_edits=True`):
  - (b) A call that only changes the point just committed becomes a user edit, with "Heard 15–30, updated" and one-tap `undo_voice()`.
  - (a) Any other call is an anchor going forward.
  - (c) Earlier conflicts are flagged, with at most one proposed fix that the user must approve; never silently rewritten.
  - (d) Only clear score-shaped calls through the callout gate count: p_src ≥ 0.5 and ASR ≥ 0.8.
- **Q1 hold-until-next-serve:** kept in code, **disabled**. `make_scorer` always uses point-end.
- **Kept:**
  - the import guard;
  - the byte-identical property test;
  - no lattice search in the US scoring package (test: no "viterbi", "beam" or `decode(` in the US artefact's `scoring/`);
  - suggestion lists as a plain sort by stored confidence.
- **Flag:** `pose/syllables.py`, an unsupervised pose-clustering research tool in common code, contains a "sticky Viterbi" label smoother. It has nothing to do with scoring, but it ships in the US artefact; Legal to say whether it should be excluded.
- **Taps per 100 points, 17 Oct labels** (calibration = leave-one-out P(SwingVision winner right | ending category) + P(point | SV matched); in-sample, one match):

  | Config | First-call point acc | Score shown right | Taps @99% | Taps @99.9% |
  |---|---|---|---|---|
  | Forward-only, calibrated | 74.3% | 20.8% | 89 | 143 |
  | **Shipped: Q2 + Q3 + suggestions, calibrated** | 77.2% | 7.9% | **89** | **143** |
  | Q3 only, calibrated | 93.1% (85 prompts) | 92.1% | 114 | 114 |

  Legal's ~27 is **not reached** on real data:
  - the calibration has almost nothing to work with (SwingVision ending categories barely separate right from wrong, and calibrated first-call accuracy fell from 82% to 74%);
  - only 3 score calls were heard in the whole match.
- **Simulation, taps per 100 points** (40 seeds):
  - Q3 alone: a=0.90 + calls → 0.997 at 27 taps, 99.9% at 51; a=0.95 → **99.9% at 19**. This matches Legal's ~27 only with per-point evidence of a≥0.90 and calibrated.
  - Shipped Q2 + Q3: a=0.90 + calls → 0.952 at 16 taps, and neither 99% nor 99.9% is reached. A Q2 anchor makes the shown score match the call, so Q3 stops prompting about earlier winner errors.
  - **Engineering recommendation (for Legal):** keep Q2(b) last-point edits, but route a further-back Q2 conflict into the Q3 prompt (fix / keep / edit) instead of anchoring forward. Not changed here, because it departs from the Q2(a) ruling.
- **Per-country decoder:**
  - `scoring/region_config.py`:
    - the decoder runs only in the full app, under a valid signed config, when BOTH the storefront and the per-session coarse location are allowed;
    - denied or unknown location means forward-only;
    - US is always OFF.
  - The config is signed and cached. The platform public-key check (Ed25519) is injected; there is no verifier in the Python reference, so nothing is trusted there. Stale after 7 days. Rollback to an older version is refused. Missing, unverifiable or stale config means OFF.
  - `MatchScoring` fixes the scorer at match start. A region move or config change mid-match is logged and ignored, and only an explicit `user_rescore` changes it.
  - **Tests:** gating truth table (15 cases); missing, bad, stale or unverified config = OFF; switching countries on; rollback refused; a mid-match move plus config flip leaves committed points byte-identical; the US artefact scan has 0 decoder hits and contains no `decoder.py`.
  - **OFF by default:** US; the 18 UPC unitary states (AT BE BG DE DK EE FI FR IT LT LU LV MT NL PT RO SE SI; matches eu_uk_clearance.md §3.1); GB and ES (validation unconfirmed); **IE** (added: INPADOC shows an IE national record, FG4D; Legal to confirm).
  - **ON:** every other full-app storefront. **Legal should check** the EPC states outside the UPC, where a national validation may exist but none was visible: CH, LI, NO, IS, PL, CZ, SK, HU, HR, GR, CY, TR, RS, AL, MK, ME, SM, MC, plus the extension/validation states BA, MA, MD, TN, KH, GE.

**Legal rulings of 18 Oct 2026, 05:55 and 05:59 (applied).**
1. **Decoder country list (05:59, eu_uk_clearance.md §9).** This supersedes 05:46/05:55.
   - **OFF:** the 18 UPC states; GB IE CH LI MC CZ SK HU HR GR CY TR AL MK SM; the US (compiled out).
   - **ON:**
     - **ES** (EP lapsed, no translation; the Spanish register is still to confirm);
     - NO, IS, PL, RS (lapsed), ME, BA, MA, MD, TN, KH (never validated), GE (not covered) and **LA** (Legal 18 Oct, batched memo: Laos's EPO validation took effect in 2024, after Wingfield's 2019 PCT filing, so not covered, same as GE);
     - every non-EPC full-app storefront.
   - ~~Flag: LA stays OFF pending Legal.~~ Resolved 18 Oct: **LA ON** (commit 6ada837 on PR #12; test `test_legal_laos_on`).
   - Spain's multi-phone hold (Foxtenn) is unaffected.
   - Code: `scoring/region_config.py`. Tests: `tests/test_decoder_region_gate.py`, covering the full list and the truth table.
2. **Q2 amended (05:55).** A spoken call is applied as a voice fix only when it changes just the last point. Any older conflict goes to the Q3 tap prompt (fix / keep / edit) with **no re-anchoring**. Test: `test_q2_older_conflict_goes_to_q3_prompt_without_reanchoring`.
   - **17 Oct, calibrated, Q2 (last point) + Q3 + suggestions:** first-call point accuracy 93.1%, score shown right 92.1%. Taps per 100 points: **115 @99% and @99.9%**, vs 89/143 under the 05:41 Q2.
   - **Sim, shipped config:**
     - a=0.90 + calls: 0.979 at 21 taps, 99% at 51, 99.9% at 99;
     - a=0.95 + calls: 0.990 at 9 taps, **99% at 20**, 99.9% at 87.
   - The masking problem is gone (score shown right 0.99 in the sim). Reaching 99.9% still depends on a calibrated per-point winner (§2.9).
3. **`pose/syllables.py` (sticky Viterbi)** is excluded from the US artefact (`EXCLUDE_US`); `pose/analyze.py` loads it lazily and skips syllables if it is absent. Enforcement:
   - the denylist adds `sticky_viterbi` / `viterbi`;
   - the US-artefact test asserts no `syllables.py`, no "viterbi" anywhere in the artefact, and that `pose.analyze` imports without it.
   - Research and dev builds keep it.

**Week-12 effect.**
- Code: forward scorer, anchors and flags are built in Python (~1 day). The Swift/KMP port is smaller than the decoder's (~1–2 agent-days, inside the wk 5–9 scoring budget).
- **Schedule holds.** The **product promise changes**: with D1 and today's evidence, "99.9% with ~20% taps" is no longer supported. Honest v1 target: 99% at ~35% taps with Q3 prompts, if Legal clears Q3, and only with a calibrated per-point winner of our own (a≥0.90). Without Q3, plan on manual score confirmation or anchors at changeovers.


### 2.9 Point winner v1: who won each point, from video (engine-v2 step 2; design + stage plan, 18 Oct 2026)

**Target.** At least **98% first-call winner accuracy**, with confidence calibrated well enough to reach **99.9% with ≤10 taps per 100 points** in the EU build. SwingVision manages 83/100 (§2.8.4b). The output feeds `ForwardScorer` as the per-point `p_a` (D1). The point is committed once at point end and the confidence decides whether to prompt.

**State of the art (bounded look, 18 Oct).**
- **Ball tracking.**
  - TrackNetV2/V3 (MIT): tennis F1 ≈ 97% at game level on broadcast data.
  - TrackNetV4 (ICASSP 2025; motion-attention maps, plug-in for V2/V3): +0.2–1.5 pt F1. On a harder "new tennis" set it is only ~88% F1, which is closer to our amateur phone footage.
  - Our repo has the TrackNetV3 badminton weights plus HSV. The 3-frame tennis TrackNet (yastrebksv) is on the Mac: research measurement only, licence to verify.
- **Players / racket.** RF-DETR Nano/S/M/L is Apache-2.0 (XL/2XL are PML) and has a keypoint preview. It is the product path. Ultralytics YOLO11-pose (AGPL) is used for internal measurement only and never ships.
- **Shot / outcome events.**
  - F3ED (NeurIPS 2024) labels each shot with 29 classes, including outcome (in / winner / forced / unforced error). Best open F1 on TenniSet is only ~0.54.
  - Rule-based end-of-rally logic works well when tracks are good (SportsNGEN, 25 Hz tracking): ball passes a player, ball dead near the net, out-of-bounds bounce, double bounce.
  - Broadcast systems (tennis-vision) lean on scoreboard OCR to fix outcomes. That option doesn't exist for amateurs.
- **In/out.** Hawk-Eye uses multiple calibrated cameras. From one phone, bounce position with a ground homography is good to roughly ±10–30 cm near the far baseline. So line-close calls must abstain, not guess.
- **Open data.**
  - TrackNet tennis (10 broadcast games; MIT code, research data).
  - TenniSet (broadcast, research-only labels; check per use).
  - ShuttleSet (badminton, rally outcomes; CC BY-NC-SA, research only).
  - Roboflow Universe tennis-ball / player sets (licence varies per set; use only CC BY / MIT / Apache).
  - No open, licence-clean amateur point-outcome dataset found. **Our own taps and CC footage pre-labels are the training loop.**

**Layers** (all US-compatible if the fusion is GBDT/LR, N1; no beam, Viterbi or cross-point smoothing, D1):

| # | Layer | Inputs | Output | Main failure modes | 17 Oct errors it should fix |
|---|---|---|---|---|---|
| L1 | Point-ending event | ball track + bounces (court homography **per camera view**), last audio hit | net / out (long, wide) / double bounce / unreturned / unknown, with confidence | ball lost in tree shadow or the far court; line-close bounces; let/fault confusion on serve; ball hidden behind the net post | SV "error by wrong side" cases; endings SV logs as winners that were really out |
| L2 | Last hitter / team | audio hit times + ball direction after the last hit (towards / away from camera) + player boxes near the ball at contact | team that hit last (A/B) | doubles net-player poaching; volley/half-volley close to the net; occlusion by the near player; ends swap at odd games (handled with the score prior) | SV winner flips where the ending type is right but the team is wrong |
| L3 | Reaction cues | pose / box motion 0.5–3 s after the end; audio (shouts, "vamos", "sorry", "out") | P(team A celebrates) | polite players; walking to pick up balls looks the same for both; far-team pose is small | ambiguous endings (net cord, mis-hits) |
| L4 | Score / serve prior | `ForwardScorer` state (server, side, ends from games played), serve-count audio | prior P(A), ends mapping, double-fault prior | wrong server/ends if earlier points are wrong (this is why D1 keeps it frozen per point) | 2nd-serve faults, ends-mapping errors |
| L5 | Calibrated fusion | L1–L4 features | P(A wins point); abstain when unsure → tap prompt | over-confidence on new courts (recalibrate per match from the first taps); class imbalance | everything; sets the taps-per-100 trade-off |

**Rule core** (L1 × L2): winner = the last hitter if the ending is "unreturned / double bounce on the far side", otherwise the opponent (net / out). In rec doubles, errors dominate. So L2 plus a solid net/out vs unreturned split carries most of the accuracy, and L3/L4 settle the ambiguous rest.

**Stages, each measured on the 17 Oct labels (fit on points 1–50, test on 51–101, then swap):**
- S0: tracks.
- S1: L2 alone.
- S2: L1 + L2 rule core.
- S3: + L4 prior.
- S4: + L3.
- S5: LR/GBDT fusion + calibration.

Each stage reports first-call accuracy, ECE, and taps per 100 at 99% / 99.9% (EU; US without anything US-excluded), plus the per-layer error contribution: points fixed or broken relative to the previous stage.

**Camera robustness (Antony's requirement).** The 17 Oct phone was re-aimed several times: the contact sheet shows 4 fixed views, the longest 42 and 29 samples. The old pre-label gate rejected the whole match after 22 s.
- The new gate (`tools/cc_footage/camera_gate.py`, branch `fix/camera-gate-adaptive`) splits a match into piecewise-fixed views and fits one court per view.
- Point-winner geometry must always use the view's homography and never a single per-match court.
- Bumps inside a view (≤6% of width) are absorbed by alignment.

**Training-data loop.**
1. CC footage pre-labels (`feature/cc-prelabel`; now accepts bumped and re-aimed phones): ball, bounces and players per rally, as unverified features.
2. User taps and Q3/Q2 answers: every confirmed point is a labelled example, logged on device. Upload needs opt-in.
3. Public sets with commercial-clean licences only (Apache / MIT / CC BY) for pretraining the ball and player models. Research-only sets (TenniSet, ShuttleSet, TrackNet tennis data) are for benchmarking and not shipped.
4. Calibration is refreshed per court/session from the first taps (temperature scaling, a monotone map that can't reorder points).

**US build.** L1–L5 use no tracking for clip boundaries (N2), no pose-category triggers (N3) and no 3D physics (N5). L5 is LR/GBDT (N1), with no sequence decoding across points (D1). Tracks feed only the per-point winner probability and the score bug, never clip selection (E2).

**Stage results (18 Oct, §2.8.4b).** First run on the 17 Oct tracks: every stage, US and EU, lands at 58–62% first call (majority baseline 59.4%, SwingVision 83%), with 96–100 taps per 100 points for 99%/99.9%. The S0 tracks are the bottleneck: the far team is never detected at 640 px and the end-anchored window misses the last contact on 43% of points. S0 v2 is next.

Re-run on the S0 v2 tracks (18 Oct, §2.8.4b): the far team is now boxed at the last contact on 68/101 points (v1: 0) and the window holds the last contact on 97/101, but every stage is still 56–61% first call with 95–100 taps per 100. The ball track around and after the last contact is the next bottleneck: the hitter cues disagree with each other about half the time and a bounce is found on only 29/101 points.

Diagnosis and hard deductions (18 Oct, §2.8.4b): the main cause is the anchor. Our last audio hit is more than 3.5 s late on 42/97 points because of post-point ball feeding. A near-box merge bug and a bad view-0 court fit are also fixed. A hard-deductions layer (S6) lets only proven rules override. Break length plus the score state is 11/11 correct, which lifts EU to 66.3% first call (88 taps/100 @99.9%). US keeps it as a flag only (55–57%, 96 taps). The whole-point v3 tracks (ETA ~16:15 CEST) feed the ball-path rally end and the ball rules.

#### 2.9.1 Imperfect mounts: camera motion, partial court, mount in view, pre-recording setup check (v4.4, extended 18 Oct Antony; branch `feature/robust-camera`, draft, stacked on PR #13, not merged)

Goal: keep working where SwingVision breaks: a phone that moves or gets bumped, a court or players partly out of frame, and the mount itself in the picture. Code: `opencourtvision/robust/` (camera_motion, framing, occluders, perturb). Benchmark: `benchmarks/robustness.py` (numbers in §2.8.4b).

**Camera motion (engine-v2).**
- Global motion: phase correlation of each analysis frame against the framing at match start, using only static background and court lines (players and the ball are too small and too fast to move the correlation peak). Measured noise on the 17 Oct thumbnails is p99 0.06 px.
- Shake: a frame-to-frame step above 0.6 px, or 2 s RMS above 0.35 px, marks the samples **unreliable**.
- Bump: a jump of 3 px or more within 1 s, then still for 3 s. Drift: a slow change of 2 px or more. Either one triggers an **automatic court re-fit**, following N1 (auto-fit, then accept/retry):
  - the new H is translate(offset) @ H_ref;
  - it is accepted when the last stable frame before the move, shifted by the measured change, matches the current frame (NCC ≥ 0.5);
  - otherwise it retries for 12 samples. The user can still re-tap 4 corners (N3); lines are never dragged (N4).
  - Until the re-fit is accepted, samples are unreliable.
- The real 17 Oct video moves too: 19 camera moves were detected, including two bumps of about 25 thumbnail px at about 45:24 and 1:13:57 into the video. The re-fit handles them; 87% of samples stay reliable.
- **Low confidence degrades, never drops:**
  - `MotionCues.decide()` returns no decision when fewer than half the samples in its window are reliable, and a point with no decision is kept. The point's boundaries, score and audio cues carry it.
  - When less than 50% of the match is reliable, the whole match runs in audio mode (audio plus score prior).
- **v4.5 (c3652d3): continuous tracking.** Offsets are tracked frame to frame (keyframe-chained, re-snapped to the reference when it matches) instead of re-fit per event, so a continuously panning camera now stays in full vision mode (reliable 0.989, was 0.003; pan taps/100 US 74.3 → 69.3, EU 74.3 → 70.3). Numbers in §2.8.4b.
- **US build:** boundaries come from audio only. Tracking and motion only keep or drop a candidate, as before. Camera handling changes which points are kept, never where a clip starts or ends (benchmark: US boundary change is 0.0 s under every perturbation).

**Partial court.**
- Visible share is the part of the court (plus run-off) whose image falls inside the frame and outside any occluder.
- Vision mode:
  - **full** at ≥ 0.80;
  - **partial** at ≥ 0.35, where cell-count thresholds (idle/fill) scale with the visible share and only the visible side gives point-winner evidence (`framing.point_evidence`: per-side log-odds weighted by visibility, used only when ≥ 50% of that side is in frame);
  - **audio** below 0.35.
- With both sides out of view, a point is still scored from the score prior plus audio, never dropped.

**Mount in view (static occluders).**
- Example: the teal AcePad suction cup on the right edge of Antony's 9 Oct padel video.
- `occluders.detect_occluders` finds regions that stay still across the match:
  - low temporal std over subsampled frames;
  - and either smooth/defocused (low gradient), or smeared once the camera's own motion is compensated (it is fixed to the phone, not the scene);
  - and connected to the frame border, at ≥ 0.4% of the frame.
- Confidence is high when the region stayed put while the scene moved, low when the camera never moved.
- The mask is applied to:
  - court detection and global motion (excluded from correlation, because a mount pins the offset to zero);
  - re-fit features (`feature_mask`);
  - motion-energy cells (`cells_mask`);
  - ball and player detections (`drop_masked`).
- The occluded court share counts as not visible.
- The benchmark uses a **simulated** mount (half-disc, right edge, 12% × 35%). The real 9 Oct padel footage has not been run yet.

**Pre-recording setup check (extends the framing check above; Antony approved 18 Oct; spec only, no UI yet; `framing.framing_check` + `framing.setup_check`).**

Live, on-device, a few seconds on the camera preview at about 2 Hz after the N1 auto-fit (and again lightly during play for motion/occluders). Recording is never blocked: the user can tap **Record anyway**. The result is written into match metadata so later accuracy can be correlated with setup quality.

**UX flow.**
1. Phone on the mount, preview open → auto court-line fit runs (N1).
2. Checklist panel shows each item green / amber / red with a one-line tip. No multi-screen wizard.
3. User fixes what they want (or ignores) → **Record** or **Record anyway**.
4. During play, the same motion and occluder signals keep warning ("Camera moved, re-fitting the court"; "Re-fit failed, tap the 4 corners") without stopping capture.

**Checks, triggers and tips** (plain one-liners; keep the existing mount wording):

| # | Check | Trigger | Tip (shown) |
|---|---|---|---|
| 1 | Whole court visible | Court-line fit confidence < 0.90, or any of the 4 corners / a baseline or sideline missing from the fit; or visible share < 98% | "Court cut off: N% outside the frame" + side ("far side cut off (far baseline out of frame)" / "near side cut off"). "Step back or use 0.5× so all four corners show." |
| 2 | Phone height and angle | From the fitted court: camera height outside ~2.0–4.0 m **estimate**, or pitch so the far baseline subtends < 8% of frame height | "Raise the phone" / "Tilt down a little so the far baseline is in view." |
| 3 | Mount or obstruction in view | Static occluder ≥ 0.4% of the frame (existing detector); court share included when ≥ 1% | "Mount in view at the right edge (N% of the frame, hides M% of the court): rotate or slide the phone." |
| 4 | Steadiness | Gyro RMS (when available) or 2 s frame-offset RMS > 0.35 px | "Phone unstable: mount it or rest it on something." |
| 5 | Lighting / backlight | Mean luma < 40 or > 220, or near/far luma ratio > 3:1 (backlit far court) | "Face away from the sun" / "Move so the court is evenly lit." |
| 6 | Lens choice | Active lens is 1× while fit confidence < 0.90 or visible share < 0.95; or 0.5× with visible share > 0.99 and mount ≥ 1% of frame | "Switch to 0.5× to fit the whole court." / "1× is fine; the mount is eating the wide shot." |
| 7 | Player at frame edge (during play) | A player box within 2 px of the border | "A player is at the frame edge." |

**Data captured** (match metadata, on device; upload only with opt-in):
- `setup_check.ts`, per-item `{ok, value, tip_id}`, overall `grade` (pass / warn / fail).
- Court-fit confidence, missing corners/lines, visible share, estimated height/pitch, occluder mask summary, steadiness RMS (gyro + frame), luma stats, lens (0.5× / 1×), proceeded_anyway bool.
- No frames stored by the check itself.

**Engine stages it improves.**
- Point winner S1–S5: fewer bad homographies and partial-court points → cleaner L1 bounce/out and L2 last-hitter.
- Segmenter: steadier framing → fewer motion-cue dropouts (§2.9.1 degrade path).
- Camera / reel: height + lens tips cut the far-partner-out and pre-serve empty-court failures MD has been failing.

**Expected impact (estimates; mark as such until measured).**
- **Estimate:** +3–8 pt first-call winner accuracy on matches that today start with cut-off or unstable mounts; **estimate** −5–15 taps/100 on those matches. Clean mounts: near zero change.
- Correlation report: after ≥ 5 labelled matches, plot setup `grade` vs first-call accuracy and taps/100.

**US / EU.** Advice and metadata only. Neither build changes score correction, clip boundaries, or the decoder switch. Fine in both.

**Acceptance tests.**
1. Synthetic: cut far baseline → tip #1 fires; restore → clears within 1 s.
2. Synthetic mount disc (12% × 35%, right edge) → tip #3 matches the existing warning text.
3. Shake the phone (RMS > 0.35 px for 2 s) → tip #4; stop → clears.
4. Force 1× with court < 95% visible → tip #6 suggests 0.5×.
5. Tap **Record anyway** with all red → recording starts; metadata has `proceeded_anyway=true` and per-item fails.
6. US and EU builds: identical check code path; no score-module imports in the check package.

#### 2.9.2 One-time court and player setup at match start (Antony approved 18 Oct; builds on N1 + N5)

A short setup right after the pre-recording check (or on first open of a new match). Confirms the court once and tags the players once; both are reused for every point and every camera view. Re-fit after bumps uses the stored court as the reference (§2.9.1), not a cold start.

**UX flow.**
1. **Court.** Auto-fit runs (N1). Overlay shows the fitted court for confirm. Accept → done. Adjust → **re-tap the four corners on the raw frame** (N1: no dragging or nudging of system-drawn lines; redo = re-tap). Overlay then confirms only.
2. **Players.** Freeze a recent preview frame (or the live frame). User taps each player once (2 in singles, 4 in doubles) — N5. For each tap: assign **team** (Us / Them) and **side** (near / far, or left / right on serve). Optional: type a short name.
3. **Done** → tags and court are locked for the match. Changeovers and ends-swaps update side from the score rules, not from re-tagging. User can re-open setup mid-match (rare) via settings; that starts a new setup epoch in metadata.
4. After a bump/drift re-fit (§2.9.1): if auto re-fit accepts, keep the same court id; if it falls back to 4-corner re-tap, keep player tags and only refresh H.

**Data captured** (match metadata + on-device profile; private labels never committed):
- Court: `court_id`, 4 corner image points, H, fit confidence, lens, timestamp, setup epoch.
- Players: `player_id` (local), team, side at setup, optional name, tap image point, appearance descriptor **after** the tap (clothing histogram + bbox aspect) used only for frame-to-frame continuity (N5; no auto-clustering into identities).
- Sport / format already chosen elsewhere (golden point, etc.) is referenced, not re-asked here.
- Each confirmed setup is itself a labelled example (court corners + player boxes) for the training loop (§2.9).

**Engine stages it improves.**
- Point winner **S1 (L2 last hitter)** and **S3 (L4 serve/ends prior):** known team + side → server and last-hitter attribution without guessing who is who.
- **S2 (L1+L2)** and **S5 fusion:** stable H and IDs cut geometry and identity noise that currently dominate errors.
- Segmenter: optional, via cleaner motion cells once players are known near/far.
- Camera / reel: server identity for pre-serve framing (the P101 failure mode) uses setup side + serve contact, not a guessed box.

**Expected impact (estimates).**
- **Estimate:** +5–12 pt first-call accuracy once S0 tracks see both teams, mostly via L2/L4; **estimate** −10–20 taps/100 on doubles where identity swaps cause wrong winners today.
- Without setup tags, identity falls back to near/far heuristics (current behaviour); setup is not required to record, only to unlock the ID path.

**US / EU.** Setup UI and tags are common. They feed per-point winner probability and the score bug only — not clip selection (E2) and not score-correction prompts. Fine in both builds. Appearance descriptors stay on device unless the user opts into upload.

**Acceptance tests.**
1. Doubles: 4 taps → four IDs with team+side; continuity ID ≥ 0.95 of player-frames on a held-out 3-match set (existing N5 gate).
2. Singles: 2 taps; third tap refused with "singles has two players".
3. Court accept path: auto-fit ≥ 0.90 → one tap Accept → H stored; no line-drag controls exist in the UI (N1).
4. Court adjust path: Re-tap → four raw-frame taps before overlay lines → new H; old overlay discarded.
5. Bump re-fit: after a 25 px jump, accepted translate(offset)@H_ref keeps the same `court_id` and player tags.
6. Point-winner: with tags, L2 team accuracy on a labelled doubles match beats the no-tag baseline by ≥ 5 pt **estimate target**; wire as a real gate once S0 v2 lands.
7. US build: setup module does not import clip-selection or score-correction code.


## 3. On-device vs cloud

| Criterion | On-device (Core ML / ANE + Vision) | Cloud GPU |
|---|---|---|
| Cost per match-hour | ~$0 marginal (user's battery) | **Estimate:** a few US cents of GPU per match-hour if only rally windows are processed, *plus* storage/egress. The bigger cost is user upload: Antony's 86-min 4K file is 3.4 GB (an exported file; native 4K60 HEVC capture is ~0.4 GB/min, ~10× larger, §5.1, §0.2 #18) |
| Latency to results | **Estimate:** ~10–25 min per match-hour on a recent iPhone (rally windows only, hardware HEVC decode), to be measured | Upload time dominates (minutes to an hour on home Wi-Fi), plus queue |
| Privacy | Video never leaves the phone (matches the ROADMAP "private and on-device" pillar) | Needs consent, retention policy, GDPR (EU user base: Spain) |
| Battery / thermal | Sustained ANE load throttles. Run while charging/idle with a background processing task, or in the foreground with progress. Batch overnight | None on the phone |
| Model size | Budget ~50–150 MB total in the app (on-demand resources for per-sport models). Whisper large-v3-turbo (~0.8 B params) is too big, so use Apple on-device speech or a small Whisper | Unconstrained |
| Android parity | Apple Vision has no Android equivalent. Need our own detector+pose exported to LiteRT/ONNX, and device fragmentation is real | Same pipeline everywhere |

**Recommendation: hybrid, on-device first.**
- **On-device:** all v1 analysis of recorded video. It's free to run, private, and needs no upload. Use Apple Vision where it is good (people, pose). Our own Core ML models cover court, ball, bounce and shot.
- **Cloud (opt-in, later):** (1) training, labeling and eval infrastructure (internal); (2) opt-in "re-analyse with a newer model" or sharing reels; (3) Android low-end fallback.
- **Portability rule:** every model we own exists as PyTorch → ONNX → {Core ML, LiteRT}. Apple Vision is an iOS accelerator, never the only implementation.

**Compute estimate (labelled estimate):** a doubles match like Antony's 17 Oct one (86 min, 101 points, 554 shots) has ~15–20 min of in-rally video. Ball net at 512×288, every frame at 60 fps or every 2nd frame: ~30–60k inferences. Detector+pose only in ±0.75 s hit windows: ~554 × 1.5 s × 15 fps × up to 4 crops ≈ 50k small crops. Both are well within a phone NPU's budget in a 10–25 min batch. **Measure this in week 5** (§6).

### 3.1 On-device VamosVision across phone hardware (v3.4; CEO for Antony)

*Engineering calls, checked against vendor docs on 18 Oct 2026 (sources at the end of this section). Every latency and timing figure here is an **estimate** until it's measured on the §3.1.6 devices.*

**Facts that drive the calls.**
- **NNAPI** has been deprecated since Android 15. Google's path is the **LiteRT `CompiledModel` API**: you list accelerators (NPU, then GPU) and it falls back to CPU/XNNPACK by itself, including partial delegation of unsupported subgraphs.
- **LiteRT NPU support (LiteRT 2.3, Oct 2026):**
  - Qualcomm AI Engine Direct/QNN: SD 8 Gen 1 → 8 Elite Gen 5, AOT or on-device compile.
  - MediaTek NeuroPilot: Dimensity 7300 → 9500, AOT or on-device.
  - Samsung Exynos AI LiteCore: Exynos 2500/2600.
  - Google Tensor SDK: **G5/G6 only**, beta, AOT only. **Tensor G4 has no public NPU path, so it runs on GPU.**
- **RF-DETR** exports natively to Core ML `.mlpackage` (FP16 is the only precision the ANE runs, at a measured accuracy cost), LiteRT (FP32, via litert-torch), ONNX, and ExecuTorch (CoreML/QNN). Its TFLite INT8 route through onnx2tf is marked experimental.
- **coremltools** no longer has an ONNX front end, so Core ML is converted from PyTorch directly.
- **Qualcomm AI Hub** (compile + link to a QNN context binary, profiling on real S25/S26; AIMET quantization) works as a profiler and quantizer even if we ship through LiteRT.

#### 3.1.1 One export path per platform (call: LiteRT is the single Android runtime)

The canonical artefact is **PyTorch FP32 → ONNX**. That ONNX graph is the reference for op coverage and numerics and for the Python reference engine. Device artefacts are built from the same checkpoint, and every one carries the manifest hash of §6.5 in `scoring_engine_design.md`.

| Platform | Export path | Primary accelerator | Fallback |
|---|---|---|---|
| iPhone A16–A19 Pro | PyTorch → coremltools (`torch.export`) → `.mlpackage` ML Program, FP16; WhisperKit for ASR | ANE (`computeUnits = .all`); A19 Pro GPU neural accelerators are picked up by Core ML | `.cpuAndGPU`, then CPU |
| Pixel, Tensor G5 | PyTorch → litert-torch → `.tflite` → AOT compile with Tensor SDK | TPU via `CompiledModel` NPU | GPU (ML Drift) → XNNPACK |
| Pixel, Tensor G4 | same `.tflite` | **GPU** (no public TPU path) | XNNPACK |
| Galaxy S25/S26 + Xiaomi/OPPO/vivo on SD 8 Elite / Gen 5 | same `.tflite` → LiteRT QNN, AOT per SoC (SM8750/SM8850); profile and quantize on AI Hub | Hexagon HTP | Adreno GPU → XNNPACK |
| Galaxy on Exynos 2500 (Z Flip7) | same `.tflite` → LiteRT Exynos AI LiteCore (built against API 36) | Samsung NPU | Xclipse GPU → XNNPACK |
| Xiaomi/OPPO/vivo on Dimensity 9400/9500 | same `.tflite` → LiteRT NeuroPilot, AOT or on-device | MediaTek APU | Mali/Immortalis GPU → XNNPACK |

**Calls:**
- No direct QNN-SDK or NeuroPilot-SDK integration: one `.tflite` per model, with per-SoC AOT variants delivered as Play AI packs.
- **Android ships GPU-first.** The GPU delegate is the baseline every supported phone must pass. NPU is turned on per (SoC, accelerator) through a remotely updatable **allowlist**, only once that combination passes the parity gate (§3.1.2).
- **The decoder, fusion and rules stay on CPU in float64**, in deterministic code (Swift on iOS, a Kotlin port on Android), golden-tested against `scoring/decoder.py`.

#### 3.1.2 Quantization per model + the accuracy-parity gate

| Model | Apple | Android NPU | Android GPU | Why |
|---|---|---|---|---|
| RF-DETR Nano (players/rackets; runs only in ±0.75 s hit windows) | FP16 | W8A16 (INT8 weights, 16-bit activations); FP16 if it fails the gate | FP16 | Transformer attention/LayerNorm is fragile under full INT8. The volume is small (~50k crops/match), so speed isn't the bottleneck |
| TrackNet-style ball tracker (every 1–2 frames, 512×288) | FP16 (W8 palettized if size matters) | **INT8 W8A8**, calibrated per sport and lighting; QAT if the peak shifts > 0.5 px | FP16 | Plain CNN heatmap, quantizes well. This is where the compute goes, and the only model we want running live |
| Silero VAD + keyword spotter | CPU FP32 / INT8 | CPU | CPU | Tiny models; CPU is deterministic |
| Whisper small (EN/ES, score grammar) | WhisperKit Core ML FP16 encoder on ANE | whisper.cpp q8_0, CPU (GPU optional) | same | Runs only on between-point windows (~8–10 min of audio per match-hour). q5 is a size fallback if q8 fails the WER gate |

**Parity gate (extends G-S8 in `scoring_engine_design.md` §6.5).** Run every (model build, SoC, accelerator) on the frozen G-S8 set:
- **(a) Per model, vs PyTorch FP32:**
  - detector mAP50 ≤ 1.0 pt lower overall, and far-player recall ≤ 1.0 pt lower;
  - ball F1 ≤ 0.5 pt lower, median position error ≤ +0.5 px;
  - score-call WER ≤ +0.5 pt.
- **(b) End to end, vs the reference engine:**
  - the **decoded score timeline is identical**, and so is the ask set;
  - per-point posteriors match within **1e-3 on Apple** (same Core ML numerics as the cloud path) and **1e-2 on Android/LiteRT** (different numerics, so parity is tolerance-based);
  - any point whose posterior is within the tolerance of τ is asked on every platform (the deterministic tie-break from §6.5).
- **A failure removes that (SoC, accelerator) from the allowlist**, so it falls back to the next accelerator, which must pass on its own. Nothing ships that changes a score.

#### 3.1.3 Tiers: what runs live vs after the match

| Tier | Chips | Live while recording | After the match (est. per match-hour) |
|---|---|---|---|
| **T1** | A18, A18 Pro, A19, A19 Pro; SD 8 Elite / Gen 5; Dimensity 9400/9500; Tensor G5 (NPU) | VAD + KWS; ball tracker at 30 fps on rally windows; detector on a queue (lag OK). Feeds the **10-min quick results** | Whisper, full detector + tracker refinement, decoder, render: **~10–20 min** |
| **T2** | A17 Pro; SD 8 Gen 3; Exynos 2500; Tensor G4 (GPU only) | VAD + KWS only; ball tracker at 15 fps if thermals allow | Everything else: **~20–35 min** |
| **T3 (floor)** | A16; SD 8 Gen 2; Dimensity 9200/9300 | VAD optional; record only | Everything: **~35–60 min**; quick results off |

The tier is picked at runtime from a short benchmark plus the thermal state, not from the model name alone. Opt-in cloud processing (v1.1, §6.5) is the path for phones below the floor **in the EU build only**; in the US build (N3) phones below the floor record and import only.

#### 3.1.4 Capture, 4K60 and thermals (call: changes the CEO-confirmed 4K60 default; needs confirming)

- **Default capture is 4K30 on T1 iPhones and 1080p60 everywhere else.**
  - 4K60 stays as a "Max quality" option on T1 only, with an automatic step-down.
  - Why: 4K60 HEVC (~20–25 GB per match-hour) plus live inference in Ibiza summer sun is the likeliest path to throttling, and to iOS cutting capture off at the `critical` state.
  - 4K30 keeps the far-ball pixels (§2.3). 1080p60 keeps the 60 fps timing for bounces and hits.
  - **Open question for MD/Antony:** keep 4K60 as the default on T1 when the phone is in the shade, or not.
- **Most processing happens after the match.** Live work is limited to the T1/T2 items above.
- **Throttling ladder.** We watch `ProcessInfo.thermalState` on iOS and `PowerManager.getThermalHeadroom` plus the thermal status listener on Android:
  - **nominal/fair:** the tier's normal behaviour;
  - **serious:** live inference pauses (record only) and the preview frame rate drops;
  - **critical:** capture steps down (4K60 → 4K30 → 1080p60) without stopping the recording, and we show a "move the phone into the shade" prompt.

  The recording itself never stops because of our processing.
- **Post-match runs:**
  - on iOS, as `BGContinuedProcessingTask`, or `BGProcessingTask` while charging; on Android, as a `mediaProcessing` foreground service;
  - in checkpointed chunks that resume after interruption, at thermal ≤ fair, and with battery ≥ 30% or the phone charging.
- **Guards:** a free-storage check before recording, about 25 GB per match-hour at 4K (§7 #9).

#### 3.1.5 Minimum-spec floor (call)

- **iOS (v1, Antony 19 Oct):** **iPhone 15 Pro** class — **A17 Pro, 8 GB RAM**, iOS 18 or later. Ball/tracking models and the live latency budget are sized to the **15 Pro Neural Engine** (FP16 ML Program). Base iPhone 15 / 15 Plus and older move to a later **lite model** path (T3), not v1. Anything below 15 Pro is unsupported for full analysis at v1 until the lite model ships; record + import still works.
- **Android:**
  - Android 14 or later, ≥ 8 GB RAM (12 GB recommended), ≥ 128 GB storage, HEVC 1080p60 encode;
  - a chip at least as fast as SD 8 Gen 2, Dimensity 9200, Tensor G4 or Exynos 2500;
  - it must pass the GPU-delegate parity gate on first launch, through a 30-s self-test.
- **Below the floor:** the phone can record and import, with analysis only through opt-in cloud processing when it ships (EU build only; US: record + import, N3). No silent degraded scoring.

#### 3.1.6 Test device matrix (6 owned + farms)

| # | Device | Chip / path | Role |
|---|---|---|---|
| 1 | iPhone 15 Pro | A17 Pro / ANE | **v1 iOS floor (T2)**; ball U-Net FP16 latency budget |
| 2 | iPhone 15 | A16 / ANE | Lite-model target (post-v1); not v1 full analysis |
| 3 | iPhone 17 Pro | A19 Pro / ANE + GPU NA | T1, 4K60 option |
| 4 | Galaxy S25 | SD 8 Elite / QNN HTP | T1 Android reference, also the AI Hub device |
| 5 | Pixel 9 | Tensor G4 / GPU only | GPU-only fallback path (T2) |
| 6 | vivo X300 or OPPO Find X9 | Dimensity 9500 / NeuroPilot | T1 MediaTek, Chinese-OEM ROM (background killing) |

- **Remote only:** Tensor G5 (Pixel 10), Exynos 2500 (Z Flip7) and SD 8 Gen 2/3, through Firebase Test Lab, Samsung Remote Test Lab and AI Hub profiling.
- **Buying the 3 Android phones:** ~€1.8–2.5k (estimate). Antony's call.

#### 3.1.7 Android timing: engineering estimate **+8–11 weeks** after v1 (centre ~9)

Antony + agents, starting after the iOS v1 at wk 12, alongside the pickleball beta.

**Work items:**
- 2–3 wk: Kotlin app shell, review UI and "(?)" corrections.
- 1–1.5 wk: CameraX/Camera2 capture and guards.
- 1–2 wk: the render path (Media3 Transformer/MediaCodec, replacing AVFoundation).
- 1–1.5 wk: replacing Apple Vision pose and Apple speech (MediaPipe/RTMPose, whisper.cpp).
- 1–1.5 wk: the LiteRT export/quantization pipeline and the GPU baseline.
- 1–2 wk: the device matrix, thermals and the parity gate, plus OEM background-kill fixes.
- ~0.5 wk: Play release.

**Why I'm above the CEO's +6–10:**
- Tensor G4 has no NPU path.
- There are four NPU back ends to qualify.
- Android parity has to be tolerance-based rather than identical numerics.
- Antony is the only human tester on real courts.

**What keeps it from growing:**
- GPU-first shipping, with NPUs switched on after launch through the allowlist.
- A **wk 6–9 de-risk spike** of ~3 agent-days: LiteRT export of both models plus a parity run on AI Hub/Test Lab, to catch RF-DETR op-coverage problems early.

**Result: Android GA ~wk 20–23** if it starts right after v1. Each extra NPU vendor at launch adds ~1 week. Android at launch (instead of v1.x) would move v1 to ~wk 20+.

#### 3.1.9 Faster Android without slipping iOS wk 12 (v3.5; CEO for Antony)

**What the docs assume today.**
- The memo, `scoring_engine_design.md` and the PDF all assume a **native Swift app**: Swift decoder, Core ML, AVFoundation render, Apple Vision, and Foundation Models for the assistant.
- Android would then be a Kotlin port.
- **No app code exists yet**, because the iOS port starts in wk 6. That makes now the cheapest moment to choose the stack.

**Call on the stack: native UI on each platform, with a shared Kotlin Multiplatform (KMP) logic core.**
- **The core** covers:
  - the decoder, fusion and rules;
  - the highlight/reel ranker and review queue;
  - data models, manifests and the sync/backup client.

  It reaches iOS as an XCFramework through the Objective-C export plus SKIE, which is production-proven. Swift Export is still Alpha, so we don't use it.
- **Native per platform:** SwiftUI + Core ML/AVFoundation/Apple Vision on iOS; Jetpack Compose + CameraX/LiteRT/Media3 on Android.
- **Why not Flutter or React Native:** about 70% of the work (capture, ML runtimes, render, thermals) is platform-native anyway. A cross-platform UI layer would add bridge risk on exactly that work, the critical path to iOS wk 12.
- **What KMP buys:** the core is written once, saving ~1–1.5 agent-weeks on Android. Android also gets bit-identical decoder numerics, which simplifies the §3.1.2 parity gate.
- **Kill-switch at wk 6.** If the Kotlin/Native decoder runs > 50 ms per re-decode on an iPhone 15, or the interop slows the iOS port, we drop KMP: the core goes native Swift and Android gets a Kotlin port (+1–1.5 agent-weeks on Android, 0 on iOS).

**Options.** Baseline: full Android after v1 = **+8–11 wk, GA ~wk 20–23, ~12–14 agent-weeks (aw)**.

| Option | Android launch | Android effort | Added risk to iOS wk 12 | Test phones first |
|---|---|---|---|---|
| (a) Alongside iOS from now | ~wk 14–16 nominal | ~16–19 aw (+4–5: two ports absorbing engine churn until Gate S, wk 8–9) | **High**: Antony's test/review time is already full in wk 6–12; likely iOS wk 13–15 | S25, Pixel 9, Dimensity 9500 phone by wk 5–6 |
| (b) LiteRT GPU only, NPUs per chip later | ~wk 19–21 | ~10–12 aw | None (starts after v1) | S25 + Pixel 9 by wk 12 |
| (c) Narrow list: Galaxy S25 family + S24 Ultra, Pixel 9/10 families | ~wk 19–21 | ~10–12 aw | None | S25 + Pixel 9 by wk 12; Pixel 10 and S24 Ultra remote. **EU S24/S24+ run Exynos 2400, excluded at first** |
| (d) Tennis + padel, results after the match only | ~wk 19–21 | ~10–12 aw | None | as (b) |
| b+c+d, after v1 | ~wk 17–19 | ~7–8 aw | None | as (b) |
| **b+c+d + KMP core, Android stream from wk 8 (recommended)** | **~wk 16–17 (15–18)** | **~7–9 aw** (+~1 aw KMP setup inside the iOS port) | **Low–Medium** | **S25 + Pixel 9 bought by wk 7–8**; Pixel 10, S24 Ultra remote (Firebase Test Lab, Samsung RTL) wk 10–13; Dimensity/Exynos phones not until the broadening release |

**Recommendation: b+c+d with the KMP core.**

**How it runs:**
- **wk 8–12, agents only:** a Compose shell and review UI, CameraX 1080p60 capture, the LiteRT GPU path for the wk 9 frozen models, a Media3 render, and parity on the frozen G-S8 set. Antony gives ≤ 1–2 h/week.
- **wk 13–14:** Antony tests on court with the S25 and Pixel 9.
- **wk 14–16:** a Play closed test.
- **wk 16–17:** Android launch: tennis and padel only, results after the match, on the GPU path.

**Honest capacity.** Agents can write code in parallel cheaply. The limits are Antony's hours, engine churn up to wk 9, and integration review. That means:
- one Android stream before v1 at most;
- no Android on-court testing before wk 13;
- **iOS has priority:** if iOS is behind plan at the wk 10 checkpoint, the Android stream pauses. Each week of pause moves Android back ~1 week.

**The broadening release, ~wk 20–23:**
- NPUs enabled per chip (QNN, then Tensor, then NeuroPilot/LiteCore);
- Xiaomi/OPPO/vivo and Exynos phones;
- live quick results;
- the pickleball beta.

**Play gate (fact).** A personal Play developer account created after 13 Nov 2023 needs a **closed test with ≥ 12 testers opted in for 14 continuous days** before production. Organization accounts are exempt. Two ways to handle it:
- register the Play account as **Vo Enterprises (organization, D-U-N-S)** now, which saves up to ~2 weeks (Antony's action);
- or recruit 12 club testers for the wk 14–16 closed test.

This section supersedes the "GA ~wk 20–23" in §3.1.7 if it's approved.

#### 3.1.8 Huawei Kirin / HarmonyOS: separate question, deferred to v2+

- **No GMS/Play.** HarmonyOS NEXT (5+) doesn't run Android APKs, so supporting it means a separate ArkTS/ArkUI app on the AppGallery: a **third port, ~8–12 weeks (estimate)**.
- **NPU access** goes through HiAI Foundation / MindSpore Lite (CANN is Ascend-side). None of our current export paths reach it.
- **Legal:** US export controls and Entity List questions for a US-citizen owner, plus China-market rules if we ever go there. **Counsel first.**
- **Market:** Huawei's share in Spain/EU is small. Global-ROM Xiaomi/OPPO/vivo phones are covered by the Android plan; China-domestic ROMs without Play are out of scope.
- **Revisit** only if a China/HarmonyOS strategy appears.

**Risks:**
1. RF-DETR ops falling back from NPU to CPU, which makes it slow. Mitigation: the spike, and the detector only runs in hit windows anyway.
2. The INT8 ball tracker drifting on new lighting. Mitigation: the parity gate and per-sport calibration.
3. Tensor SDK and LiteCore are beta or new. Mitigation: GPU-first.
4. Thermal cutoffs in sun. Mitigation: the 4K30/1080p60 default and the ladder.
5. OEM background killing on Chinese ROMs. Mitigation: a foreground service plus a setup prompt.

*Sources (read 18 Oct 2026):*
- Android [NNAPI migration guide](https://developer.android.com/ndk/guides/neuralnetworks/migration-guide)
- LiteRT: [NPU guide](https://developers.google.com/edge/litert/next/npu), [Qualcomm](https://developers.google.com/edge/litert/next/qualcomm), [MediaTek](https://developers.google.com/edge/litert/next/mediatek), [Samsung](https://developers.google.com/edge/litert/next/samsung), [Tensor SDK](https://developers.google.com/edge/litert/next/tensor-sdk) and its [release notes](https://developers.google.com/edge/tensor-sdk/release-notes)
- Qualcomm [AI Hub compile](https://workbench.aihub.qualcomm.com/docs/hub/compile_examples.html) and [release notes](https://workbench.aihub.qualcomm.com/docs/hub/release_notes.html)
- RF-DETR [export docs](https://rfdetr.roboflow.com/latest/learn/export/) and [advanced export](https://rfdetr.roboflow.com/latest/exports/advanced/)
- Apple [M5/A19 GPU ML tech talk](https://developer.apple.com/videos/play/tech-talks/111432/)

---

## 4. Data

### 4.1 Public datasets (verified to exist, licence checked 18 Oct 2026)

| Dataset | Content | Licence / terms | Usable for shipped weights? |
|---|---|---|---|
| [TrackNet tennis](https://arxiv.org/abs/1907.03698) (Huang et al. 2019) | ~20k labelled frames of the 2017 Universiade final + 9 clips, ball x/y, visibility, hit/bounce | **None stated.** A [GitHub issue](https://github.com/yastrebksv/TrackNet/issues/10) confirms no terms, and the Kaggle mirror lists "Unknown" | ⛔ Benchmark/research only unless we get written permission |
| [TrackNetV2 shuttlecock](https://hackmd.io/Nf8Rh1NrSrqNUzmO0sQKZw) | 26 videos, 78,200 frames (badminton) | Not stated | ⛔ Analogue only |
| [ShuttleSet](https://arxiv.org/abs/2306.04948) (KDD'23) | 36,492 badminton strokes, shot types, positions | Repo [CoachAI-Projects](https://github.com/wywyWang/CoachAI-Projects) is MIT, but the data is broadcast-derived | ⚠️ Schema/analogue ideas only |
| [TennisCourtDetector](https://github.com/yastrebksv/TennisCourtDetector) | 8,841 frames × 14 court keypoints | No licence, YouTube frames | ⛔ |
| [THETIS](https://github.com/THETIS-dataset/dataset) | 8,374 Kinect clips, 12 stroke classes | "Freely available for research purposes" | ⛔ |
| [F3Set](https://github.com/F3Set/F3Set) (ICLR'25) | 114 matches, 11,584 clips, fine-grained tennis events | Academic use, videos not redistributed (YouTube) | ⛔ |
| [Tennis player actions for pose](https://data.mendeley.com/datasets/nv3rpsxhhk) (Data in Brief 2024) | Labelled tennis pose keypoints | **CC BY 4.0** | ✅ with attribution |
| [PadelTracker100](https://zenodo.org/records/14653706) (2025) | ~100k frames from 2 WPT Finals matches: ball boxes, 17-kp poses, shot events | **CC BY 4.0** (annotations). Frames come from WPT broadcasts ⚠️ | ✅ with attribution. Ask counsel about broadcast frames |
| [Ghent padel](https://openaccess.thecvf.com/content/CVPR2024W/CVsports/html/Decorte_Multi-Modal_Hit_Detection_and_Positional_Analysis_in_Padel_Competitions_CVPRW_2024_paper.html) (CVPRW'24) | 5 h 28 min fixed-camera padel, hit windows, partial hitter labels | "Publicly released", no licence found | ⚠️ Eval only until clarified |
| Pickleball on Roboflow Universe (e.g. [ball-tracker](https://universe.roboflow.com/pickleball-urlze/ball-tracker-pczbl-gz0le), 651 images; [Racket AI pickleball](https://universe.roboflow.com/racket-ai/pickleball-iiv9m/dataset/5), ~12.8k images) | Still images, ball/player boxes, no rallies or events | **No licence shown on the dataset pages** (checked 18 Oct). Licences are set per dataset | ⚠️ Not usable until the licence is confirmed in writing. Detector pretraining at most |
| [Rochester pickleball TrackNet project](https://www.hajim.rochester.edu/senior-design-day/pickleball-analytics/) | 12k labelled frames from one pro senior match (1080p60) | No licence stated. Source video rights unclear | ⛔ Reference only |
| [pickleball-rally-detection](https://github.com/vinod-polinati/pickleball-rally-detection) | Rally-splitter code (no data) | MIT, but depends on Ultralytics YOLOv8 (AGPL) | ⛔ Ideas only |

**Bottom line:** almost no public tennis or pickleball data is cleanly usable for commercial training. **Our own labelled footage is the moat and the critical path.** Public sets are for benchmarking and pretraining experiments, and they stay out of shipped weights unless the licence is CC BY / MIT / Apache.

### 4.2 Labeling plan

| Step | Detail |
|---|---|
| Tools | [CVAT](https://github.com/cvat-ai/cvat) (MIT) for boxes/tracks/keypoints with interpolation. [Label Studio](https://github.com/HumanSignal/label-studio) (Apache-2.0) for event/timestamp labels. Both self-hosted on the Mac, so no footage leaves the machine. **v3.3:** Antony's free Roboflow account (connector installed, not signed in yet) is adopted for labelling and dataset management for the RF-DETR Nano player/racket detector. **Check before uploading:** free-tier project visibility (it was previously skipped as public), and upload only consented footage under the §4.4.5 rules |
| Format | Existing `labels/` JSON (events at ±80/±150 ms) + COCO for boxes/keypoints. Real labels are never committed to the repo |
| Active learning | VamosVision's verify gate already produces `verified=False` events with confidence. Queue the lowest-confidence and disagreeing events (audio vs pose vs ball) for human review first |
| SwingVision export | **Weak reference, not ground truth.** Use it to propose candidate hits and points and to measure disagreement. It has known defects: 22 serves >90 mph, a repeated 130.6 mph value (looks like a cap), points cut short, per-team stats only in doubles, unlabelled points |
| Check sets | Separate held-out sets per sport, never trained on, and split by match (no frame leakage) |

**Volume targets (targets).** Under Option P, tennis and padel are needed for v1; pickleball is needed for the beta entry gate (bootstrap, §4.3.2) and then for full release:

| Set | Tennis | Padel | Pickleball |
|---|---|---|---|
| **Edit check set** (point boundaries: serve-toss start, last contact, ball dead; warmup/changeover spans) | 17 Oct (101 points) + 2 more matches | 3 matches | 3 matches |
| **Highlight preferences** (30–40 pairs + top-15 per match, Antony; `highlight_algorithm.md` §7) | 3 matches for a first fit; **≥ 5 (≥ 150 pairs) before weights count as tuned** (PDF §4.6/§6.6) | same | 3 for the beta; ≥ 5 before full release |
| **Scoring check set** (point winner, server, how it ended) | 101 points of 17 Oct + ≥3 more matches (~400 points) | ≥3 matches | ≥3 matches |
| Eval check set (events) | 300 hits from 3 matches (M1) | 300 hits from 3 matches (incl. glass/mesh rebounds labelled as non-hits) | 300 hits from 3 matches |
| Ball training frames | 15–20k frames from ≥10 sessions (varied courts and light) | 10k own + PadelTracker100 (CC BY 4.0) | 10k own, ≥3 ball colours, indoor + outdoor |
| Court keypoints | 1k frames from ≥30 setups | 500 + wall-plane fits | 500, incl. shared tennis/gym courts |
| Shot/hitter labels (secondary: coaching stats) | 2k hits | 1k | 1k |

**Labeling hours (estimate):**

| Item (per sport) | Hours |
|---|---|
| Point boundaries + winners + server, 3 matches | ~5 |
| Hit/bounce/rebound events, 3 matches | ~6 |
| Ball frames (10k at ~3k/day with interpolation) | ~27 (tennis 15–20k: ~45) |
| Court keypoints + wall/kitchen geometry | ~6 |
| Highlight pairs + top-15 + sign-off review (Antony's own time) | ~7 |
| **Total per sport** | **~50 h** (tennis ~70 h) |

All three sports: **~170 h**, about 4.5 person-weeks, of which **~21 h is Antony's** (preferences and sign-off). Tennis-first would have needed ~70 h before v1. Pickleball adds **~10–15 h of recording logistics** on top.

**Where each sport's footage comes from**
- **Tennis:** Antony's matches (17 Oct doubles plus his backlog).
- **Padel:** Antony plays in Ibiza. Record ≥3 doubles matches (behind the back glass, plus one side-glass setup) with all four players' written consent. PadelTracker100 (CC BY 4.0 annotations, [Zenodo](https://zenodo.org/records/14653706); frames are WPT broadcast, so ask counsel about the frames) for pretraining and benchmarking only.
- **Pickleball: we have none, and this is the critical path.** Options in order:
  1. Organise ≥4 recorded sessions (≥3 matches plus drills, ≥3 ball colours, indoor + outdoor) at a club in the US or Spain, with signed consent and release forms from every player.
  2. Paid footage from recreational players with a clear release (~$50–100 per match, **estimate**).
  3. Public sets only once licences are confirmed (none confirmed today, §4.1).
  
  Pro-tour or scraped YouTube footage is out (no rights). **v3.3 (PDF §6.6, Antony's data strategy):** Creative Commons-licensed YouTube matches, or ones used with the creator's written permission, are allowed as a bootstrap top-up for conditions we can't film locally (clay, indoor gyms, US courts). Each one goes in a provenance register; no scraping and no bulk download tools; counsel confirms YouTube's terms for getting the files. **Decision needed this week**, because every week of delay moves the pickleball gate, and so v1, by a week. **v3.2:** the CEO's direction is in-app uploads for pickleball and long-term data, plus a small own-recorded bootstrap set before launch (§4.3).

### 4.3 In-app data flywheel and the pickleball bootstrap (v3.2; CEO relaying Antony)

**Decision being designed for:** pickleball data, and long-term training data for all three sports, comes from **in-app uploads by users who opt in**, with one-tap "(?)" corrections (v1) and AI-assistant corrections (v1.1, §2.7) becoming labels. This extends §2.7 (4). **Honest caveat:** the flywheel can't produce any data before people have the app. The earliest it can run is a TestFlight/closed beta (~wk 10–11, once the iOS port records and uploads). So pre-launch gates still need a small bootstrap set that we record ourselves (§4.3.2).

#### 4.3.1 Flywheel design

| Part | Design |
|---|---|
| **Consent flow** | A **separate training opt-in**, off by default, not bundled with the terms of service or the processing consent. A plain-language screen says what gets uploaded and why. It's **revocable at any time** in Settings: raw uploads and derived labels are deleted within 30 days and left out of every later retrain. Models already trained aren't "unlearned"; the data drops out at the next scheduled retrain, and the screen says so. Per-match toggle ("don't contribute this match"). **Other players:** the uploader confirms the other players agreed; tagged players get an in-app consent request, and a match is used for training only if every *identifiable* player is a consenting user or has confirmed. Otherwise only the uploader's corrections (event labels, no video) are used. **No face ID:** no face recognition is trained or run; faces are blurred in stored proxies; player ID uses clothing/position cues only (§2.5). **Minors excluded:** training uploads need an adult account (≥ 18 to keep it simple, stricter than the Spain 14 / US COPPA 13 floors) plus confirmation that no minors appear; group-lesson and junior content is never uploaded for training. **Law:** GDPR consent (Art. 6(1)(a), withdrawable per Art. 7), a DPIA before launch, EU storage, a retention limit (raw clips 24 months), access/deletion requests in-app. US: CCPA/CPRA (notice at collection, right to delete, no sale or sharing of the data) and US state privacy laws. Counsel to confirm |
| **What's uploaded** | **v3.3, aligned with PDF §7.5/§7.8 (granular consent):** (a) labels + event metadata (+ keypoints and ball tracks) only, or (b) plus short active-learning clips (≤ 20 clips of a few seconds per match, ~50 MB). The rally proxies below need a separate, explicit choice. Engineering flag: (a)/(b) give less data for segmentation and ranker retraining, which the bootstrap and targeted asks cover. *Earlier v3.2 design:* **Default, per contributed match:** the event/point JSON, the corrections with provenance, and a **low-res proxy of rally windows only** (≈ 480p, ~0.2–0.4 GB per 90-min match; rallies are ~20–25% of the file). **Full-res rally clips** (needed for ball labels, because the ball is 2–12 px) only for a sampled subset: ~10 clips per match chosen by active learning (lowest-confidence or disagreeing), ~0.2–0.5 GB. **Full matches never by default**: only with a separate "contribute full match" choice, on Wi-Fi and while charging. Uploads go in the background over Wi-Fi |
| **Label quality control** | **Trust tiers:** (T1) user-initiated corrections that are consistent with the rules decoder and the game-score reconciliation (e.g. a point-winner fix that makes the changeover score right); (T2) one-tap answers to the 3–5 active-learning questions; (T3) assistant-proposed edits accepted unchanged (weakest, because of confirmation bias). Only T1, plus T2 from labellers with good reliability, train models directly; T3 is used only after an audit. **Agreement:** when 2+ players in the same match correct the same item, it's upgraded. **Labeller reliability:** a per-user score (Dawid–Skene-style) against audits, peers and high-confidence model output; users under 0.8 agreement are down-weighted, and under 0.6 they're dropped. **Spot audits:** we hand-review 3–5% of incoming labels each week, plus all labels from each new contributor's first 2 matches. Rate limits and outlier checks guard against poisoning |
| **Train/eval split hygiene** | **Eval and gate sets are always hand-labelled by us from recordings we commission. They never come from the flywheel.** Players and venues in eval sets are excluded from flywheel training (matched by account and venue location), so nothing leaks. A separate **field-monitor set** sampled from uploads tracks drift and real-world accuracy, but it never decides a gate. Splits are by match, player and venue, never by frame |
| **Model update cadence** | *Superseded by §4.4.4: weekly fine-tunes + monthly larger runs, with shadow/canary deploy.* The data pipeline runs weekly (ingest, QC, audit queue). Models are retrained **monthly per sport**. A model ships only if it re-passes that sport's gates on the frozen eval sets, with no regression > 1 pt on any gate metric for any sport, after a 1-week shadow run on the field-monitor set. Models are delivered as on-device Core ML updates (no app release needed) with rollback |
| **Cost / effort (estimate)** | A minimal EU upload backend (storage, consent ledger, deletion jobs, audit tool) is **~1–2 weeks** of work, mostly parallel to the iOS port. Cloud uploads were out of v1 (§5), so this adds a small cloud surface. Storage ≈ 0.5–1 GB per contributed match |

#### 4.3.2 Smallest viable pickleball bootstrap (needed before any pickleball gate)

What the pre-launch pickleball gates actually need: a **held-out edit/scoring check set** (Gate E/S are measured on held-out matches, so these can't also be used for tuning), **tuning/training footage** for ball (colour prior, size), paddle-onset audio and court keypoints, and **≥ 30 court setups** for the guided-setup model (Gate R).

| | Current plan (§4.2) | Bootstrap A: Antony films his own games | Bootstrap B: one local club in Ibiza |
|---|---|---|---|
| Matches (best of 3 to 11, ~40 min) | ≥ 3 matches + drills, ≥ 4 sessions, ≥ 3 ball colours, indoor + outdoor, club in the US or Spain | **6** (3 tuning + 3 held-out), over ~3–4 sessions with 3 friends, 1–2 courts, **2 colours** (yellow, orange), outdoor only | **6–8** in 2 sessions (2–3 phones on 3–4 courts at once), more players, 3–4 courts, **≥ 3 colours**, outdoor (indoor only if the club has it) |
| Court setups for Gate R | ≥ 30 | 30, at 1–2 courts (weak diversity) | 30+, across 3–4 courts |
| Footage hours | ~3–4 h | ~4 h (≈ 10 h of Antony's time on court incl. setup) | ~5 h (≈ 8 h on site + ~6 h organising, ~16–24 consent forms) |
| Labelling hours | ~50 h + 10–15 h logistics | **~43 h**: boundaries/winners/server 6 matches ~10 h; 300 held-out hits ~6 h; ball frames 5k (fine-tuned from tennis/padel weights) ~14 h; court/kitchen ~6 h; highlight prefs ~7 h (Antony) | **~45 h**, the same plus more setups; ~6 h logistics |
| Footage in hand | wk 4 (critical; slips v1 week for week) | wk 2–3 | wk 2–3, **if** a club agrees in wk 1 (Ibiza club availability not yet checked) |
| Main weakness | Hard to organise from Ibiza; slip risk | One venue and one group of players: the held-out set looks like the training set, so passing the gate proves less. Antony doesn't play pickleball regularly. Only 2 ball colours | A club deal and consent paperwork |

**Honest read:** the labelling hours barely change (~43–45 h vs ~50 h). The plan was already near the minimum. The bootstrap saves **calendar time and slip risk** (local, footage by wk 2–3 instead of wk 4), and it drops part of the long-tail diversity (indoor gyms, every ball colour), which the flywheel then fills after launch. **Recommendation: B, with A as the fallback.** If A is used, at least 1 of the 3 held-out matches must come from a different court and players.

**Effect on the week-14 timeline (bootstrap only, three sports at v1):** median **still ~wk 14**, because the pickleball Gate E at wk 7 isn't the binding constraint once footage arrives by wk 4. The range tightens from **13–16 to ~13–15**, since the "footage late" tail mostly goes away. Adding the upload backend into v1 is **+0–1 week** (parallel with the port if agents take it), so **~wk 14 (range 13–16)** with the flywheel live at launch.

#### 4.3.3 Pickleball beta / soft launch: Option P (**chosen by Antony, 18 Oct; locked in v3.3**)

**Option P: v1 = tennis + padel; pickleball ships in v1 as an in-app "Beta" with an editable score overlay** and the training opt-in prompted, to collect data early.

- **Beta entry gate (pickleball, on the bootstrap held-out set):** Gate E *safety* criteria in full: cut-offs ≤ 2%, missed points ≤ 1%, 0 warmup leakage, 0 wrong captions (captions limited to verified rules), camera limits met. The blind win rate vs SwingVision is relaxed to **≥ 50% (parity)** instead of 70/60, and **1 Antony sign-off** instead of 3. Gate R setup check on ≥ 30 setups. Gate D parity on 1 pickleball match. **Gate S isn't required:** the beta overlay is always the editable score, pre-filled by the decoder.
- **Size and duration:** a closed TestFlight cohort from ~wk 10–11 (20–30 players from the Ibiza club), then an in-app beta at v1 for **6–8 weeks**, aiming for **50–100 active pickleball users and ~200–300 matches**. At an expected ~30% training opt-in, that's **~60–100 contributed matches** plus their corrections.
- **Exit to full pickleball (GA):** the **full** Gate E (70/60, 3 sign-offs) and Gate S, measured on hand-labelled eval sets we record (bootstrap held-out + 2–3 commissioned matches, never flywheel data), after 1–2 monthly retrains on flywheel data.
- **Effect on the gates:** for v1, Gate E/S/R/D must pass for **tennis and padel only**. Pickleball has the beta entry gate above, and the full gates move to GA.
- **Timeline:** v1 (tennis + padel, pickleball beta) **~wk 12 (range 11–14)**, about **2 weeks earlier** than ~wk 14, because pickleball tuning and its full gate leave the critical path. **Pickleball GA ~wk 20–22** (v1 + 6–8 weeks of beta + retrain), vs ~wk 14 under the current plan *if* that plan's footage risk doesn't bite.
- **What it does to the "all three sports at v1" rule:** it **relaxes it**. All three sports are *in the app* at v1, but only two are at full quality. The pickleball experience is labelled "Beta", and the risk is a weaker first impression with pickleball players. Keeping the rule means v1 at ~wk 14 (13–15 with the bootstrap) and the flywheel starting only at launch. **Decided (v3.3): Option P.** The PDF's "all three at launch" (§1.3) is superseded on this point, and the PDF needs a matching update (§0.2 #1).

### 4.4 Self-reinforcing data loop (v3.2; CEO relaying Antony)

**The loop.** Users record and upload more because every upload gets a better edit. Feedback takes one tap or an AI-chat turn: confirm or fix a shot, point or score, or pick the better of 2 clips. That feedback becomes training labels. Model improvements ship back so edits *visibly* improve: a "Your reels got smarter" card with a before/after on the user's **own** match. This section details §4.3.1. Where they differ, §4.4 wins.

```mermaid
flowchart LR
    A[Record or upload a match] --> B[On-device VamosVision<br/>auto-edit: full cut, highlights, 9:16 reel]
    B --> C{Low-confidence items?}
    C -- "yes, ≤ 3–5 prompts" --> D[One-tap / AI-chat feedback<br/>confirm or fix shot, point, score<br/>pick the better of 2 clips]
    C -- no --> E[Share reel; tagged players<br/>get their own free reel]
    D --> F{Training opt-in?}
    F -- no --> G[On-device personalisation only<br/>never uploaded]
    F -- yes --> H[Upload: labels + keypoints +<br/>rally proxies; sampled full-res clips]
    H --> I[Label QC: trust weights,<br/>cross-player agreement, gold checks,<br/>rate limits, audits]
    I --> J[Weekly fine-tune / monthly larger run]
    J --> K{Eval gates on frozen<br/>hand-labelled sets<br/>never from the loop}
    K -- fail --> J
    K -- pass --> L[Shadow, then canary 5% → 100%<br/>rollback on regression]
    L --> M[Model update to devices<br/>+ per-sport model card]
    M --> N["'Your reels got smarter'<br/>before/after on the user's own match"]
    N --> A
    E --> O[New users from tagged players] --> A
    P[Cold-start bootstrap<br/>footage_sources.md, §4.3.2] --> J
```

#### 4.4.1 Incentives (and anti-gaming)

| Incentive | Design | Anti-gaming |
|---|---|---|
| **Free reels for tagged players** | Each tagged partner/opponent gets their own reel (per-player reel if the player-ID gate passes, otherwise the shared reel, §5.1). It's the growth loop: new recorders arrive with consent prompts already in place | Reels go only to players who accept the tag; no reward for tag count |
| **Streaks** | "Matches recorded" and "edits reviewed" streaks (weekly, not daily, to fit how often people play); small badges | Streaks count *matches with real play* (hit-onset rhythm + ≥ N points), not uploads; duplicate-video hash check |
| **Pro credit for corrections** | Accepted corrections earn credit towards Pro features (e.g. 1 week of Pro per ~25 *accepted* labels, capped per month). **Estimate**; pricing is the CEO's call | Credit only for labels that pass QC (trust-weighted, gold-check-verified). Monthly cap. No credit for confirming the model's own answer without watching the clip (minimum dwell time). No credit on gold items answered wrong. **v3.3 (PDF §7.0/§7.8):** credit is earned for the correction work and is **not conditional on the training opt-in**, so consent stays freely given (GDPR Art. 7(4)); QC for credit runs on-device (dwell time, gold items). Rate per the PDF: e.g. a free Pro week per ~30 answered prompts or confirmed corrections (rate to test). Not offered to minors |
| **Visible improvement** | "Your reels got smarter": before/after of the user's own match after an update, and "your fixes helped" counts | n/a |

Nothing pays per raw tap. Rewards follow *verified usefulness*, so spamming confirmations earns nothing.

#### 4.4.2 Active learning (what to ask)

- **Ask only about low-confidence items:** events or points below the verify-gate threshold, or where audio, pose and ball disagree; points where the score decoder posterior is < 0.9 (§2.4); reel candidates with close ranks (pairwise "which clip is better?").
- **Budget:** **≤ 3–5 prompts per match** (default 3), after the quick results, never during play. The user can skip them all with no penalty. The AI chat (v1.1) can take more if the user wants.
- **Selection = uncertainty × diversity:** score items by expected information gain (entropy or margin), then pick a diverse set (k-centre over embedding + type + sport, no more than 1 prompt per rally type), so 3 prompts don't all ask about the same failure. Prefer items that also fix the user's edit (a wrong point boundary beats a stroke label).
- **Better-of-2 clips** gives the highlight ranker preference pairs (`highlight_algorithm.md` §7). Pairs come from close-ranked candidates, with order randomised.

#### 4.4.3 Label quality control

| Control | Rule |
|---|---|
| **Cross-player agreement** | The up to 4 players in a match see the same items. Labels where ≥ 2 users agree are upgraded; conflicts go to the audit queue |
| **Per-user trust score** | Dawid–Skene-style reliability per user and label type, from gold checks, audits, peers and high-confidence model output. Under 0.8 is down-weighted; under 0.6 the user's labels are dropped from training |
| **Gold-check items** | ~1 in 15 prompts is an item with a known answer (from hand-labelled data or near-certain model output), indistinguishable from real prompts. It calibrates trust; gold items are never used for eval |
| **Anti-spam / rate limits** | Per-user caps (e.g. ≤ 50 labels/day), minimum dwell time on a clip before an answer counts, duplicate-upload hashing, account-age and device checks, outlier detection (one user flipping many results) |
| **Trust-weighted training** | Each label's training weight = trust × source tier (user-initiated fix consistent with the decoder > answered prompt > accepted AI suggestion, §4.3.1) × agreement. Low-weight labels feed active learning but not training |
| **Spot audits** | We hand-review 3–5% each week, plus every new contributor's first 2 matches |

#### 4.4.4 Retraining cadence and release

- **Weekly fine-tunes** (heads and adapters: point boundaries, onset classifiers, ranker, colour/size priors) on new trusted labels.
- **Monthly larger runs** (detector/TrackNet, pose heads, the score decoder's emission models) per sport.
- **Eval gates:** every candidate must re-pass that sport's gates (§5) on **frozen hand-labelled eval sets that never come from the loop** (§4.3.1), with no regression > 1 pt on any metric for any sport.
- **Deploy:** **shadow** (run alongside on uploaded matches, compare without showing it) → **canary** (5% of users, then 25%, then 100% over ~1 week) → automatic **rollback** if the correction rate or field-monitor metrics get worse. Models are delivered as on-device Core ML updates.
- **Per-sport model cards:** data sources and counts (bootstrap / loop / public), gate results, known weak spots (e.g. indoor pickleball, white balls), changes since the last version.

#### 4.4.5 Opt-in consent and privacy

- **Training consent is separate from the ToS**, off by default, explained in plain language, and revocable at any time. Withdrawing deletes raw uploads and labels within 30 days and removes them from **all future training sets**; models already trained aren't unlearned, and the screen says so.
- **GDPR:** consent is the lawful basis (Art. 6(1)(a), withdrawable per Art. 7). A **DPIA** before launch (systematic processing of video of people, including non-users). EU storage, a DPA with any processor.
- **Data minimisation:** upload **rally clips (low-res proxies), keypoints, ball tracks and event labels** rather than full video where possible. Full-res only for sampled clips needed for ball labels. Full matches only on a separate opt-in.
- **Retention limits:** raw clips 24 months, derived labels and keypoints while the consent stands, audit logs for compliance.
- **Minors excluded by default (aligned with PDF §7.8 in v3.3):** a user under the digital age of consent (14 in Spain; 13–16 across the EU; COPPA under 13 in the US; counsel to confirm) can't opt in. Junior and group-lesson footage is excluded by default; inclusion needs verified parental consent through the coach-owned roster (v2). A minor in an adult's contributed clip is blurred, or the clip is dropped. No incentives for minors. (Engineering's earlier 18+ floor is kept only as a conservative option for counsel.)
- **No face recognition**, ever. Faces are blurred in stored proxies, and player ID uses clothing and court-position cues only (§2.5).
- **Other players in the video (aligned with PDF §7.8 in v3.3):** tagged players are notified and can opt their appearance out. Uploaded training clips blur the faces of anyone who hasn't consented, since pose and ball tracking don't need faces. **Flag for counsel:** an opt-out may not meet the GDPR consent standard for non-users. Engineering's stricter fallback (vision training only when every identifiable player has consented) is ready if counsel asks for it.
- US: CCPA/CPRA (notice, deletion, no sale or sharing) and US state privacy laws. Counsel to confirm everything here.

#### 4.4.6 Metrics to watch (per sport, weekly dashboard)

| Metric | Why | Healthy direction (target) |
|---|---|---|
| **Labels per active user per week** (trusted only) | Is the loop being fed? | ≥ 3 per match recorded; stable or rising |
| **Training opt-in rate** | Loop supply | ≥ 30% (assumed in §4.3.3) |
| **Correction rate trend** (corrections per 100 shown labels, and the share of "(?)" prompts answered "model was right") | Are models improving? | Falling each release; "model right" rising |
| **Edit win rate over time** (blind A/B vs SwingVision and vs the previous model, on frozen eval sets) | The product promise | Rising; never below the gate |
| Matches recorded per active user per month; tagged → new-user conversion | Does "better edits → more uploads" hold? | Rising after each "got smarter" release |
| Label agreement and gold-check accuracy | QC health | ≥ 0.85 agreement; gold ≥ 0.9 |
| Canary rollback count; field-monitor drift | Release safety | Few rollbacks; drift investigated within a week |

#### 4.4.7 Cold start: the bootstrap ties in

The loop has nothing to learn from until people use the app, so the first models come from the **bootstrap set** (§4.3.2; sources tracked in `/workspace/rallycut/footage_sources.md`, now in the folder (01:49): it finds CC BY pickleball footage in the hundreds of hours, concentrated on one outdoor Canadian venue (pickleball4you), plus CC padel and tennis matches. That makes it a good training/tuning top-up; held-out gate sets stay our own recordings). That means: tennis from Antony's matches; padel from ≥ 3 Ibiza matches; pickleball from 6–8 matches at one Ibiza club (fallback: 6 matches of Antony's own games), ~43–45 labelling hours. The loop starts at TestFlight (~wk 10–11) and launch. Bootstrap held-out matches stay as the frozen eval core, topped up only with matches we record and hand-label, never with loop data.

---

## 5. MVP scope and stage gates (v1, iOS, recorded video: tennis + padel; pickleball beta)

**Product centre:** record a match, get it edited automatically. Edit style (full-match cut, music, scoreboard design, cards, per-sport differences) is defined by the Media Director in `input_media_director.md` and `mvp_edit_style.md` (draft v1.1). This memo only sets the engineering gates.

**In v1:** the full match cut to points (dead time and warmup removed), a highlights reel, a 9:16 reel; a scoreboard overlay (automatic if Gate S passes for that sport, otherwise an editable score pre-filled by the decoder and confirmed in the review queue); a review/correction UI (taps); **tennis and padel**, plus **pickleball as an in-app beta** (editable score, Option P); a watch link for people without the app (PDF §4.5; opt-in cloud backend built alongside the iOS port, CEO confirmed). **Secondary** (ships per label type only if it passes caption precision ≥ 0.95): coaching stats, stroke types, hitter attribution, bounce map, average speed.
**Not in scope, any version:** line calls, challenges, in/out verdicts shown to players, officiating claims.
**Also in v1 (from `coach_wishlist.md`, §5.1):** auto start/stop, 10-s guided setup, battery/storage guards, quick results ≤ 10 min (score, top 3, best-point push), "(?)" labels with one-tap correction, tagging partner/opponents (shared match reel via the share sheet; per-player reels if the player-ID gate passes).
**Out of v1:** live scoreboard (watch), the AI assistant (v1.1 unless Antony says otherwise, CEO confirmed; v1 has one-tap corrections, §2.7), Android (**timing open** for Antony, +8–11 weeks, §5.1), group-lesson mode (v2, §5.1), cloud processing of video (**opt-in cloud processing for slow phones is decided but post-v1 unless the CEO pulls it in, ~2–3 weeks backend**; exceptions in v1: opt-in training uploads, watch links, and backup, now a **premium cloud backup** tier: full-res original + analysis files uploaded after on-device processing, phone keeps reels + proxy, re-download on demand; §4.3, §0.1), broadcast/moving-camera footage.

**Stage gates.** Each gate is measured **per sport** on held-out matches. **v1 (Option P):** a gate passes only when **tennis and padel** both pass. **Pickleball** ships as a beta once it passes the beta entry gate (§4.3.3), and reaches full release only after the full Gate E and Gate S on hand-labelled held-out matches (~wk 20–22). Eval sets include the PDF's default chest-height prop placement as well as the raised mount (§0.2 #8). All numbers are **targets**.

**Gate E: auto-edit (ships first; blocks v1).** Media Director's gates (`mvp_edit_style.md` v1.1 §9) are marked [MD]:

| Criterion | Pass (each sport) | Measured against |
|---|---|---|
| Blind pairwise win rate vs SwingVision's auto-edit of the same match [MD] | **Reels ≥ 70%, full cut ≥ 60%** | Tennis: 17 Oct + 2 matches. Pickleball: SwingVision supports it. Padel: SwingVision launched padel in mid-2026 (confirmed by the CEO), so compare against SwingVision's padel edit of the same match; if a SwingVision padel comparison isn't available for a match, fall back to a hand edit |
| Cut-off endings [MD] | **≤ 2%** of clips (the `ending_cut` definition in `input_media_director.md` §1.2). Engineering invariant on top: 0 clips ending before last contact + 2.0 s | Point labels (17 Oct for tennis; new label sets for padel/pickleball) |
| Missed points [MD] | **≤ 1%** | Same labels |
| Point-boundary accuracy | Start within −0.5/+0 s of serve-toss start (never after the toss), end within +0.5 s of the `point_end()` target. ≥ 95% of points | Same labels |
| Warmup leakage [MD] | **0** warmup/changeover segments in any output | Labelled warmup spans |
| Wrong captions [MD] | **0** on the eval set (captions only from verified trigger rules) | Caption audit |
| Highlight ranking | Pairwise accuracy **≥ 0.75** held-out. **NDCG@10 ≥ 0.80, P@15 ≥ 0.60** on Antony's blind top-15 (PDF §4.6/§6.7). Blind reel A/B **≥ 20 of 30** wins vs the current reel (`highlight_algorithm.md` §7) | Antony's pairs and blind picks |
| Camera smoothness [MD] | `jerk_p95` **≤ 0.5× the v3 reel**. Pan **≤ 0.35 crop-widths/s**, acceleration ≤ 0.6 (`input_media_director.md` §5.2). `ball_in_crop` ≥ 0.85 on key windows | Reel debug JSON. **v3 baseline `jerk_p95` = 0.333** (smoothed v3 cross-check; float-path metric live in 1bf7e18+), so **pass ≤ 0.167** |
| Render time, 90-min 4K match, M2 Pro | Full cut ≤ 10 min. Full cut + highlights + 9:16 reel ≤ 30 min, analysis included | Wall-clock on Antony's Mac |
| Sign-off [MD] | **Antony signs off on 3 matches per sport** (9 total; confirmed by the CEO) | Review |

**Option P (decided, v3.3):** v1 gates apply to tennis and padel only. Pickleball enters as a beta on the relaxed entry gate (Gate E safety criteria in full, ≥ 50% vs SwingVision, 1 sign-off, Gate R setup check, Gate D parity on 1 match, editable overlay; §4.3.3). It must pass the full Gate E (including 3 sign-offs) and Gate S before full release. Sign-offs at v1: 6 (tennis + padel); 9 once pickleball reaches full release.

**Gate S: scoring (decides the overlay mode per sport; doesn't block v1; it does block pickleball's full release).** *PDF §6.7/§11.4 lists scoring as a launch gate; its §11.3 fallback (lagging sport ships the scoreboard as beta) matches this memo's editable-overlay rule. CEO confirmed 18 Oct (§0.1).* §2.4 targets per sport: ≥ 0.98 on auto-scored points, ≤ 10% needing confirmation, ≥ 0.995 after review, game/set scores right at every changeover in ≥ 90% of matches with no final-score input. Pass: the automatic scoreboard ships in the same release. Fail: the overlay ships as an editable score.

**Gate D: on device (blocks v1).** A 90-min match on an iPhone 15 Pro-class device produces the same cuts (boundaries within ±1 frame of the keyframe-snapped Mac output) and scores identical to the Mac reference. Analysis + render ≤ 1.5× real time while charging. No AGPL/non-commercial code or weights (`THIRD_PARTY_NOTICES.md` audit).

**Gate C: coaching stats (secondary, per label type).** Caption precision ≥ 0.95 per label type and sport. Failing label types ship hidden; this doesn't block v1.

**Gate R: recording and quick results (blocks v1; added from the Tennis Coach's wish list, `coach_wishlist.md`).** Per sport: guided setup gets a green tick in ≤ 10 s in ≥ 90% of trial setups (and green-ticked setups later hold court reprojection ≤ 2 px); auto-start misses 0 first points and auto-stop never fires mid-match over 20 sessions; quick results (below) delivered ≤ 10 min after the last point in ≥ 90% of matches on an iPhone 15 Pro-class device; 0 recordings lost to battery or storage without a prior warning.

### 5.1 Coach wish list (`coach_wishlist.md`): engineering mapping

| Wish | Stage | Feasibility note |
|---|---|---|
| **Auto start / stop recording** | v1, Gate R | Feasible. "Armed" mode: camera preview at low power, a ring buffer (~15 s) so the first point isn't lost, start on the first hit-onset rhythm + players on court (VamosVision's warmup cutoff then trims warm-up in the edit). Stop when there are no hits for ~4 min *and* the court is empty, or the phone is picked up (accelerometer); never on changeovers or set breaks (up to ~2–3 min). Armed mode costs battery, so it times out after 20 min with no play |
| **10-second guided setup with angle check** | v1, Gate R | Feasible. Run the per-sport court keypoint model (§2.2) live at a few fps on the ANE: all keypoints in frame, estimated camera height/tilt from the homography, far baseline resolution check (§2.3), glare/backlight check, spoken + arrow hints, then a green tick. **v3.7 N1:** auto-fit + accept/retry; the manual path is 4 taps on the raw frame before any system lines are drawn; the overlay confirms only, redo = re-tap; no dragging or nudging of system-drawn lines; no match-ID/device-ID pairing. Needs the court model trained on ≥ 30 setups per sport first |
| **Padel recorded through the glass** | v1, inside Gate E (padel) | Required, not optional: most padel phones sit behind the back glass. Feasible with care: setup guide asks for the lens close to the glass (cuts reflections), detects reflections/smudges, and the ball tracker drops mirrored double images using the wall-plane model (§2.2). The padel Gate E check set must be mostly behind-glass footage. Pickleball through fences: same approach for the mesh pattern |
| **Android from day one** | **Open: Antony to decide** (the PDF plans iOS + Android at public launch; the Coach asks for day one) | Feasible but expensive: no Apple Vision, Apple Speech or Foundation Models, so we'd need our own detector/pose/speech on LiteRT, a MediaCodec render path, and testing across many devices. **+8–11 weeks** on top of v1 if added (engineering estimate kept; the PDF's own team plan adds an Android engineer from month 2). The portability rule (§3) keeps it possible. A cloud-assisted Android path (opt-in upload) is a shortcut but brings back cost and privacy work |
| **Battery and storage guards** | v1, Gate R | Feasible and cheap. Before recording, estimate the match's size and battery use and warn. Rough figures from Apple's camera settings: 4K60 HEVC ≈ 0.4 GB/min (≈ 36 GB for 90 min), 1080p60 ≈ 0.1 GB/min (≈ 9 GB). **This conflicts with "4K60 default" (§2.3)**: recommend 4K60 when there's space and power, 1080p60 otherwise, decided at setup. Warn at 20% battery and 2 GB free. After processing, offer "keep rallies only" (~20–25% of the file). The coach's "keep only rallies in the cloud" needs cloud storage, which is out of v1 |
| **Results ≤ ~10 min after the match** (score, top 3 points, one fix, "best point" push) | v1, Gate R (score, top 3, push). "One fix" ships only if its label types pass Gate C | Realistic only with **incremental processing during the match** (budget below). The "one fix" depends on coaching stats, which are secondary under Antony's edit-first decision: when nothing passes the confidence bar, the results screen omits it rather than guessing |
| **Tag partner and opponents; every player gets their own reel** (growth loop) | v1 if the player-ID gate (§2.5.1: ID ≥ 0.95 of player-frames, ≤ 1 switch per 10 points) passes by wk 10; otherwise v1.1. v1 fallback: every tagged player gets the shared match reel | Needs per-player tracks and player-centred 9:16 crops for all four players, which is §2.5.1 plus the reel camera following a chosen player instead of the ball. Reel selection per player uses the points they featured in (hitter attribution where confident, otherwise court position). Sending clips to non-users needs a hosted watch link (cloud, opt-in) and consent from the tagged person; tagging by phone number is personal data under GDPR. **v3.7 N5:** players are tagged at setup with one tap per player (no auto-clustering); after that, boxes + court position + rules. **US build:** reel selection per player must not use tracked shot type or hitter attribution as a selection type ('378; flag for Legal); use the shared point list reframed on the tagged player. **Not face recognition** (biometric data, GDPR Art. 9) |
| **Low-confidence labels shown as "(?)" with one-tap correction** | v1 (review UI) | Feasible; it's the visible side of the verify gate. A label shows "(?)" when below its threshold, and a tap opens a correction through the same typed `Edit` API as the assistant (§2.7). Corrections go into the label pipeline with provenance (§2.7 (4)). Acceptance: "(?)" labels are wrong ≥ 5× more often than unmarked ones (the marker is informative), and ≤ 1 "(?)" per 10 shown labels |
| **Group-lesson mode, clips per kid** | **v2 (later stage)** | Technically feasible: drills, not matches, so no scoring; kids identified by bib colour or a coach tap (not faces); clips cut per drill and per kid from tracks + contacts; 6–12 small players is harder than 4 adults. **Privacy is the harder part:** children's data needs verifiable parental consent (GDPR Art. 8; the age of digital consent in Spain is 14 under the LOPDGDD; COPPA's verifiable parental consent applies under 13 in the US); a DPIA is very likely required; the club/coach is probably the controller and Vamos the processor (a DPA is needed); no face recognition; no pooled training on kids' footage by default; data minimisation and easy deletion; WhatsApp delivery to parents means a third-party processor. Counsel review before any build |

**Personal-reel lost-point weighting (Antony, 18 Oct; v3.2).** Each user gets a slider, `loss_weight` ∈ [0, 1], for how much ordinary points their team lost count in their personal reel: 0 = "only wins", 1 = "best points, win or lose". Default **0.5**, the coach's rule: lost points ×0.5 unless G_rally or G_diff ≥ 0.6 (`highlight_algorithm.md`). **Great-point exemption:** a fantastic point the opponents won is always included, at every slider value including 0. The slider only scales ordinary lost points. Engineering: a per-user setting applied at reel-assembly time on cached point scores, so moving it re-ranks without re-analysis.

**Processing budget implied by "results ≤ 10 min after the match"** (estimates, to be measured in wk 1–2):

| | Batch after the match (no incremental work) | Incremental during the match (recommended) |
|---|---|---|
| Work needed | Full analysis of a 90-min file in ≤ ~8 min (≈ 11× real time), plus ~2 min render | During the match: audio hits continuously (cheap), ball/court/players only in rally windows at reduced resolution, about 15–20 min of rally video per 90 min, must keep up in real time. After the match: decoder + ranking (seconds), render top 3 clips + a 30–60 s 9:16 best-point clip at 1080p (≈ 1–3 min with the hardware encoder), push |
| **iPhone 15 Pro class** | **Not realistic.** §3 estimates ~10–25 min per match-hour for analysis alone, so ~15–38 min for 90 min | **Realistic if** live analysis stays under ~30–50% of the ANE/GPU while recording, so the phone doesn't overheat in the sun. The full 4K edit, all stats and the per-player reels finish later (while charging) |
| **M2 Pro (Antony's workflow)** | Borderline: needs ~11× real time. The Gate E target is ≤ 30 min for the full deliverables. The quick subset (audio + reduced-res ball in rally windows + top-3 render) is plausible in ~5–8 min | Not needed. The Mac isn't at the court |

So "10 minutes" fits the product only as **quick results** (score, top 3, best-point push). The full match cut, the full highlights reel and the stats can take longer. This changes the iPhone architecture: analysis has to run on a live stream during recording, not only as a batch job.

---

## 6. Prototype plan and timeline

VamosVision already *is* the Python pipeline. No new prototype is needed, only real-footage runs and gap closure.

**Run end to end on a sample match (Antony's 17 Oct doubles):**
```bash
pip install -e ".[reel,stt,pose,swingvision,dev]"
ocv-swingcut match.mp4 --final "6-1 6-2" --stt --story --work work/ --render exports/
ocv-sv-audit sv_export.xlsx --out audit.md --segments work/segments.csv --hits work/rallies.json --score work/score_timeline.csv
ocv eval --pred work/events.json --labels ~/ocv-labels/      # private labels, never committed
```

**Gaps to close, edit first:** point segmentation (152 → 101); boundary labels for 17 Oct; v3 `jerk_p95` baseline and camera re-solve; render timing; `SportProfile` for padel (wall planes, rebound audio) and pickleball (court disambiguation, ball colour, paddle audio); live-ball filter (§2.6); scoring decoder with three rule sets; speech; Core ML/AVFoundation port.

**Timeline, v3.2 three-sport plan (superseded by the Option P table below; estimate; one founder + agents):**

| Week | Edit track (critical) | Scoring / other track |
|---|---|---|
| 1 | Label 17 Oct boundaries + warmup. Measure v3 `jerk_p95` and render time. Fix segmentation. **Record 3 padel matches in Ibiza. Decide the pickleball source and book sessions** | Decoder v0: three rule sets on synthetic + SwingVision sequences |
| 2 | Camera re-solve to the MD limits. Highlight pairs from Antony. Tennis Gate E dry run | Speech on pre-serve windows (EN/ES) |
| 3 | **Tennis Gate E.** Padel: wall planes, glass/mesh/hit audio classifier, labels | Server/side detection |
| 4 | Padel edit tuning, live-ball filter on club footage. **Pickleball footage must be in hand** | Padel outcome rules (walls) |
| 5 | **Padel Gate E.** Pickleball: court disambiguation, colour prior, paddle onset model, labels | Pickleball server 1/2 + spoken scores |
| 6 | Pickleball edit tuning | Final-ball outcome classifier, 3 sports |
| 7 | **Pickleball Gate E → Gate E passes for all three (Mac)** | Scoring labels for remaining matches |
| 8–11 | iOS port: Core ML models, AVFoundation render, review UI with "(?)" corrections. **Live incremental pipeline during recording**, guided setup, auto start/stop, battery/storage guards | **Gate S** per sport (wk 9–10). Player-ID gate (§2.5.1) by wk 10 decides per-player reels |
| 12 | Quick results ≤ 10 min, best-point push, tagging + shared reel (per-player reels if ID passed). **Gate R** | Per-sport heat/battery tests outdoors |
| 13–14 | **Gate D**, v1 release candidate | Overlay mode per sport decided |

**Timeline delta vs the v2 plan** (v2: tennis-first, scoring-first, padel/pickleball beta at week 6, iOS spike only; a comparable tennis-only iOS v1 would have been about weeks 8–9):
- **Edit-first re-order:** the first passing gate moves **earlier** (tennis Gate E at ~wk 3; under v2, edit quality was an end-of-plan review). Scoring's gate moves **~4–5 weeks later** (wk 3–4 → wk 9–10), but it no longer blocks v1 because of the editable overlay. Net effect on v1: **about 0 to −1 week.**
- **Three sports at v1:** padel adds **~2–3 weeks** and pickleball **~3–4 weeks** (including getting footage), partly parallel. Net **+4–5 weeks**, so v1 goes from about wk 8–9 to **~wk 12 (range 11–14)**. Labelling goes from ~70 h to **~170 h**. Pickleball footage is the swing factor: v1 slips week for week if it isn't in hand by wk 4.
- **Coach wish list (v1 items):** guided setup, auto start/stop, guards, "(?)" UI and the live incremental pipeline for 10-min results add **~+2 weeks (range +2–3)**, so v1 moves to **~wk 14 (range 13–16)**. Per-player reels in v1 add **+1–2 weeks** unless they ship in v1.1 (recommended fallback: shared reel in v1). **Android day one: +8–11 weeks** (recommend v1.x). Group-lesson mode: v2, +0 for v1.
- **AI assistant:** +0 weeks if it stays in v1.1 (recommended); **+2–3 weeks** if it's pulled into v1.
- **v3.2 data plan (§4.3):** an Ibiza pickleball bootstrap keeps v1 at **~wk 14** but tightens the range to **~13–15**. Adding the upload/flywheel backend to v1 is +0–1 week (~wk 14, range 13–16). **Option P** (tennis + padel v1, pickleball beta): v1 **~wk 12 (11–14)**, pickleball GA **~wk 20–22**.
- **What moves out:** coaching stats beyond those that pass Gate C, 4-player hitter attribution (v1.x, still in the risk list), the live watch scoreboard, and Android (timing open).
- **v3.3, Option P locked:** v1 (tennis + padel; pickleball beta) **~wk 12 (range 11–14)**. Pickleball beta 6–8 weeks from v1; pickleball full release **~wk 20–22**. The three-sport table above is kept for reference; the Option P table below is the plan.

**Timeline, v3.3 Option P (the plan; estimate; one founder + agents):**

| Week | Edit track (critical) | Scoring / other track |
|---|---|---|
| 1 | Label 17 Oct boundaries + warmup. Render timing (jerk baseline done: 0.333). Fix segmentation. **Record 3 padel matches in Ibiza. Book the pickleball bootstrap club** | Decoder v0: three rule sets on synthetic + SwingVision sequences |
| 2 | Camera re-solve to the MD limits. Highlight pairs from Antony. Tennis Gate E dry run | Speech on pre-serve windows (EN/ES). **Pickleball bootstrap recording (wk 2–3)** |
| 3 | **Tennis Gate E.** Padel: wall planes, glass/mesh/hit audio classifier, labels | Server/side detection. Pickleball labels |
| 4 | Padel edit tuning, live-ball filter on club footage | Padel outcome rules (walls). Pickleball: court disambiguation, colour prior, paddle onsets |
| 5 | **Padel Gate E → Gate E passes for tennis + padel (Mac)** | Final-ball outcome classifier |
| 6–9 | iOS port: Core ML models, AVFoundation render, review UI with "(?)" corrections, **live incremental pipeline**, guided setup, auto start/stop, guards. Upload/consent backend + watch links in parallel | **Pickleball beta entry gate on Mac (wk 6–7).** **Gate S** tennis + padel (wk 8–9). Player-ID gate by wk 9, incl. **RF-DETR Nano CoreML/MLX export + on-device latency check** |
| 10 | Quick results ≤ 10 min, best-point push, tagging + shared reel. **Gate R** (tennis, padel; pickleball setup check) | **TestFlight** incl. pickleball beta cohort (20–30 players) |
| 11–12 | **Gate D**, v1 release candidate → **v1 ~wk 12 (range 11–14): tennis + padel; pickleball beta (editable score)** | Overlay mode per sport decided |
| 12–20 | Pickleball beta (6–8 weeks): flywheel, 1–2 monthly retrains, full Gate E + Gate S on hand-labelled held-out sets | v1.1 work (assistant), Android if Antony chooses it (+8–11 weeks) |
| **~20–22** | **Pickleball full release** | |


### 6.1 Moment search: `ocv find` / `ocv reel --query` (MD feature request from Antony, v3.3)

Typed or spoken queries like "make a highlight reel of that crazy point in the second set at 5-4 down with the crazy save" (spec: `moment_search_spec.md` v0.1, with an Engineering review). "5-4 down" is read **from the user's side**, not server-first.

**Roadmap slot (weeks, Option P timeline), starting as soon as the MD's v4 camera work lands (within hours, rendering on 303246d; v3.3, 02:10):**

| Phase | Weeks | Scope | Effort (agent-days, estimate) |
|---|---|---|---|
| M0: Mac CLI v0 | **wk 3–4** | `ocv find "<query>"` and `ocv reel --query` (confirm or `--yes`). Deterministic EN/ES grammar → validated JSON filter. Per-point index from `story/highlight.py` features (rally length/duration, net exchange, audio reaction, pressure M, winner/ace/outcome) + the score timeline (SV import now). User-perspective score via `MatchSettings.user_team`. Top-3 with "why" lines from available signals only; reel uses camera.py + per-sport R1 pre-roll | **4–5** |
| M1: decoder + tracking descriptors | **wk 8–9** (after decoder v0 + Gate S tennis/padel and the player-ID gate) | Score from the decoder (not just SV import). Descriptors that need tracking + pose: save/get/dig/reflex volley → `G_diff`, shot types where they pass Gate C, verified key-shot replay | **3–4** |
| M2: voice + on-device LLM fallback | M2 Mac part wk 9–10; in-app with the assistant at **v1.1** | whisper.cpp/mlx-whisper (MIT) on the Mac; Apple Speech on-device on iOS; LLM fallback only on-device (Apple Foundation Models; MIT/Apache/BSD weights via MLX on the Mac) | **2–3** (+ iOS UI with v1.1) |
| Eval | wk 4 and wk 9 | **≥ 100 labelled queries; top-1 Wilson 90% lower bound ≥ 0.85** (MD, 02:10), EN/ES, typed + spoken, ambiguous scores, split by signal availability | **~1** + ~2 h of Antony's time |

**Total ≈ 10–13 agent-days** (estimate), off the v1 critical path. Adds ~2 h of Antony's time.

**Dependencies:**
- **Per-point index:** the scoring engine's per-point records (set, games, points, server) plus `story/highlight.py` features. Built and cached in the normal pipeline.
- **Set/game score from the user's perspective:** converted from the engine's server-first order using a confirmed `MatchSettings.user_team`. If the team isn't confirmed, search both readings.
- **Adjectives** ("crazy save", "insane rally") map to difficulty, reaction and rally features. Difficulty (`G_diff`) stays T0 until ball tracking, 4-player tracking (RF-DETR Nano) and pose exist. In M0, only rally, reaction and pressure descriptors work.

**Pushback (details in the spec's Engineering review):**
- **Score data:** on 17 Oct, 0 of 152 callouts were recognised and the decoder isn't built yet, so score filters work on SV-imported matches only until ~wk 8–9. *MD (02:10):* interim callout path. Spoken scores (server's score first) go Whisper → `callouts.py` → scoring stage; mismatches are flagged, not trusted. Needs better ASR first (0/152 on 17 Oct); being evaluated in the scoring-engine design.
- **"Verify module difficulty score":** not in the repo yet.
- **LLMs:** on-device only, MIT/Apache/BSD weights only. No Llama, Gemma or cloud models.
- **Mixed EN/ES voice:** a weak spot on Apple Speech, which takes one locale per request. *MD (02:10):* iOS option of whisper.cpp or a Core ML Whisper (MIT) next to Apple Speech.
- **Latency targets:** ≤ 1 s for the grammar path and ≤ 3 s for voice or the LLM fallback; render runs behind the confirm card.
- **Edit rules:** per-sport pre-roll instead of a flat 4 s. The key-shot replay is a new render primitive, T1-only.
- **Eval size:** 40 queries is too few for a top-1 ≥ 90% gate. *Resolved:* ≥ 100 queries, Wilson 90% LB ≥ 0.85.

**Point browser + favorites (spec v0.2; same timing, after v4):** a swipe feed of every point, a set/game scrubber, filter chips, and favorites (heart, double-tap or voice) with adjustable in/out and a note. Favorites work across matches and compile with the standard reel rules. CLI: `ocv fav add/list`, `ocv compile --favorites`.

| Phase | Weeks | Scope | Effort (agent-days, estimate) |
|---|---|---|---|
| F0: Mac CLI + desktop viewer | **wk 3–4** (with M0) | `ocv fav add <match> <point_id> [--note]`, `ocv fav list`, `ocv compile --favorites [--order chrono\|best] [--format 9x16\|16x9\|1x1]`. A library-level favorites store, time-anchored (below). Multi-match render conform (fps, resolution, aspect) + date/opponent card. A simple local viewer over per-point proxies (arrow keys, F, space) | **4–6** |
| F1: score-aware browsing | **wk 8–9** (decoder + server detection) | Per-game score labels on the scrubber; Won/Lost and Serve/Return chips from the decoder; "Has verified highlight" from T1 captions | **1–2** |
| F2: iOS | wk 10–12 **only if it fits in the v1 review UI; otherwise v1.1**. Voice "favorite this" ships with the assistant at v1.1 | Swipe feed with pre-buffered proxies, scrubber, chips, heart/double-tap, trim handles, global Favorites shelf, compile | **5–7** |

**Total ≈ 10–15 agent-days**, so moment search + point browser together come to **≈ 20–28 agent-days**, off the v1 critical path unless F2 is pulled into v1.

**Dependencies:**
- The per-point index and `story/highlight.py` (same as moment search).
- Decoder + server detection for score labels and the Won/Lost and Serve/Return chips. Until then they work only on SV-imported matches; otherwise the scrubber shows "Game n" with no score.
- camera.py and the renderer for compile, including a new 1:1 crop solve.
- `UserConfig` (per user, already in `story/config.py`) is the natural home for the global favorites shelf.

**Pushback:**
- **Point ids aren't stable** across re-analysis; segmentation will change (152 → 101 segments). Store favorites as match content hash + in/out timestamps, and re-map to the overlapping point on re-index. *Agreed (MD, 02:10).*
- **Global shelf:** `favorites.json` "next to the match index" can't hold a cross-match shelf on its own, so it needs a library-level store.
- **Card cuts:** a flat "4 s pre-roll" should be the per-sport R1 rule. "Tight end" breaks the ending invariant (last contact + 2.0 s); user trim handles may override it only as an explicit user choice. *Agreed (MD, 02:10):* "tight end" = the existing end rules; manual trim is the only exception.
- **"Best first" across matches** needs cross-match normalisation (the per-match percentiles aren't comparable; a library CDF needs ≥ 5 matches). *Agreed (MD, 02:10):* hidden until ≥ 5 matches; chronological before that.
- **Source video:** multi-match compile needs every source master still on disk. The storage guard's "keep rallies only" cleanup has to protect favorited ranges.
- **Swipe-feed latency:** next card starting in ≤ 300 ms needs low-res per-point proxies built in the pipeline, which costs some storage.

---

### 6.2 Multi-phone mode (optional upgrade; Antony, 19 Oct 2026)

One phone stays the default. Two or more phones are an optional upgrade.

- **Free placement:** phones can face any direction, need not be level or lined up with each other, and can be different models.
- **Self-calibration:** each phone works out its pose from the court lines it sees. With too few lines, it aligns using the ball and players it shares with another phone; if that still isn't enough, the app flags it so the user can nudge it.
- **Time sync:** by sound (hit pops).
- **3D ball:** triangulation; best when cameras sit at wide angles to each other.
- **Example setups:** low camera behind the baseline (depth, in/out, TV-style look) + side camera (net clearance, coaching stroke view).
- **Weighting:** each camera's data is weighted by its measured contribution, so a weak angle never hurts the result (fits the multi-cue cascade).
- **Reel:** can cut between angles.
- **Main gain:** fewer errors on line calls and far-court bounces.

## 7. Top risks and mitigations

| # | Risk | Type | Likelihood / impact | Mitigation |
|---|---|---|---|---|
| 1 | **Edit quality doesn't beat SwingVision in blind tests** in tennis and padel at v1, and in pickleball at full release (70% reels / 60% full cut). It's now the core product | Product / technical | Medium / High | The MD's spec as the single source of style. Measured gates per sport. Fix segmentation and the camera first. Weekly blind A/B with Antony |
| 2 | **Pickleball data (mitigated for v1 by Option P, v3.3):** no own footage yet, and no confirmed-licence public set. It's **off the v1 critical path**, but it gates the pickleball beta entry (bootstrap) and full release (~wk 20–22). Residual risk: low beta opt-in or noisy labels delay full release | Data / schedule | **Medium / Medium** (was High / High; v3.2 Medium / High) | Bootstrap in Ibiza (one club, 6–8 matches, footage by wk 2–3; fallback: Antony's own games; CC/creator-permitted YouTube top-up, §4.2). Beta flywheel from TestFlight (~wk 10–11) fills the diversity gap. Eval sets always hand-labelled by us, never from the flywheel. Delay pickleball's full release rather than lower its gates |
| 3 | **Ball tracking across three balls and courts:** padel glass reflections and rebound sounds, coloured pickleballs, stray balls from neighbouring courts | Technical | High / High | Per-sport priors (§2.2), live-ball rule (§2.6), wall-plane model, per-sport audio classifiers, own labelled data |
| 4 | **Team bandwidth:** three sports at once plus the iOS port with one founder + agents | Execution | High / High | Edit-first gates. Scoring and stats can't block v1. The assistant waits for v1.1. Python stays the reference with parity tests |
| 5 | **Patents:** SwingVision [US 11,893,808 B2](https://patents.google.com/patent/US11893808B2/en) (phone + NN extracting a ball's 3D property from ball and court-line pixels; claims 5/12 name scoring events). Infinity Cube [US 10,467,478 B2](https://patents.google.com/patent/US10467478B2/en) (claim 17: auto-updating a score from a detected event; active to 2037). Maiden AI US 11,615,540 B2. Sony/Hawk-Eye. **Auto-highlight/auto-edit patents not yet searched** | Legal | Medium / High | Freedom-to-operate review by patent counsel before launch, now including auto-editing and highlight selection. No legal conclusion here | **v3.6:** claim elements and design-arounds in §2.8; '478 claim 17 depends on claim 1 (buffered-image transfer); the planned 3D physics fit was closest to '540 and is dropped (D2).
| 6 | Scoring accuracy (was #1) | Technical | Medium / **Medium** (an editable overlay contains it) | §2.4 decoder, review queue, Gate S decides the overlay mode |
| 7 | Privacy and consent: footage of other players, **tagging others by phone number**, children (and the later **group-lesson mode**: parental consent, DPIA, no face recognition, §5.1), GDPR (Spain/EU), data uploads for training | Legal | Medium / High | On-device by default. Opt-in uploads. Under-14 restrictions in Spain (COPPA under 13 in the US). Player consent for any training footage. Counsel review |
| 8 | AI assistant: hallucinated edits, user label noise | Product | Medium / Medium | §2.7: typed reversible tools, confirmation, provenance, v1.1 |
| 9 | Platform: **10-min quick results need live analysis while recording** (heat in the sun, battery, background limits); 4K60 storage (~36 GB per 90 min) | Platform | Medium / **High** | Incremental pipeline at reduced resolution, Gate R and Gate D, 1080p60 fallback chosen at setup, keep-rallies-only after processing, full edit finishes while charging |
| 10 | Final-ball in/out near the line | Technical | Medium / Low | Scorer input only. Close ones go to other signals or confirmation |
| 11 | Expectation gap: the Coach and the PDF want Android at launch (many Spanish players, juniors and parents use Android); this plan's v1 is iOS only | Market | Medium / Medium | **Android timing open for Antony** (+8–11 weeks, estimate). Portability rule (§3); optional opt-in cloud path for Android later |
| 12 | **Premium backup storage cost and data handling** | Cost / legal | Medium / Medium | **Estimate from bitrates:** 4K60 HEVC ≈ 45–55 Mbps ≈ **20–25 GB per match-hour** (Apple's ~0.4 GB/min); 1080p60 HEVC ≈ 12–16 Mbps ≈ **5–7 GB per match-hour**. At an assumed ~$0.02/GB-month standard object storage, a 4K match-hour costs ~$0.40–0.50/month to keep. A user recording ~6 match-hours/month at 4K adds ~135 GB per month, so after 12 months ~1.6 TB ≈ $30+/month: **more than the €4.99–6.99 Pro hypothesis.** Mitigations: quotas per tier, rally-only masters (~20–25% of the file), 1080p option, cold storage after 30–90 days (assumed ~$0.004/GB-month), egress for re-downloads (assumed ~$0.05–0.09/GB). **Encryption at rest** (per-user keys) and in transit; **deletion on request** (and on cancellation after a grace period); EU hosting; **training use stays a separate opt-in** (§4.4.5), never implied by backup. Pricing → CEO |
| 13 | **Opt-in cloud processing: cost, parity and upload time** (v3.7: EU build only, N3) | Cost / technical | Medium / Medium | **Server cost estimate per match-hour:** GPU inference on rally windows only (~12–15 min of rally video per match-hour) on an assumed ~$0.7–1/h GPU ≈ $0.05–0.10, plus full-file decode and 4K render/encode ≈ $0.05–0.15, plus output egress (1–3 GB at an assumed $0.05–0.09/GB) ≈ $0.05–0.25. **Total ≈ $0.15–0.50 per match-hour** (estimate). Upload is the bottleneck: ~20–25 GB at 4K60 takes ~1 h at 50 Mbps up, so offer 1080p or rally-trimmed upload. **Parity:** same engine and model versions, checked by the Gate D parity test. Server and Core ML numerics differ slightly, so "identical" means within Gate D tolerances (cuts ±1 frame, identical scores). Encrypted upload, deleted after processing unless premium backup is on; no training without opt-in. Likely premium tier; pricing → CEO. Not in v1 unless pulled in (~2–3 weeks backend) |

## 8. Licence & patent items for Legal review (before launch/sale)

**Policy (Antony, 19 Oct 2026):** licence and patent concerns do not block or slow development. We use the strongest models and approaches (TrackNetV3 weights, AGPL tools where better, 3D tracking in all builds). Every item is logged here so Legal can review it **before any public launch or sale**. Nothing below is a legal conclusion. Keep this list current: add a row whenever a new model, weight file, dataset, vendored code or patent-sensitive feature goes in.

| # | Item | Where | Status / why it needs review |
|---|---|---|---|
| L1 | **TrackNetV3 checkpoints** (`TrackNet_best.pt`, `InpaintNet_best.pt`) | `opencourtvision/ball/tracknet3.py`, `ocv-fetch-weights tracknetv3` (downloaded at runtime, not in git) | Repo LICENSE is MIT and its text names "pretrained model checkpoints", but the checkpoint licence is **unconfirmed** for commercial redistribution, and the training data (badminton shuttlecock set) licence is not stated. Confirm before shipping weights in an app bundle. |
| L2 | **TrackNetV3 network code** (vendored, unmodified) | `opencourtvision/ball/_vendor/tracknetv3/` | MIT, notice kept. Low risk; confirm notice placement in the app's acknowledgements. |
| L3 | **AGPL-3.0: Ultralytics YOLO / YOLO11-pose** | was `tools/point_winner/pw_tracks.py` (AGPL pose import removed; player boxes are RF-DETR Nano, Apache-2.0). Good-Tennis baseline still depends on that AGPL package and stays outside the repo | AGPL copyleft would apply to anything shipped or served with it. The import is gone from this tree. Do not add it back. |
| L4 | **AGPL-3.0: BoxMOT** | not used yet (allowed in development under the new policy) | Same as L3 if adopted for player tracking. |
| L5 | **3D ball trajectory, 3D shot speed, two-phone 3D fusion** | `opencourtvision/ball/physics3d` (PR #18), `opencourtvision/research/unconstrained` (PR #19), `ci/us_build_denylist.txt` + `scripts/build_variant.py` EXCLUDE_US | Conflicts with design rules **N1–N5** (§2.8.6; D3+: nets output 2D/audio only, no 3D trajectory or speed) for **US/UK** builds, i.e. the SwingVision / PlaySight / Hudl patents in §2.8. The US artefact still excludes these modules (the us-build-scan job enforces it and currently passes); shipping 3D in all builds means removing them from the denylist, which needs Legal sign-off first. |
| L6 | **Line calls** (in/out decisions as a product output) | not built; product rule keeps them out | Same patent family as L5 (§2.8, N1–N5); also an accuracy/liability question. |
| L7 | **RallyVision ideas** | idea source only | Upstream repo has **no licence**: no code, weights or data copied; confirm the ideas-only position. |
| L8 | **RallyClip** (iroblesrazzaq/RallyClip) | benchmark target / idea source | No licence file: no code, weights or data used. |
| L9 | **yastrebksv TrackNet (tennis) weights** + TennisProject / TennisCourtDetector | `tools/point_winner/pw_tracks.py` (research measurement), `ocv-bench-ball` baselines, optional `reel --tracknet` | No licence on code or weights; training set (TrackNet v1 tennis, broadcast video) unlicensed. Research only; never ship. |
| L10 | **WASB-SBDT tennis weights** | candidate A/B (`docs/physics_ball_tracker.md`) | Code MIT; tennis weights trained on the unlicensed TrackNet v1 tennis set. |
| L11 | **MonoTrack** (badminton 3D) | ideas only (`docs/physics_ball_tracker.md`) | Adobe Research non-commercial licence: ideas only, no code. |
| L12 | **keypoint-MoSeq** | concept cited (pose syllables) | Harvard non-commercial licence; our segmenter is independent. Pose syllables are also excluded from the US artefact. |
| L13 | **Ported bounce clean-up** (philippdubach/tennis-vision) | `opencourtvision/ball/bounce.py`, `LICENSE.tennis-vision` | MIT, notice kept. Low risk. |
| L14 | **Fonts** (Barlow Condensed, Archivo Black, JetBrains Mono) | Vamos app (PR #20) | SIL OFL 1.1; licence texts shipped next to the fonts. Low risk. |
| L15 | **Music / SFX in exported reels** | highlight style spec (PR #20) | Only licensed catalogues with a stored licence ID; Uppbeat / Pixabay terms to re-check before baking music into files. |
| L16 | **CC BY training footage** | `tools/cc_footage`, `rallycut/footage_sources.md` | Attribution obligations (credits manifest) for any model trained on it; red-flag sources (re-uploads, broadcasts, minors) already removed. |
| L17 | **Patent-sensitive features already gated** (score-pressure weights, Sony '676; vision-triggered clips, PlaySight '807; colour-mask triggers, Hudl '986; per-country decoder gate) | §2.8.5–§2.8.9, `ci/us_build_denylist.txt` | Development may ignore these gates; any change to what the US/UK artefacts contain needs Legal review first. |
| L18 | **OSNet network code** (deep-person-reid, vendored unmodified) | `opencourtvision/players/_vendor/osnet/` | MIT, notice kept. Low risk. |
| L19 | **OSNet re-ID weights `osnet_x1_0_msmt17`** | `opencourtvision/players/reid.py` (downloaded at runtime to `$OCV_CACHE/osnet`, not in git) | Trained on **MSMT17**, a research-only dataset (non-commercial terms). The weights' commercial use is **unclear**; options before ship: Legal clearance, or retrain OSNet on licensed / own opted-in data. |
| L20 | **RF-DETR Nano COCO weights** (pretrained, person class) | `tools/player_id/pid_run.py`, Mac venv `~/venvs/rfdetr` | Code and weights Apache-2.0; COCO images are Flickr photos under mixed CC licences. Confirm the weights' use in a paid app. |
| L21 | **GDPR: appearance re-identification of players** (OSNet embeddings, clothing colour inside Apple Vision person masks, pose-derived serve role) | `opencourtvision/players/` | Design keeps out faces, body measurements and gait (no biometric templates by intent); embeddings are per match, on device. Legal / DPO to confirm whether re-ID embeddings count as biometric data (Art. 9) and what notice the players (incl. opponents, bystanders who are detected then dropped) need. |
| L22 | **Per-match learned models** (re-ID metric head, in-play MLP, pose-role MLP, fusion weights) trained on the user's own footage | `opencourtvision/players/learned.py`, `tools/player_id/pid_eval.py` | Personal-data artefacts of the people filmed: keep on device, delete with the match, never pooled unless the shared-training opt-in covers them. |


---

### Sources
OpenCourtVision repo (README, ROADMAP, THIRD_PARTY_NOTICES, docs/pose.md, labels/README.md, `opencourtvision/scoring/`, `.github/ISSUE_SEED/`). SwingVision export audit: `/workspace/swingvision/audit.md` (101 points, 15 games; replayed winners reproduce game scores; 16/72 winners disagree with the last shot) and our timeline `/workspace/swingvision/ours/score_timeline.csv` (152 rows, all "?"). SwingVision AI Scoring: [Dec 2023](https://swing.vision/newsletters/ai-scoring), [v2 beta](https://swing.vision/newsletters/mount-bundle-ai-scoring). Patents read on Google Patents, 18 Oct 2026: [US 11,893,808 B2](https://patents.google.com/patent/US11893808B2/en) (claims 1–20, active, adjusted expiry 2041-07-21), [US 10,467,478 B2](https://patents.google.com/patent/US10467478B2/en) (claims 1–19, active, adjusted expiry 2037-08-09). TrackNet: [arXiv 1907.03698](https://arxiv.org/abs/1907.03698). TrackNetV2: [NYCU](https://scholar.nycu.edu.tw/en/publications/tracknetv2-efficient-shuttlecock-tracking-network/). NUS doubles thesis: [arXiv 2507.02906](https://arxiv.org/abs/2507.02906). SwingVision ITF PAT approval: [PAT-25-037](https://www.itftennis.com/media/15294/pat-25-037-approval-report-swingvision.pdf). Apple Vision trajectories: [docs](https://developer.apple.com/documentation/vision/identifying-trajectories-in-video). Licences checked via each GitHub repo's licence metadata (TrackNetV3 MIT, including checkpoints; RT-DETR, D-FINE, RF-DETR, mmpose, MediaPipe, MOTIP, Label Studio Apache-2.0; ByteTrack, BoT-SORT, WASB-SBDT, CVAT MIT; rtmlib Apache-2.0; Ultralytics, BoxMOT AGPL-3.0; yastrebksv TrackNet and TennisCourtDetector have no licence). SwingVision speed method vs radar: user reports ([r/10s](https://www.reddit.com/r/10s/comments/1fcnpkr/how_big_is_the_difference_in_shot_speeds_between/)), which are anecdotal. v3 additions: FIP Rules of Padel ([PDF](https://www.padelfip.com/wp-content/uploads/2024/11/FIP-Rules-of-Padel.pdf): ball Ø 6.35–6.77 cm, internal pressure 4.6–5.2 kg, underhand serve at or below waist, serve fault on mesh after the bounce; Star Point [announcement](https://www.padelfip.com/2025/12/between-innovation-and-tradition-introducing-the-star-point-the-scoring-system-that-appeals-to-everyone/)). USA Pickleball [equipment standards](https://usapickleball.org/docs/rules/USAP-Equipment-Standards-Manual.pdf) (Ø 7.29–7.54 cm, 26–40 holes, one uniform colour) and [2026 rule changes](https://usapickleball.org/docs/rules/USAP-Rulebook-Change-Document.pdf) (rally scoring provisional). PadelTracker100 licence CC BY 4.0 ([Zenodo](https://zenodo.org/records/14653706)). Apple Foundation Models ([WWDC25](https://developer.apple.com/videos/play/wwdc2025/286/), [WWDC26 PCC](https://developer.apple.com/videos/play/wwdc2026/319/)). API prices: [Gemini](https://ai.google.dev/gemini-api/docs/pricing), [OpenAI](https://developers.openai.com/api/docs/pricing) (both read 18 Oct 2026).
