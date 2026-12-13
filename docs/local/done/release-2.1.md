# Plan: release 2.1

**Created**: 22 November 2026 — **Revised**: 11 December 2026 (scope of the release, fixes, communication repository)
— **Status**: done (11 December 2026), but the tag `V2.1` (by the user) — **Branch**: `release/2.1`, from `integration` (D1) — **Roadmap**:
Version 2.1 — **Origin**: documentation audit before 2.1 (16 November 2026, the file `docs/local/doc_audit_2.1.md`,
deleted once this plan existed)

The audit of 16 November 2026 checked the user documentation before the release 2.1: `mkdocs build --strict`, each
entry of the changelog since 2.0 searched in the user guide, the screenshots made again and compared pixel by pixel
with the committed ones. It ended with seven recommendations. On 11 December 2026 the scope of the release was fixed
(§1): this plan now gathers everything left before the tag `V2.1`, fixes included.

### Already done (not in this plan)

| Item | Done by |
|---|---|
| Recommendation 1 (part): screenshots made with PySide6 6.11.2 on macOS 27, check boxes included | `f9f9d391` (21 November 2026) |
| Recommendation 2: `fmucontainer-architecture-wire.png` made by `tools/screenshots.py`; canvas menu screenshot independent of FMPy (always shows *Simulate (with FMPy)*) | `d2e5abde` |
| Recommendation 4: *Simulate (with FMPy)* and `QT_FONT_DPI` documented | `547e0b20` |
| Recommendation 5: "Key Features" of `docs/index.md`: layered standards, SSP, AI agents, Model-Exchange; FMI 3.0 Model-Exchange checked | `acecfba0` |
| First version of this plan merged with `doc/prepare-release` | PR #119 (`802b6310`) |
| Choice of the ME solver (`me_solver`), merged before the branch `release/2.1` | PR #125 (`d92ddae3`) |
| Check boxes of the tables drawn with images (may close O1, to be checked) | `00d12df9` |
| FMI-LS-BUS documented as supported "up to 1.3.0-rc.1, a release candidate" | `docs/user-guide/fmucontainer/ls-bus.md:8` |

---

## 1. Scope of the release (decided on 11 December 2026, user)

- **In 2.1**: the fixes F1 to F3 (§2), PySide6 6.12.0 clarified (O1), the open items of the documentation (O2 to O5).
- **FMI-LS-BUS**: 2.1 is released with the support of `v1.3.0-rc.1` (the final 1.3.0 is not out: last tag
  `v1.3.0-rc.1`, 4 November 2026), as the documentation says; the alignment on the final release goes to 2.2.
- **Moved to 2.2** (`ROADMAP.md`): FMI-LS-BUS 1.3.0 final, SSP transformations, Audit, GUI Model-View layer, units of
  the ports of the container (and in the FMU Editor), `-compile-sources` (plan `compile_sources_headers.md`), edition
  of the exposed name of a port in the GUI, name of the container read from an SSP, LS-XCP in the Container Builder,
  LS-XCP runtime test with a real XCP service.
- **Dropped**: creation of architecture wires in the Container Builder (the functional links belong to another tool).
- **Communication material** (carousels, LinkedIn post, newsletter, release notes): kept in a new private repository
  `fmu_manipulation_communication`, out of the toolbox; `tools/make_carousel.py` stays in the toolbox (it also makes
  the WebP slides of `docs/whats-new.md`).

---

## 2. Open items

### F1 — AI Assistant (GUI flavour): `add_fmu` piles the nodes up at (0, 0)

`gui/fmucontainer/mcp_bridge.py:290` (`_add_fmu_impl`) calls `self._scene.add_node(fmu_path)` without position:
`GraphScene.add_node(fmu_path, x=0, y=0, name=None)` (`gui/fmucontainer/graph/scene.py:59`). After three `add_fmu`,
the nodes are piled up and their wires hidden until the user moves them (capsule 51 of fmu_manipulation_demo).

### F2 — Agent skills: confirmation before acting

