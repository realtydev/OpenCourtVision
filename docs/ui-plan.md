# OCV UI and platforms

The user-visible product name is **OCV**. This document is the plan for a best-in-class, AI-native app around the OpenCourtVision engine. An earlier prototype UI existed under a previous product name; it is **reference only**, not the specification. Useful flows to keep in mind: import a match, run the local engine, correct and label points, browse a score timeline, and export highlights. The look, information architecture, and product ambition are new.

The GitHub repository name remains OpenCourtVision. Historical mentions of the old name may appear in docs only.

## Vision

**Exceed professional sports broadcasters' editing and production for the individual, with minimal input from users — as easy as pressing record and uploading the videos, and it does the rest.** Create sustainable hosting with BYO cloud storage and also offer a paid cloud storage option for those who don't care. Gamify training to create a positive feedback loop on training. Have a fun way for people to get fun clips from their matches for the memories and to share with friends and the world. Eventually work in technical and strategy coaching. Eventually host big time leagues and tournaments. Lots of marketing potential if we grow a network.

That is the path the phases below trace: accurate scoring and video segmentation first, exceeding professional quality; then the fun clips and sharing; then coaching; then leagues and tournaments — with the network effect as the growth engine.

The beachhead audience is **tennis YouTubers and content creators**: the person with a camera and a YouTube channel gets broadcast-level output with minimal input. That is the concrete expression of this vision.

## Sports in scope

Tennis, padel, and pickleball from the start — padel and pickleball are in scope right away, not a later expansion; too big to leave behind. Phase ordering does not change, but the sports scope is explicit from day one.