`plugins/fmutool/skills/fmu-edit/SKILL.md:11` ("confirm the change with the user before applying it") and
`fmu-container/SKILL.md:11, 82` ("confirm the output path with the user before building"). Claude Code (Opus 5.5)
applied `rename_ports` and `save_as_fmu` at once when the request named the output file ("Make a copy of ABS.fmu,
ABS-renamed.fmu, whose…", "…into a container demo-vehicle.fmu…"), in English and in French (capsule 52).

### F3 — Remoting: error message and documentation of the Windows binaries

On a development install (macOS), `resources/win32/` is empty and `resources/win64/` only holds `container.dll`: no
`client_sm.dll` / `server_sm.exe` (the package 2.0 of PyPI has them). **Add Win32/Win64 remoting** fails with
`Cannot add the remoting client: '<path>' is missing.` (`remoting.py:68`), which does not say where these binaries
come from. The operation only copies files and could run on any OS, while the help of `-add-remoting-win32/64` and
`-add-frontend-win32/64` reads "this option is windows specific" (`help.py:46-58`).
`resources/darwin64/client_sm.dylib` and `server_sm` are built but used by no operation.

### O1 — PySide6 6.12.0 on macOS 27: no check boxes (recommendation 1)

With **PySide6 6.12.0** on macOS 27.2, the native `macos` style draws no check indicator in the item views: the
checkable cells of the Container Details panel (`mt`, `auto_link`...), of the FMU Details panel (exposed ports), of
the Configuration panel and of the Link Assistant come out empty in the screenshots. Reproduced on a plain
`QTableView` without the stylesheet of the toolbox, off screen and on screen (`grab()` and `QScreen.grabWindow`).
With PySide6 **6.9.0 and 6.11.2** on the same machine, the check boxes are drawn, off screen too
(`~/Devel/venv3.14`, PySide6 6.11.2, is the environment used for the screenshots).

Since then, `00d12df9` ("gui: draw the check boxes of the tables with images") draws the check boxes of the tables
with images: it may make the GUI independent of the native style, to be checked with 6.12.0 (step 4).
`pyproject.toml:58` and `:62` ask for `PySide6 >= 6.8.0`, with no exclusion. `docs/help/contributing.md` (section
*Screenshots of the documentation*) does not mention the version of PySide6.

### O2 — Documentation of what was merged after the audit

The audit covered the changelog up to 16 November 2026. Merged since then, among others: log consistency, Simulink
export, native output of `datalog2pcap` (PR #123), names of the exposed ports (PR #124), `me_solver` (PR #125), the
FMI trace of the container. Their documentation has not been audited; the screenshots were all made again on
`376ab39b` (11 December 2026).

### O3 — Minimum version of the toolbox for the skills: `2.1a1` → `2.1` (recommendation 6)

Once 2.1 is released. The occurrences of `2.1a1` (22 November 2026, still there on 11 December 2026):

| File | Occurrences |
|---|---|
| `plugins/fmutool/skills/{fmu-inspect,fmu-edit,fmu-container}/SKILL.md` | `compatibility` field (line 3), `pip install` commands and *Too old?* paragraph (lines 23-33), in each skill |
| `plugins/fmutool/.claude-plugin/plugin.json` | `"version": "2.1.0-a1"` |
| `docs/user-guide/agent-skills.md` | lines 26, 29, 30, 60 |
| `docs/examples/agent-skills-walkthrough.md` | lines 30, 253 |
| `README.md` | line 77 |
| `tests/unit/test_agent_skills.py` | `MIN_TOOLBOX_VERSION = "2.1a1"` (line 202) |

`tests/unit/test_agent_skills.py` checks these occurrences against `MIN_TOOLBOX_VERSION`.
`test_the_plugin_version_follows_the_toolbox_it_needs` expects a pre-release (`([\d.]+)(\w+)`): with `"2.1"` it no
longer matches and must accept a final release (`2.1.0`). Not to change: `CONTRIBUTING.md`,
`docs/help/contributing.md`, `tools/check_release_tag.py`, `tests/unit/test_release_tag.py` (examples of tags), the
`CHANGELOG.md` and the plans in `docs/local/done/`.

### O4 — Launcher screenshot (recommendation 3)

`docs/gui-launcher.png` shows the version of the toolbox that made it (a development version, made again on
`376ab39b`). It must show `2.1`. The tag `V2.1` does not exist yet (last tag: `V2.1a2`, 22 November 2026, 41
commits behind `integration` on 11 December 2026).

### O5 — Communication material and LinkedIn PDF (recommendation 7)

`tmp/` (ignored by git) holds the communication material: `tmp/release-2.0/` (release notes 2.0 and betas, `dist/`
of 2.0b1, images), `tmp/release-2.1/` (`carousel/` with every slide and its PDF, `linkedin-post.md`,
`modelica-newsletter.md`, `RELEASE-2.1.md`), `tmp/linkedin/` and `tmp/full/` (carousels of 2.0). It moves to the new
private repository `fmu_manipulation_communication` (§1). The short selection of the LinkedIn post
(`python tools/make_carousel.py --linkedin --out …`, needs `pip install segno`) has not been made for 2.1.

### O6 — Changelog and tag

`CHANGELOG.md` starts with *Upstream* ("Not released yet. Changes since 2.0"): to be named after 2.1, with its date.
FMI-LS-BUS is to be said supported up to `v1.3.0-rc.1` in the changelog and in `docs/whats-new.md` as in
`ls-bus.md`.

---

## 3. Decisions

Taken on 11 December 2026 (user):

- **D1 — Branch**: `release/2.1`, from `integration` (after the merge of PR #125).
- **D2 — PySide6 6.12.0**: to be clarified in this release (O1); the exclusion depends on the check of step 4.
- **D12 — Scope**: §1.
- **D13 — Communication material**: new private repository `fmu_manipulation_communication` (GitHub, kept private by
  the user); `tmp/release-2.0`, `tmp/release-2.1`, `tmp/linkedin` and `tmp/full` move into it; the other folders of
  `tmp/` stay. `tools/make_carousel.py` stays in the toolbox.

Taken on 11 December 2026 (user), second round:

- **D3 — PySide6 in `contributing.md`**: the section *Screenshots of the documentation* gives the version of PySide6
  that makes the screenshots (6.11.2, or 6.12.0 if step 4 shows that it draws the check boxes) and says that each
  image is checked for its check boxes before it is committed.
- **D4 — Documentation merged after the audit**: audited in this plan (step 6); the screenshots are made again after
  the fixes F1 to F3, only the changed ones committed.
- **D5 — Minimum version of the skills**: `2.1` committed just before the tag `V2.1` (the requirement names a version
  not yet on PyPI for the short time between the tag and the publication).
- **D6 — Launcher screenshot**: `tools/screenshots.py` gets an option forcing the displayed version (e.g.
  `--version 2.1`); the image is committed before the tag.
- **D7 — LinkedIn**: the short selection is made (`make_carousel.py --linkedin`) into
  `fmu_manipulation_communication/release-2.1/linkedin/`, committed there.
- **D8 — `add_fmu`**: the new node is placed right of the right-most node (its right edge plus a gap), at the top
  of the nodes; `(0, 0)` for the first one. No change of the MCP API.
- **D9 — Confirmation in the skills**: a request that names the output file is **not** a confirmation. `fmu-edit`
  and `fmu-container` always show the change (the mapping, the assembly and the output path) and wait for an
  explicit yes before `rename_ports`, `remove_ports`, `save_as_fmu`...
- **D10 — Remoting binaries**: the error message and `remoting.md` give both sources of `client_sm.dll` /
  `server_sm.exe`: built on Windows (CMake presets of `remoting/`) or a released package of the toolbox (PyPI). The
  help of `-add-remoting-*` / `-add-frontend-*` is kept as it is; the darwin64 binaries are left as they are.
- **D11 — Pre-release**: `V2.1rc1` once F1 to F3, O1 and the documentation audit are done; `V2.1` after a short
  check of the package.

Still to be asked when step 4 has run: if PySide6 6.12.0 is excluded, for macOS only (environment marker) or
everywhere.

---

## 4. Steps

Each step ends with the tests of the project passing (`pytest`) and `mkdocs build --strict` without warning, and a
prepared commit message.

### Step 1 — Communication repository (O5, D13) — no commit in the toolbox

*Done (11 December 2026): `~/Devel/fmu_manipulation_communication`, local commit `d75ea75`, 11 MB; GitHub
repository and push by the user.*

- `~/Devel/fmu_manipulation_communication`: `git init` (branch `main`), `README.md` (purpose, layout, how the
  carousels are made with `tools/make_carousel.py` of the toolbox), `.gitignore` (`.DS_Store`).
- Move `tmp/release-2.0` and `tmp/release-2.1`; `tmp/linkedin` → `release-2.0/linkedin`, `tmp/full` →
  `release-2.0/carousel` (the carousels of 2.0, as `release-2.1/carousel`).
- One local commit in the new repository. The user creates the private repository on GitHub and pushes.

### Step 2 — F1: place the nodes added by `add_fmu` (D8)

*Done (11 December 2026): `NodeGraphScene.free_position()`, used by `add_fmu`; test `test_added_fmus_do_not_pile_up`.*

- `mcp_bridge.py` (`_add_fmu_impl`): position right of the right-most node of the scene (D8), given to
  `add_node(fmu_path, x, y)`.
- Test (`tests/gui`): three `add_fmu` give three nodes at three different, non-overlapping places.

Commit message: `AI Assistant: add_fmu places the new node at a free spot of the canvas`

### Step 3 — F2: confirmation in the skills (D9)

*Done (11 December 2026) but the check by hand: `fmu-edit` and `fmu-container` wait for an explicit yes, even when the output is named; `test_agent_skills.py` passes; the zips are not committed.*

- `fmu-edit/SKILL.md` and `fmu-container/SKILL.md`: "even when the request names the output file, show the change
  and wait for an explicit yes" (D9); `tests/unit/test_agent_skills.py` if it checks
  their text; `tools/build_skill_zips.py` run again if the zips are committed.
- Check by hand with Claude Code, both requests of capsule 52, in English and in French.

Commit message: `Agent skills: confirmation before applying a change, even when the output is named`

### Step 4 — O1: PySide6 6.12.0 (D2, D3)

*Result (11 December 2026), off screen, macOS 27, PySide6 6.12.0 (fresh venv) against the committed screenshots
(6.11.2, `376ab39b`): every screenshot of `tools/screenshots.py` made again. The check boxes are drawn in every
item view, checked and unchecked: `fmucontainer-container-details.png` (`mt`, `auto_link`...) and
`fmucontainer-configuration.png` are identical to the pixel; the Link Assistant shows the same check boxes; the 14
other differences are rendering details (antialiasing of the text, length of a scroll bar handle). `00d12df9`
(check boxes of the tables drawn with images) makes the GUI independent of the native style. The 220 tests of
`tests/gui` pass with 6.12.0. No exclusion in `pyproject.toml`. Left to the user: a look on screen with 6.12.0.*

- Run the GUIs on screen with PySide6 6.12.0 on macOS 27 (FMU Container Builder: Container Details, FMU Details,
  Configuration, Link Assistant; fmutool; FMU Editor): check boxes drawn or not, after `00d12df9`. Record the result
  here.
- If they are not drawn: exclude 6.12.0 in `pyproject.toml` (both places), for macOS only or not (to be asked then).
- Screenshots with 6.12.0 compared with those of 6.11.2.

Commit message: `PySide6 6.12.0: check boxes checked on macOS 27` (or `PySide6 6.12.0 excluded: …`)

### Step 5 — F3: remoting binaries (D10)

*Done (11 December 2026): the message names the missing binary and the CMake preset of its bitness, or a released package; `remoting.md` (*Limitation*) says where the binaries come from; tests of the client and of the server; full suite run from `tests/` (as the CI): 3022 passed, 3 skipped; `mkdocs build --strict` clean.*

- `remoting.py:68`: the error message gives both sources of the binary (D10). `help.py` unchanged.
- `docs/user-guide/fmutool/remoting.md`: where the Windows binaries come from.
- Test of the message (FMU with `win32` binaries, `resources/win64` without `client_sm.dll`, through `monkeypatch`).

Commit message: `remoting: say where the Windows binaries come from when one is missing`

### Step 6 — Documentation merged after the audit (O2, D4)

*Done (11 December 2026). The 34 entries added to `CHANGELOG.md` since 16 November 2026 (`dc50e3f4`) are all
documented in the user guide (`me_solver`, Simulink export, FMI trace and `fmi*SetDebugLogging`,
`fixedInternalStepSize`, termination by an embedded FMU, `describe_port`, `datalog2pcap` native output and `-lsbus`,
time-based clocks); the old messages only remain in the table of `developer/logging.md`. Gaps in
`docs/whats-new.md`, filled: Simulink export, `me_solver`, FMI trace, convention of the messages. Screenshots made
again with PySide6 6.11.2 (`~/Devel/venv3.14`): identical to those of 6.12.0 but `fmutool-gui.png` (development
version in its welcome text); 14 differ from `376ab39b` by rendering details only (antialiasing, scroll bar
handles), none by its content: none committed. `mkdocs build --strict` clean.*

- Each entry of `CHANGELOG.md` added since 16 November 2026 searched in the user guide; gaps fixed.
- `tools/screenshots.py` run again (PySide6 according to step 4), the images compared with the committed ones, each
  checked for its check boxes; only the changed ones committed.

Commit message: `Doc: features merged after the audit of 16 November 2026; screenshots made again`

### Step 7 — Pre-release `V2.1rc1` (D11)

- Tag `V2.1rc1` by the user, checked by `python tools/check_release_tag.py V2.1rc1` on the tag checked out
  (`--no-scm`: the name only); the release workflow checks it again and publishes on PyPI (not TestPyPI); the
  package checked with `pip install --pre "fmu-manipulation-toolbox==2.1rc1"`.

*In progress (11 December 2026): `V2.1rc1` tagged by the user on `8826b1eb` (merge of `release/2.1` into
`integration`), release workflow running.*
- Fixes found on the rc: one commit each, before step 8.

### Step 8 — Minimum version 2.1 (O3, D5)

*Done (11 December 2026): every occurrence of the table of O3; `plugin.json` `2.1.0`; the plugin version test accepts a final release; `test_agent_skills.py` and `test_release_tag.py` pass.*

- `MIN_TOOLBOX_VERSION = "2.1"`; `test_the_plugin_version_follows_the_toolbox_it_needs` accepts a final release.
- Every occurrence of the table of O3; `plugin.json`: `"version": "2.1.0"`.

Commit message: `Agent skills: they need fmu-manipulation-toolbox 2.1`

### Step 9 — Launcher screenshot (O4, D6)

*Done (11 December 2026): `tools/screenshots.py --launcher-version 2.1 launcher`; only the line of the version changed in `docs/gui-launcher.png`.*

- `tools/screenshots.py`: option forcing the displayed version (D6), used for `docs/gui-launcher.png` only; the
  image checked (version `2.1`, nothing else changed).

Commit message: `Screenshot of the launcher with version 2.1`

### Step 10 — LinkedIn PDF (O5, D7) — no commit in the toolbox

*Done (11 December 2026): 7 slides and their PDF in `release-2.1/linkedin/`, commit `23c5688` of `fmu_manipulation_communication`. No slide for the Simulink export (alpha), decided by the user.*

- `python tools/make_carousel.py --linkedin --out ~/Devel/fmu_manipulation_communication/release-2.1/linkedin`
  (needs `pip install segno`); committed there.

### Step 11 — User documentation, changelog

*Done (11 December 2026): `CHANGELOG.md` *Upstream* → *Version 2.1* (no date, as 2.0, decided by the user), F1 to F3, the skills need 2.1; FMI-LS-BUS `v1.3.0-rc.1` was already in the changelog and in `whats-new.md`; `contributing.md` (D3, `--launcher-version`); walkthrough (D9); roadmap ticked; no version of PySide6 excluded, `installation.md` unchanged. `mkdocs build --strict` clean; 3022 tests passed, 3 skipped.*

- `CHANGELOG.md`: *Upstream* → *Version 2.1* with its date; F1 to F3 and the PySide6 result of step 4; FMI-LS-BUS
  up to `v1.3.0-rc.1` (O6).
- `docs/whats-new.md`: FMI-LS-BUS up to `v1.3.0-rc.1` (O6); `docs/installation.md` if a version of PySide6 is
  excluded.
- `docs/help/contributing.md`, section *Screenshots of the documentation*: according to D3.
- `docs/examples/agent-skills-walkthrough.md:277` (*Expect confirmations*): the confirmation is asked even when
  the request names the output file (D9).
- `docs/local/ROADMAP.md`: tick the items of Version 2.1.
- Then move this plan to `docs/local/done`. The tag `V2.1` is made by the user.

Commit message: `Doc: release 2.1`