- **Court geometry differs:** padel has walls and glass, pickleball has a smaller court — calibration and tracking have to handle each.
- **Scoring differs:** padel scoring is tennis-like; pickleball scoring differs from tennis.
- **Existing work counts:** the pickleball court-geometry work (issues #150–153) is part of this.

## Sports expansion

The engine is built sport-agnostic: a shared core (segment video into points, track ball and players, score, cut highlights) plus a per-sport definition layer (court geometry, scoring rules, label schema). Tennis, padel, and pickleball are the first three sport definitions — no tennis assumptions hard-coded into the core.

Next candidates after those three: badminton, squash, and table tennis — same point-and-rally structure, same single fixed camera.

Later: team court sports, volleyball included — a bigger step (more players, different camera angles, different scoring), so later-phase, not in the first expansion wave.

OCV should feel like a modern coaching partner, not a research tool with a form around it.

- A **coach-style assistant** you can ask about your match. Answers are grounded in that match's events and stats, and they cite points with timestamps so you can jump to the rally.
- **Automatic insights** after each match: what stood out, what slipped, and what to try next, still grounded in local data.
- **Natural-language search** over points, for example "show my double faults on break points."
- **Polished design.** Visual design gets its own pass (design tokens and theming first, so a later design system can land without a rewrite).
- **Accountability on contentious calls.** Disputed line calls are a real pain point in matches, and having the recording keeps people accountable — the video is the evidence that settles it.

AI features are optional. The core app works offline with those settings off. No paid service is required, and no API keys belong in the repository.

## Priority

The priority now is **accurate scoring and video segmentation**. They are the foundation everything else stands on — highlights, the labeling feed, social, platforms. The bar for "done" on them is to **exceed what professional broadcasts do today**, not just match it. Once scoring and segmentation reach that quality in production, focus shifts to the other aspects.

## Screenshots

Design direction mockups rendered from synthetic example data (MatchReport v2); not live app output. Players appear as Player A/B.

### overview-mac.png

![Overview of OpenCourtVision’s one-shot match report on a Mac window, showing processing, score, heatmaps, stats, highlights and a US-region report. Design mockup built on synthetic fixture data, not a live app screenshot.](media/ui/overview-mac.png)

Contact sheet of the one-shot match report on Mac (processing, summary, score timeline, heatmaps, stats, highlights, export, trust, and a US-region report).

### overview-iphone.png

![Overview of the same one-shot match report on iPhone. Design mockup built on synthetic fixture data, not a live app screenshot.](media/ui/overview-iphone.png)

The same report flow on iPhone, including processing, in-play Deuce summary, score lock, heatmaps, stats, highlights, and a US-region report.

### mac-match-summary.png

![OpenCourtVision Mac report summary. The match is in play at deuce, the score is locked by the user, and three coaching cards sit below. Mockup on synthetic fixture data.](media/ui/mac-match-summary.png)

In-play match summary on Mac. Hero score reads Deuce; the score is locked by the user; three “What to work on” cards sit below.

### mac-score-locked.png

![OpenCourtVision Mac score timeline. Point 8 is locked by the user; later points follow from that lock. Mockup on synthetic fixture data.](media/ui/mac-score-locked.png)

Score timeline with a user lock on point #08. Later points in the game are marked “From the lock.”

### mac-heatmap-tennis.png

![OpenCourtVision Mac heatmap of bounce placements on a drawn tennis court, with measured and unsure marks. Mockup on synthetic fixture data.](media/ui/mac-heatmap-tennis.png)

Tennis bounce placements on an abstract court (measured dots and one unsure hollow).

### mac-stats-tennis.png

![OpenCourtVision Mac stats screen with rally totals, a shot-mix bar, and player rows, including Unsure and Not called values. Mockup on synthetic fixture data.](media/ui/mac-stats-tennis.png)

Rally tiles, shot-mix bar, and a two-player table for Player A and Player B.

### mac-highlights.png

![OpenCourtVision Mac highlights screen with an abstract court preview and a list of starred and automatic highlights. Mockup on synthetic fixture data. No real footage.](media/ui/mac-highlights.png)

Highlight reel with an abstract court placeholder and a list of Long rally, Break point, and Starred clips.

### mac-trust-confidence.png

![OpenCourtVision Mac trust screen listing each stat with its confidence, including Unsure, Not called, and a few Check this hints. Mockup on synthetic fixture data.](media/ui/mac-trust-confidence.png)

“How sure” / Trust view, explaining Unsure vs Not called, with Check this only on lower-confidence cells.

### mac-us-report.png

![OpenCourtVision Mac report for a United States match, final score 2–0 with a 7–5 tiebreak, locked by the user, with placements and stats still shown while line calls and ball speed stay off. Mockup on synthetic fixture data.](media/ui/mac-us-report.png)

Complete US-region report. Player A won 2–0, tiebreak 7–5, locked by the user.

### iphone-label-review.png

![OpenCourtVision iPhone point-review screen. An abstract court, a 30–15 score between A and B, and a Check this hint on the model’s winner. Mockup, placeholders only, no real footage.](media/ui/iphone-label-review.png)

Point-review / label-feedback flow on iPhone: abstract court placeholder, A/B score 30–15, and a Confirm point control.

## What already exists (inventory)

These are starting points and flow references, not a mandate to clone the old interface.

- **Unmerged web prototype** on branch `feature/web-beta` (`apps/web` plus a small Python server). Invite-only shell with a match page: file picker, analyse, reel list, best points, score timeline, and a one-tap correction queue. Useful as a flow reference. Not on `main`. Port only MIT-clean, local-only ideas. Do not carry over accounts, geo-gates, hosted collectors, or prototype styling.
- **Point labeler / trainer** already on `main` in `tools/labeler/`. Local stdlib server on `127.0.0.1`. Keyboard-first review of a match video: correct point start and end, winner, server, and running score; notes; favourite stars and a favourites pass. Saves `ocv.point_labels.v1`, which feeds `opencourtvision.labels.points` and evals.
- **SwiftUI Mac + Watch shell** already on `main` under `apps/` (directory still uses the old product name). Import, points table, fix queue, highlights export, a personal-model screen, and Watch score taps. No third-party Swift package dependencies. User-visible names will change to OCV in a later phase. A native iPhone target can share that SwiftUI code. Device installs need Apple signing, which is still being arranged.
- **Maintainer bounce labeler** in `tools/bounce_marker/`. Local helper only. It must not ship private default paths or private labels.
- **Early design mocks** (setup, reel, corrections, skills dashboard, rewards and badges, weekly focus, Clip of the Week). Use them as product ideas. Do not commit mock assets that may include private stills.

## Platforms

v1 covers **Mac, Windows, Linux, iPhone, Android, Apple Watch, and other wearables** — all platforms from the start. Order of work:

1. **`ocv ui` — local web UI on Mac, Windows, and Linux.** Bind `127.0.0.1` by default. Use `pathlib`, a portable `ffmpeg` lookup, and no OS-specific paths. This is the foundation.
2. **Responsive, installable PWA** so a phone on the same network can open the UI (a fast path to iPhone and Android). Default bind stays loopback; same-network access is an explicit opt-in later.
3. **Rebrand the existing SwiftUI Mac + Watch app to OCV** (user-visible strings, app name, and bundle display names).
4. **Native iPhone** from the shared SwiftUI code. Apple signing for iPhone and Watch builds is still being arranged.
5. **Android** by wrapping the web UI (Capacitor or Trusted Web Activity, MIT/Apache licences only), unless a native app is later justified.
6. **Optional later:** a Tauri desktop wrapper around `ocv ui` (permissive licence only).
7. **Other wearables in v1 scope:** **Wear OS** (Samsung Galaxy Watch, Pixel Watch, OnePlus, Xiaomi — one Wear OS app covers them); **Garmin** (Fenix / Forerunner / Venu, via Connect IQ) for the sports crowd — Garmin works with both iPhone and Android. **Huawei** (HarmonyOS watches, popular in China): the Chinese market is in scope, but Huawei distribution and signing are a separate question to resolve, not something to over-promise now.

**Compute floor (constraint, not a decision):** local on-device processing implies a minimum compute level for supported devices — the same trade-off SwingVision hit, whose Android support waited until the compute was there (iPhone back to the 11). No exact floor is set here; it gets set when each platform is built.

**Watch live preview:** the watch app shows a live preview of the court to help with optimal camera alignment — the player checks the framing on their wrist while setting the camera up, instead of walking back and forth to the phone.

**Packaging:** v1 ships as a proper installer (app download) for desktop and through the app stores for mobile and wearables — not PyPI-first. The Python package stays for developers; non-developers install the app.

## Phases

1. **Foundation (`ocv ui`).** Drag-and-drop or file-picker import; auto-run the existing local pipeline with progress; phone capture — an easy way to connect a phone to the computer and sync video to the desktop for processing (record on the phone, process on the bigger machine; local network, cable, or app pairing — mechanism not picked yet), because the desktop has the compute the phone may not; point-review trainer (scrub, correct start/end, winner, score, labels); scoring mode per match — manual or AI-assisted — and favourite stars on points; save `ocv.point_labels.v1` and a `labels/` event-schema export for `ocv eval` and training; score timeline and points list; optional highlights hook. Clean APIs so AI features can slot in. A thin, stubbed, off-by-default AI hook (no model, no keys, no network required). Cheap gamification hooks (favourites; local match and label counts). Camera mounts in two paths to make "press record" easy — buy a mount via affiliates (Amazon sells padel mounts too, a concrete affiliate example), or download and print a free 3D-printable mount design (those designs can use household items like rubber bands as part of the design, e.g. as the grip/attachment); for padel, suction cups from a hardware store also work as a mount — they stick to the glass walls. No specific mount designed here. Gimbal support for recording is a planned capture capability — stabilized footage from a phone gimbal improves tracking quality, and longer-term the app could drive the gimbal to follow the action. No SDK picked, no specific gimbal named here. Design tokens / theming. Responsive layout. Brand: OCV.
2. **AI-native coach, insights, and search.** The assistant, automatic post-match insights, and natural-language point search. LLM access uses a pluggable provider interface. The default is local, free, and opt-in (for example Ollama or another local model). A user may optionally supply their own API key for a remote provider. Search uses local embeddings. All of this is optional. The core stays usable offline with AI off. No paid service is required. No keys in the repo.
3. **Richer match review and installable PWA.** Reel player, best-points list, one-tap correction queue, sport switcher; PWA / same-network access behind an explicit flag.
4. **Skills dashboard and rewards.** "Your game" stats, weekly focus, week streak, badges (First match, 10 matches, Trusted labeller, long rally, Clip of the Week, Most improved). Local-first. No invented "power" ratings. No paid upsell.
5. **Native Apple rebrand, then iPhone.** OCV naming on Mac and Watch; then a native iPhone target. Signing is still being arranged.
6. **Privacy and optional sharing** (later). Consent, delete-my-data, and any hosted collector stay out of the early phases.
7. **Android wrap** (Capacitor or TWA, MIT/Apache only) unless native is justified; optional Tauri wrapper.
8. **Later social layer.** Clip of the Week voting, leaderboards, and prizes (no purchase required, no paid entitlements), if and when that is a product decision. The eventual direction beyond that is hosting big-time leagues and tournaments on the same network.

Each implementation phase should land as its own reviewable pull request with tests. Synthetic or already-committed fixtures only in CI. Real match footage and real-match labels stay out of the repository.

Training-data contribution: planned. By default, contributed or corrected labels stay on the user's device and are not uploaded anywhere. EU users may later optionally opt in to upload labels (CC BY-NC 4.0, no video) to a Hugging Face dataset; that upload is optional and never a default, and is not live (consent wording pending; nothing is created or collected until Antony explicitly approves it). Completely separate from bring-your-own storage (see below).

## Scoring modes and the learning loop

Users choose how a match is scored: **manual scoring** (they keep the score themselves, point by point) or **AI scoring** (the engine scores and they correct it). Either way they can mark **favourite points**.

Manual corrections and favourites are the learning signal: they feed highlight ranking (which points are worth surfacing) and scoring calibration (where the engine gets the score wrong), so the app picks better highlights and scores better over time. This builds on what already exists — point review and correction, the score lock, and favourite stars in the labeler.

**Blind scoring (how the engine scores without relying on calls):** the server's position is the biggest, steadiest marker — server on the deuce side means an even point in the game, ad side means an odd point. Side changes (changeovers) are unreliable, players sometimes don't switch, and players sometimes misremember the in-game score. Worst case the system still guarantees an accurate **set** score; the game score is best-effort. **Score callouts reflect what the players believe:** the shown score is the believed score, locked in only when serve side and rally outcome agree; otherwise the system holds or abstains.

The loop stays human-reviewed: corrections improve the engine through the existing labels-and-eval flow, never by silent auto-training. Labels stay on the user's device by default, under the same contribution rules as the rest of the plan.

## Gamified labeling and community feed (later)

Later-phase direction — social layer, phases 6/8 territory, only after opt-in sharing exists; not near-term work. A feed of games other users have shared, where people can watch, edit, and label points.

- **Community labeling:** anyone watching a shared game can correct point boundaries, winners, and scores, and add labels.
- **Consensus is the quality signal:** labels and segmentation that many independent labelers agree on are valued above one-off labels.
- **Leaderboard:** labelers earn standing for accurate, consensus-backed contributions.
- **Featured surfacing:** popular games and points rise and get featured in the feed.

The point is a positive feedback loop for training models: labels improve the models; better models make better highlights and scoring; better highlights and scoring draw more engagement; more engagement produces more labels.

Guardrails, as with the rest of the plan: sharing is opt-in only; consent wording is required before anything is shared or collected; labels stay local by default; no faces or biometrics; nothing is collected until Antony explicitly approves it.

## Sustainable video uploads (later)

Later-phase roadmap item, tied to the sharing/social layer — this is the piece the labeling feed depends on. People upload full games (a raw match can be 13+ GB), so the plan has to say how that works sustainably. The answer is not central hosting.

**The model: bring your own storage and hosting.** People keep their videos in their own cloud storage, and OCV's feed only references them — links and metadata, not the video bytes. There is no central OCV storage or bandwidth bill to sustain. Storage follows the same order already approved in the bring-your-own-storage plan (PR #198): local by default, S3-compatible first, then Google Drive/Dropbox, then iCloud.

- **Upload:** uploads go into the owner's own storage, chunked and resumable (including from mobile), so a 13 GB match survives a dropped connection and can finish in the background.
- **Playback:** the feed never streams the raw file. Shared videos get lightweight transcoded proxies for playback in the feed, generated on the uploader's device; the raw file stays in the owner's storage and is only fetched on demand.
- **Cost and retention:** because the bytes live in the owner's storage, OCV pays no storage or bandwidth for shared videos. Retention and deletion follow the owner's storage — deleting the video from their storage removes it from the feed. The plan still needs a stated retention/deletion policy for the feed's own metadata (links, labels, comments).
- **Privacy and consent:** only videos the owner has explicitly shared appear in the feed. Sharing is opt-in, consent wording is required, no faces or biometrics, and nothing is collected until Antony explicitly approves it.
- **Premium OCV hosting (paid option):** alongside bring-your-own hosting, OCV can offer its own hosting as a paid tier for people who don't want to manage their own storage. Bring-your-own is the free default; premium hosting is the paid alternative. Pricing and provider choice are open questions to think through later — no prices and no provider picked now — including per-GB storage and bandwidth costs, which provider, and what tier structure.

Trade-offs to acknowledge honestly: playback has to work across varied hosts (public links, signed or expiring URLs, different providers); a video disappears from the feed if the owner's storage goes away or the link expires; and the experience is only as reliable as each owner's hosting. That is the price of not running a central video service — and it is the point: sustainability comes from not hosting everything centrally.

## Partnerships (later)

Later-phase partnership targets, tied to the leagues/tournaments and network-growth part of the vision. No outreach yet and no existing relationships — these are the partnerships to pursue when the product reaches that stage.

- **UTR (Universal Tennis Rating)** — ratings, tournaments, and distribution to players. UTR as it stands is thin — just matches and some tournaments — and OCV is what would make it compelling, by adding the video, scoring, clips, and labeling layer on top. UTR is the distribution and ratings partner whose product OCV would elevate, not a model to copy.
- **USTA** — tournaments, leagues, and rankings/distribution in the US, for the leagues/tournaments stage.
- **Cisco** — infrastructure and sponsorship.

## Business model (likely)

The likely model — not a final decision: a free service supported by ads and bring-your-own hosting, with some premium features, then more marketing and sponsorship revenue as the network grows and companies want to reach the user base.

- **Free core:** the local app and BYO hosting stay free; ads support the hosted service.
- **Premium features:** including the premium OCV hosting tier (see above).
- **Marketing and sponsorships:** as the network grows, companies pay to reach the player base.
- **Store / marketplace (later):** OCV hosts a marketplace where tennis brands sell products to its players, as part of network monetization. No commission rates or vendors specified here — just the shape.

Open question for later: where ads live. The hosted feed/service is where ads would go; the local-only UI stays ad-free.

## Considerations and risks

Things to do right, not to solve now. Each is a named risk with the intended approach.

- **Consent and privacy for the feed (biggest legal and trust risk).** Recording a match captures opponents, bystanders, sometimes kids at a club. Private by default, clear consent before anything goes public, and a takedown path. OCV's edge over SwingVision here: local by default, explicit opt-in sharing, and a real consent step before anything leaves the device — SwingVision only has an "ask before recording" guideline with no technical enforcement.
- **Moderation and leaderboard gaming.** Once points and a leaderboard exist, people will farm them — spam labels, gaming consensus, junk uploads. The consensus system must be resistant to that from the start.
- **Cold start.** The network needs content before it has users, and the models need labels before they're good. Seed explicitly: the April 24 sample match, Call the Point, and a few early creators.
- **Competition.** SwingVision and PlaySight already do AI tennis analysis. Differentiators: open, local-first, and free.
- **Who pays for compute.** BYO hosting covers storage, but transcoding and proxies for the feed still cost money. The premium tier has to cover that, or the free tier bleeds.

## Bring your own storage

This section is **plan / design direction**, not a shipped feature. Nothing here is in the current app or in phase 1 `ocv ui` (which has not shipped yet).

Local storage stays the default. Users who never enable a backend keep today's local-only behaviour. Opt-in only: connecting a cloud backend is a deliberate setting, off until the user turns it on.

### Why

OCV should be able to read and write match files in storage the user already has, without OCV hosting a copy of their footage. OCV will not run a storage service. The user's cloud account is theirs. The app only reads and writes where they point it.

### Interface

Pluggable backends share one storage interface, roughly:

- `list`, `get`, `put`, `delete`
- resumable upload for large objects
- a content hash on stored objects, so the client can detect silent changes
- a documented conflict policy (for example: last-writer-wins with a kept conflict copy, or user prompt). The exact policy will be chosen in the implementation PR and tested.

### Backends

- **Local** (default). Existing on-disk layout under `$OCV_DATA` or an explicit path. No network.
- **S3-compatible** (first cloud increment): Cloudflare R2, Backblaze B2, AWS S3, MinIO. The user supplies the endpoint, bucket, region if needed, and access keys.
- **Google Drive and Dropbox** (next): OAuth with PKCE on desktop and mobile. No client secrets in the repository.
- **iCloud Drive** (with the Mac and iPhone apps): via the macOS/iOS file-system container, not a custom iCloud protocol.

Dependencies must stay MIT-clean (MIT, Apache, BSD, or ISC). No AGPL. Prefer the official SDK for a backend, or plain HTTP, over a heavy unofficial wrapper.

### Credentials

OAuth tokens and user-supplied keys live only on the user's device, in the OS credential store: macOS/iOS Keychain, Windows Credential Manager, libsecret on Linux, Android Keystore. They must not appear in the repository, in plain-text config files, in logs, or on any OCV server (OCV does not run one for this).

### What syncs

When a backend is enabled, **derived outputs** sync by default: points, labels, reports, and highlights. **Original videos** are optional and off until the user chooses to include them. Objects stored this way are **private by default** (the user's bucket or folder, not a public OCV gallery).

### Not a contribution path

Bring-your-own storage is completely separate from training-data contribution. Connecting a backend never sends labels, video, or metadata to OCV or to any dataset.

By default, contributed or corrected labels stay on the user's device, with no upload anywhere. EU users may later optionally opt in to upload their labels (not video) to a Hugging Face dataset, licensed CC BY-NC 4.0. That upload is optional and never a default. It is not live: consent wording is pending, and nothing is created or collected until Antony explicitly approves it. That path does not use the user's Drive, Dropbox, iCloud, or S3 bucket.

### Phasing

Lands after phase 1 `ocv ui`. Suggested order:

1. Local (already the default) plus the common interface and an S3-compatible backend, with credentials in the OS keychain.
2. Google Drive and Dropbox (OAuth + PKCE).
3. iCloud Drive with the Mac and iPhone apps.

## AI architecture

- Provider interface: local default (opt-in), optional user-owned remote key, no vendor hard-wiring, no secrets committed.
- Retrieval and search over the match's own events, labels, and stats; citations include point timestamps.
- Local embeddings for natural-language search.
- Feature flags / settings: assistant, insights, and search can be turned off. Import, analysis, correction, and label export must work with those flags off and with no network.

## Branding and licences

- UI, app names, and bundle display names: **OCV**.
- MIT code, permissive dependencies only. No AGPL, no Ultralytics, no non-commercial runtime dependencies.
- First-party models and published labels stay CC BY-NC 4.0 (PR #159 stays closed, unmerged) — open-core: MIT code, with non-commercial models/data as the proprietary asset.
- No default home-directory data paths. Use `$OCV_DATA` or an explicit argument.
