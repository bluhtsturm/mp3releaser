# mp3releaser — a Linux reimplementation

A reimplementation of the Windows tool *MP3 Releaser 3.9* (Delphi/VCL, 2003)
in Python. It is neither a port nor a decompilation: the functionality has
been reconstructed from the bundled documentation (`mp3r_tags.nfo`,
`skl_making_guide.nfo`), the configuration files and observable behaviour.

The feature set of the original is covered, plus four user interfaces in
three delivery forms: command line, bundled application (AppImage) and a web
interface in a container.

*Deutsche Fassung: [README.md](README.md)*

> **Language note.** The program itself speaks German — messages, window
> labels and report texts. Command names, options and configuration keys are
> English-like and are shown unchanged below. Where this README quotes program
> output, it is quoted verbatim (in German), with an explanation next to it.

## Download

The ready-made AppImage is available under
[**Releases**](https://github.com/bluhtsturm/mp3releaser/releases/latest) — a single file, no installation, no Python. Next to it
is `SHA256SUMS` with the checksum. Using 0.28.1 as an example:

```bash
chmod +x mp3releaser-0.28.1-x86_64.AppImage
./mp3releaser-0.28.1-x86_64.AppImage              # graphical interface
./mp3releaser-0.28.1-x86_64.AppImage --help       # command line
sha256sum -c SHA256SUMS                           # verify the checksum
```

Requirements: Linux x86_64 with glibc 2.38 or newer (Ubuntu 24.04,
Linux Mint 22, Debian 13, Fedora 40 and later, Arch). The graphical interface
uses the system's GTK 4 and GLib; the command line works without them. Before
every release the interface is started on Debian 13, Debian testing, Fedora
and Arch. Without FUSE, start it with `--appimage-extract-and-run`.

## Quick start

```bash
# command line
python3 -m releaser release /path/to/release --group GRP     # everything in one step
python3 -m releaser wizard /path/to/release templates/standard.skl
python3 -m releaser build  /path/to/release template.skl --tag --rename --group GRP
python3 -m releaser verify /path/to/release/xyz.sfv
python3 -m releaser fields /path/to/release template.skl      # inspect fields
python3 -m releaser dupe   /path/to/release --against ~/releases

# user interfaces
python3 -m releaser gui --mounts "incoming:/data/in"          # GTK 4
RELEASER_MOUNTS=incoming:/data/in python3 -m releaser web     # web interface
docker compose up                                             # the same, in a container

# delivery and comparison
./packaging/build.sh                                          # bundle + AppImage
python3 -m releaser metrics --compare cli.json appimage.json container.json

python3 -m pytest tests -q          # 1210 tests
```

The core depends on `mutagen` only. The NFO part works without it; the user
interfaces additionally need GTK 4 or FastAPI respectively.

## Architecture

```
releaser/
  model.py        Release / Disc / Track — plain data classes, no I/O
  text.py         CP437 I/O, letter case, ASCII conversion, formats
  tags.py         tag registry: name, scope, alignment, resolver
  skl.py          parser (field detection) and renderer (blocks, replication)
  nfoview.py      .nfo on a fixed grid: block and box characters as surfaces
  checksums.py    CRC32 over the whole file and over the audio data only
  sfv.py          write, read and verify SFV
  playlist.py     one M3U per disc plus the super M3U
  naming.py       name patterns, rule chain, rename plan
  tagwriter.py    write tags, likewise as a plan
  tagstate.py     save and restore tags exactly as they are in the file
  companions.py   find and clean up .nfo/.sfv/.m3u and cover images
  cue.py          read CUE sheets
  genres.py       ID3v1 genre list and mapping
  lyrics3.py      write and remove Lyrics3v2
  dupecheck.py    compare release names with known ones
  config.py       TOML configuration
  checks.py       check templates and finished releases
  provenance.py   where a value came from
  undo.py         undo tags, renames, created files, moves
  output.py       move the finished release into the output folder
  fields.py       field catalogue: usage, width, origin
  browse.py       file browser — local, or restricted to mounted folders
  service.py      workflows without output — shared basis of all interfaces
  uistate.py      window logic without a window — state and actions
  runtime.py      detect and measure the delivery form
  audio/
    base.py       AudioInfo + dispatch by file extension
    bitreader.py  MSB-first bit reader
    mp3.py        MP3 via mutagen
    flac.py       FLAC, compression ratio from STREAMINFO
    vorbis.py     Ogg Vorbis, Opus, Musepack
    mp4.py        MP4 container: AAC, ALAC, EC-3
    eac3.py       EC-3 bitstream parser + dec3 box
    scan.py       directory → Release
  frontends/
    cli.py        command line
    wizard.py     guided mode
    gtkui.py      desktop application (GTK 4)
    web/          web interface (FastAPI) — mounted folders only
```

The separation is deliberate: `skl.py` knows neither mutagen nor the file
system, so the renderer can be tested completely without audio files. One test
blocks the mutagen import and still produces an NFO, names and an M3U.

New tags **only** need an entry in `tags.py::_DEFS` — parser and renderer stay
untouched.

## The SKL engine

A tag occupies not only its own characters but also the spaces next to it.
That span is the *field*. Values are truncated and padded to the field width so
that ASCII frames stay in their column.

| Alignment | Notation | Field | Example |
|---|---|---|---|
| left | `#Artist` | tag + following spaces | `#Artist    ` → `Nirvana    ` |
| centred | `#Release` | like left, value centred | `  Nirvana - …  ` |
| right | `Size#` | *preceding* spaces + tag | `      Size# MB` → `   26.5 MB` |

**Longest match is mandatory.** Without sorting by literal length,
`#Releasenc` would be read as `#Release` + `nc`, and `#10Hz` as text + `#Hz`.

**Line replication.** A line with track tags (`#N`, `#Trk`, `#Ptit`) is
repeated for every track. If the *following* line contains `#Trk` without
`#N`/`#Ptit`, it serves as a continuation line for

* wrapped track titles,
* disc header lines in multi-disc releases,
* the blank line below them.

The same pattern applies to `#Rnotes` and `#Gnews`. Text that wraps is broken
at the width of the continuation line, not the main line — otherwise a
narrower continuation field would silently cut off the rest.

**Introspection.** `Template.field_widths()` and `Template.tag_names()` return
exactly what the original needed for its GUI: field widths to size the input
fields, and the set of unused tags to grey them out.

### Verification against the original template

`generic.skl` from the original distribution parses cleanly: 43 tags
detected, all 63 frame lines keep their width of 83 characters, multi-disc
headers, title wrapping and right-aligned total fields behave as documented.

The original template itself does not belong in the repository — its ASCII
art is protected by copyright (MorGoTH, 2000). `templates/example.skl` is a
separate, neutral test template.

## Assumptions made

The original's documentation is vague in three places. Current behaviour:

1. **`#hhh…` vs. `#hhL…`** — `hhh` ("filled with spaces") is interpreted as
   right-aligned, `hhL` as left-aligned. Not yet verified against real
   reference NFOs.
2. **"cuts the useless spaces at the left side"** — implemented as trimming
   line ends (`trim_trailing=True`). An optional `dedent=True` additionally
   removes common indentation; it is off by default because it would destroy
   ASCII art.
3. **Notes block without a continuation line** — the main line is then
   repeated for every note line. This is documented for the track list, but
   not for notes.

These three points can be settled by diffing against reference NFOs produced
under Wine — a clean verification step for future work.

## Audio layer

Common interface: every reader returns an `AudioInfo`, and `scan.py` builds
the `Release` from them. A file that cannot be read — truncated, damaged, no
permission — is skipped and reported as a warning instead of aborting the
whole scan (`--strict` aborts on purpose).

| Format | Source | Particularity |
|---|---|---|
| MP3 | mutagen (`ID3`, `MPEGInfo`) | VBR/ABR status, channel mode in scene spelling, encoder from LAME/Xing |
| FLAC | mutagen (`FLAC`, Vorbis) | compression ratio for `#FlacC` from STREAMINFO vs. file size, encoder from the vendor string (`FLAC 1.4.3`) |
| Ogg Vorbis | mutagen | tag mapping shared with FLAC |
| Opus | mutagen | bitrate estimated from file size (Opus reports none) |
| Musepack | mutagen | APEv2 tags — only tested on a synthetic file header, ffmpeg cannot create MPC |
| AAC (`.m4a`) | mutagen | profile from the codec identifier, VBR from `stsz` |
| ALAC (`.m4a`) | mutagen | lossless, therefore never VBR |
| EAC3 (`.ec3`) | own bitstream parser | no tag container — see below |
| EAC3 (MP4) | mutagen + `dec3` box | tags from iTunes atoms, technical data from `EC3SpecificBox` |

### AAC in the MP4 container

mutagen provides `codec` and `codec_description`. The profile is derived from
them: `mp4a.40.2` is AAC-LC, `.5` HE-AAC, `.29` HE-AACv2. "AAC" is enough for
`#Format`; the profile goes into the encoder field.

**VBR** is the interesting part: MP4 has no VBR flag. The `stsz` box, however,
contains the size of every single sample. If the `sample_size` field is
non-zero, all samples have the same size; otherwise a table follows whose
spread can be evaluated. If the coefficient of variation exceeds 10 %, the
stream is considered variable.

This is explicitly a **heuristic** — because of the bit reservoir, AAC
fluctuates slightly even at a constant target bitrate, hence no stricter
threshold. If there are too few samples to tell, the result is a warning
rather than a claim. The `stsz` box is located via the container path
`moov/trak/mdia/minf/stbl`, not by searching for bytes.

### EC-3: why a parser of its own

mutagen does not cover Dolby Digital Plus. Raw streams have neither tags nor a
header containing the duration — everything has to come from the sync frames:
`strmtyp`, `frmsiz`, `fscod`, `numblkscod`, `acmod`, `lfeon`, `bsid`.

To get to `addbsi` (where the JOC flag lives), the entire BSI header has to be
traversed, including the optional mixing and info metadata. The conditions
there follow FFmpeg's `eac3_parser`, which is more precise than the prose of
the specification in two places (`dmixmod` and `paninfo` depend on `acmod`
thresholds that read differently in the running text).

The expensive traversal only covers the first frames; every further frame is
counted from its first bytes alone. Duration and bitrate therefore stay
correct for long files as well.

If this traversal fails, the core fields remain valid and `atmos` becomes
`None` — **unknown, not no**. The distinction matters: a false "no Atmos" is
worse than an honest "don't know".

**Consequence for the data model:** `AudioInfo.tagless` marks formats that
cannot carry tags at all. Titles then come from the file name, and the scanner
emits a warning — instead of silently guessing.

### Verification

The EC-3 parser was tested against real bitstreams created with ffmpeg (mono,
stereo, 5.1, 44.1 kHz, EC-3 in MP4, ten-minute streams). Sample rate, channel
count, bitrate and duration match `ffprobe` exactly, and the deep BSI
traversal runs through to `addbsi` for all of them.

ffmpeg's EC-3 encoder cannot produce the JOC path. It is therefore tested with
synthetically built sync frames and `dec3` boxes (`BitWriter` in
`tests/test_audio.py`). It has **not yet** been verified against a real Atmos
sample — that remains open.

## SFV and the two CRC values

An SFV contains the CRC32 of the **complete file**. That has an unpleasant
property: retagging changes the file and thus the checksum, although the
audio data is untouched. The SFV then reports an error that isn't one.

`checksums.py` therefore also computes an **audio CRC** over the payload only
— without ID3v2 at the start, without ID3v1/APEv2/Lyrics3v2 at the end,
without FLAC metadata blocks and without a WAV envelope, if there is one. This
corresponds to the original's option "check for stuff in front of the mp3
(WAV envelope, ID3v2 ...)", which it called "mp3-crc".

With `--audio-crc` these values end up in the SFV as comment lines:

```
; audio-crc 56356AA4 01-artist-track_1.mp3
01-artist-track_1.mp3 44A37193
```

Other checkers skip comment lines; `verify` uses them. Its output (German)
reads "1 ok, 1 only retagged, 1 broken" and names the files:

```
1 ok, 1 nur umgetaggt, 1 fehlerhaft
  ~ 01-artist-track_1.mp3 (Audiodaten unverändert)
  x 02-artist-track_2.mp3: erwartet 9E1F98FA, gefunden F7FADEB3
```

Without a recorded audio CRC this distinction is impossible — every deviation
then counts as an error. That is deliberate: guessing would be worse.

**Only what was checked can pass.** An empty SFV, or one with a truncated line,
no longer passes since 0.28.8; `verify` names the line. Before, it ended with
"0 ok" and success. For fragmented `.m4a` files (one data block per section) all
blocks count towards the audio CRC — before, only the first did, and a file
damaged behind it was reported as "only retagged".

**One SFV per directory.** For multi-disc releases this automatically yields
one per disc, with bare file names. Checkers expect the SFV next to the files
it describes. `--sfv-include log pdf` adds further extensions. If several
discs share one directory, the single SFV covers them all and carries no disc
number.

**Encoding.** CP437, like the NFO. If CP437 lacks a character of a file name
(`東京.mp3`, decomposed umlauts from macOS), the file becomes UTF-8 — otherwise
it would name a file that does not exist. `verify` reads both. The same goes
for the M3U.

## M3U

Extended format with `#EXTINF:<seconds>,<artist> - <title>` — on compilations
and splits with the artist of the track. One playlist per
disc with bare file names, plus — for multi-disc releases — the **super M3U**
in the root directory with paths relative to it (`CD1/01-....mp3`). For a
single disc the super M3U is omitted; it would just be a duplicate.

Forward slashes are the default — on Linux no player finds a file behind
`CD1\01-….mp3`. The original wrote backslashes because it ran on Windows;
`--m3u-windows-paths` (in the configuration: `m3u_windows_paths = true`)
restores that.

## Testing approach

Checksums are tested against a **separate, bit-by-bit CRC32 implementation**
in the test, not against `zlib` — otherwise the library would be competing
against itself. Tag detection is tested with synthetically built files for
every combination of ID3v2/ID3v1/APEv2/Lyrics3v2.

One test makes the core behaviour explicit: retag a file, then check that the
file CRC has changed and the audio CRC has not.

## Naming scheme

The original handled renaming through some forty check boxes. Behind them,
however, there are only two concepts.

**First, a pattern** — in the same tag language as the SKL templates, only
without the column logic:

```
--dir-pattern  "#Artist-#Album-#Source-#Year-#Grp"
--file-pattern "#N-#Artist-#Trk"
```

One vocabulary for NFO *and* file names instead of two parallel systems. Five
tags are added that only make sense for naming (`#Cd`, `#Cd2`, `#Grp`,
`#Ext`, `#Fmt`); they live in a separate table so that `inspect` keeps
showing real SKL tags only.

**Second, a rule chain** — every rule is a pure function `str -> str` with a
name. The configuration is a readable list instead of Boolean flags:

```
--pipeline inch transliterate alnum forbidden spaces collapse trim
```

| Rule | Effect |
|---|---|
| `inch` | `12" Mix` → `12INCH Mix` |
| `transliterate` | `Die Ärzte` → `Die Aerzte` |
| `strip_diacritics` | remove accents, without `ä`→`ae` |
| `forbidden` | drop characters not allowed in the file system |
| `spaces` | spaces → configurable character |
| `collapse` | `a__-_b` → `a_b` |
| `alnum` | letters, digits and separators only — `Title, with comma` → `title_with_comma` |
| `trim` | drop leading/trailing separators |

The rest are scopes: directory, file name, tag and NFO each have their own
letter case but share the chain. This replaces the original's four separate
"charcase" blocks.

**Third, the name by hand.** A rule chain does not get every case right:
`collapse` turns "Los Marañones I - Nattern Narren" into
`los_maranones_i-nattern_narren`, although `_-_` was meant. The "Namen"
(names) tab therefore shows every file name in its own input field —
pre-filled with the name from the pattern, and overwritable. A name typed by
hand is taken literally: no rule chain, no letter case. Only what would not
make a valid file name is dropped (forbidden characters, dots at the edges),
spaces become the configured separator, and an extension typed along is not
doubled. Leaving the field empty or pressing `↺` goes back to the pattern;
typing exactly the pattern's name also stays with the pattern and so follows
later changes to it. Collisions between names typed by hand are reported in
the preview like any other.

**The group appears in the directory name exactly as typed.** "GrP" does
not become "grp" or "GRP": the directory's letter case applies to everything
before the group name, not to it. Only characters a folder name may not
contain are dropped, spaces become the separator. This applies to the
directory only — the files inside it, companion files included, follow the
files' letter case entirely. A directory name set by hand also keeps the
group as written in the field.

**`#Source` has a field of its own.** The source in the NFO ("CDDA, WEB,
Vinyl") and the source in the directory name are two fields: "Quelle" for the
template and "Quelle (Name)" for directory and file names. Before, it was one
field that appeared in both groups of the form — changing it in one group
changed it in the other as well.

### Plan instead of immediate execution

`plan_rename()` touches nothing; it returns a list of operations plus warnings
and collisions. `rename` shows this preview by default; only `--apply`
executes it. That makes the riskiest operation of the program checkable before
it happens.

Collisions are detected in two forms: two tracks that map to the same name,
and targets that already exist on disk. The latter do not count as a
collision if they are themselves a source in the plan — they are about to
move out of the way. Nor does a pure change of letter case on a file system
that does not distinguish case (FAT/exFAT, SMB): there, `track.mp3` "exists"
when `Track.mp3` is being renamed, but it is the same file.

### Three pitfalls uncovered by tests

**Cycles.** If two files swap names, naive renaming would overwrite one of
them. Execution therefore runs in two stages via temporary names. When the
paths in the model are updated, only one mapping may apply *within* a stage
— otherwise the second match turns the file back to its original name.

**Rollback.** If a rename fails half-way, all renames already performed are
reverted. Without that, a half-renamed release would be left behind, including
temporary names that block the next attempt. The temporary names carry a
random token so that leftovers do not interfere. Since 0.28.8 the way back also
goes through temporary names, for the rollback as well as for `undo`: if two
files had swapped names, renaming them straight back overwrote one of them.
Both directions now share one function (`rename_stages`).

**Links.** If `folder.jpg` is only a link to `cover.jpg`, it has to know the new
name of the cover. Since 0.28.10 links inside the release follow along when they
point to something in it, and `undo` restores them. Before, they pointed nowhere
afterwards, and `undo` took them for missing and refused. For links holding a
full path this works since 0.28.11 no matter how the folder was given.

**The "intro" rule.** The original prefixed files named `intro` with the
artist to avoid duplicate names. If the pattern already contains `#Artist`,
that would be a duplication (`01-artist-artist-intro`) — the rule then does
not apply.

## Writing tags

Same design as renaming: `plan_tags()` reads the existing tags, computes the
target values and returns a list of field changes without touching a file.
Only `apply_tags()` writes.

```
  CD1/01-x.m4a
      title        roher titel 11  ->  Roher Titel 11
      album        -               ->  Das Album (WEB)
      tracknumber  -               ->  1/2
```

The target values come from the `Release` model, not from the files. Writing
is thus the reverse of scanning: whatever the scanner merged and corrected
goes back into the files.

A normalised set of field names (`title`, `artist`, `album`, `tracknumber`
…) is mapped per format — ID3v2 frames, Vorbis comments, iTunes atoms. Vorbis
separates number and total into fields of their own, MP4 uses tuples; the
respective writer takes care of that.

"Remove existing tags" (`--strip-tags`) removes them completely — ID3v2,
ID3v1, APEv2 and Lyrics3v2 — also on files that had no tag at all. The preview
lists under "übrige" what disappears apart from the target fields.

**The extra tag blocks are part of the plan too** (`ID3v1`, `APEv2`, `Lyrics3`):
whether one is created, brought in line or removed. Up to 0.28.7 the preview
only showed fields. If those were already right, "Release erstellen" skipped a
requested APEv2 block, and `tag --apply` created it without `undo` knowing. Now
exactly those files are written for which the plan names something.

**Substitute fields.** Some programs write `totaltracks` instead of
`tracktotal`; both belong to the same field and are replaced together.
`DESCRIPTION`, however, is information of its own: if `COMMENT` is missing the
scanner shows it, but writing tags leaves it alone.

### Repeatability

Two bugs showed up here, both only on the second run:

The album addition (`--album-addition CDDA`) was caught by the letter-case
rule and became `(Cdda)` — and because the second run then no longer
recognised the addition, it appended it again. Now an existing addition is
split off **before** the letter-case rule and re-appended afterwards in its
own spelling. A second run reports zero changes.

One test pins down the core promise: writing tags does not change the audio
CRC. The `verify` logic from the SFV part therefore still works after a tag
run.

### Order in `build`

`--tag` runs before `--rename`, and both before creating NFO, SFV and M3U.
This is not cosmetics: if the SFV were created before the tag run, every
checksum would be wrong immediately. File sizes are read again after tagging,
so `#Size` in the NFO matches the files.

## As a library

`releaser/__init__.py` exports a flat API. The audio layer is only loaded on
demand via `__getattr__`, so the NFO part runs without mutagen:

```python
from releaser import scan_directory, Template, write_release_sfvs

result = scan_directory("/path/to/release")
nfo = Template.from_file("template.skl").render(result.release)
```

One test secures this layer separation by blocking the mutagen import and
still producing an NFO, names and an M3U.

## Comparison with the original

| Feature of the original | Status |
|---|---|
| read tags: MP3, FLAC, OGG, MPC | ✅ (MPC untested) |
| additionally: AAC, ALAC, EC-3 | ✅ (not in the original) |
| write tags: ID3v1, ID3v2, Vorbis | ✅ |
| write tags: APEv2, Lyrics3v2 | ✅ `--apev2`, `--lyrics3` |
| NFO from an `.skl` template | ✅ complete, incl. multi-disc and wrapping |
| SFV with comments, extra extensions | ✅ plus audio CRC and `verify` |
| M3U per disc and super M3U | ✅ |
| renaming with character set rules | ✅ as a plan with preview |
| length warnings | ✅ directory, file name, companion files |
| remove old NFO/SFV/M3U | ✅ `--clean` |
| process `.cue` files | ✅ incl. duration calculation |
| cover/JPG, "00" prefix rule | ✅ `--companion-prefix` |
| configuration file (`MP3releaser.ini`) | ✅ as TOML |
| ID3v1 genre list and mapping | ✅ 192 genres, with aliases |
| dupe check against existing releases | ✅ `dupe` |
| GUI | ✅ GTK 4 — plus guided mode and web interface |

Beyond the original: three delivery forms with a shared core, provenance
tracking of values, plan-before-execution for every modifying operation, and
`metrics` to compare the forms.

## What the second walk-through revealed

Five bugs, all arising from the interplay of parts — each module on its own
was fine.

1. **Genre versus letter case.** `normalise_genre` brings the genre to its
   canonical spelling so that ID3v1 finds its number. Afterwards the
   letter-case rule kicked in and turned `Drum & Bass` into `DRUM & BASS` —
   and mutagen compares exactly, so ID3v1 held 255 ("unknown") again. The
   genre is now exempt from the rule once it has been recognised; unknown
   genres still follow it.
2. **Reading without writing.** Ogg Vorbis, Opus and Musepack were read but
   not written — the tag run reported "cannot carry tags", although Vorbis
   comments exist precisely for that. A test now compares the list of readers
   with the list of writers; anything missing must be explicitly declared
   tagless.
3. **Spaces in the SFV name.** The disc identifier came from the directory
   name, not from the number. Next to a folder `Disc 2` the SFV was called
   `…-disc 2.sfv` — and the M3U next to it `…-cd2.m3u`. Both now use the
   number.
4. **Companion files measured differently.** The `.nfo` followed the
   configured name pattern, `.sfv` and `.m3u` did not. All three now get the
   same stem.
5. **A measurement that writes.** `metrics` created a probe file in the
   working directory to test whether it is writable. A measurement must not
   create anything, not even something short-lived — it now asks instead of
   trying.

Plus one improvement: a typo in the configuration had no effect and went
unnoticed. Unknown keys are now reported, with a suggestion ("'grupp' is not
evaluated — did you mean 'group'?"):

```
Konfiguration: [naming] 'grupp' wird nicht ausgewertet - meintest du 'group'?
```

## What the first walk-through revealed

Four bugs nobody would have noticed before:

1. **Audio CRC in the MP4 container.** For `.m4a` the "audio CRC" simply was
   the file CRC — telling damaged from merely retagged did not work for AAC
   at all. The `mdat` box is used now.
2. **Compilations.** With different artists, the scanner wrote the artist
   into the *title field*. When writing tags, that would have ended up in the
   files as the title. The model now keeps both separate; they are only
   combined for display, in exactly one place (`compose_track_title`).
3. **Stale companion files.** A second `build` run after a rename left the old
   SFV behind, which then reported nothing but missing files.
4. **Positional arguments.** A new field in the middle of `Track` shifted all
   positional calls — three tests broke immediately. The field is now at the
   end, with a comment.

Also: CLI errors no longer appear as a traceback but as a message with exit
code 2.

## Configuration

The ~25 command-line switches are the point where the original tipped over
into its flood of check boxes. The same information lives here in a TOML file:

```toml
[naming]
group = "GRP"
case = "lower"
companion_prefix = "00-"        # .nfo, images, .sfv and .m3u
prefix_all = true               # false: .nfo and images only

[tags]
case = "capitalize"
album_addition = "CDDA"
write_apev2 = true

[build]
audio_crc = true
release_date_format = "%d.%m.%Y"  # default "%Y-%m-%d", "" = do not pre-fill

[gui]
start = "/home/me/Music/Incoming" # folder the file list shows at start
```

Precedence: an explicitly set switch beats the file, the file beats the
default. This is implemented by making the CLI defaults `None` — `None` means
"not given", not "off".

The file is looked up in `./mp3releaser.toml`, `./.mp3releaser.toml`,
`$XDG_CONFIG_HOME/mp3releaser/config.toml` and
`~/.config/mp3releaser/config.toml`. `config --example` prints a commented
template.

Where the file lives in each form:

| Form | File |
|---|---|
| AppImage, desktop | `~/.config/mp3releaser/config.toml` — created by the save button ([Save as default](#save-as-default)) |
| command line | the same; a `mp3releaser.toml` in the current directory takes precedence |
| container | `config/mp3releaser/config.toml` next to `docker-compose.yml`, inside the container `/config/mp3releaser/config.toml` ([Settings in the container](#settings-in-the-container)) |

`releaser config` says which file is read and shows its content — all
sections. If there is none, the command names the places it searched.

This is also the data basis of all interfaces: command line, desktop
application and web interface read the same file — `[naming]`, `[tags]` and
`[build]` — and call the same core. `[gui]` applies to the desktop application
only. The service layer builds the profiles in one place
(`naming_from_config`, `tags_from_config`, `build_options_from_config`).

## Umlauts in the .nfo

The `.nfo` spells German umlauts out (since 0.28.5): `ä` → `ae`, `ö` → `oe`,
`ü` → `ue`, `ß` → `ss`. In an all-caps word they stay in caps — `ÜBER` becomes
`UEBER`, `Übermut` becomes `Uebermut`. This happens before wrapping and
alignment, the frame stays straight, and the preview shows the same as the
file. The counters next to the fields use the spelled-out length as well.

Unchanged:

* **Tags and input fields** — `Die Ärzte` keeps its `Ä` in the MP3.
* **Addresses** (`#Url`, `#2ndUrl`) — `mueller.de` is a different site from
  `müller.de`.
* **The fixed text of the template** — it sits in fixed columns. If you write
  `für` there, you get `für`; the bundled templates contain no umlauts.
* **Other accents** such as `é` or `ñ` — CP437 has them, and there is no German
  transcription.

## CUE sheets

A CUE describes the track layout of an audio file that exists as one piece.
Durations follow from the distance to the next `INDEX 01`; the last track runs
to the end of the file, whose length the CUE does not know — it comes from the
audio layer. CUE files are read as UTF-8 (with or without BOM), falling back
to CP1252 and CP437.

**The consequence is the real work:** all tracks then point to the same file.
Without countermeasures, renaming would touch it several times, the M3U would
list it several times, and the total size would multiply with every track.
All three places are handled accordingly; the file size is distributed
proportionally to the duration.

Two more places were added in the review for 0.27.0: the image **keeps its
name** — the CUE refers to it with `FILE`; renamed after the first track, it
no longer matched and was ignored on the next scan. And it only gets **album
fields** as tags (album, artist, year, genre, comment) — before, the title and
number of the *last* track ended up in it. A `FILE` with a Windows path
(`C:\Rips\mix.flac`) is recognised. Since 0.27.4 `REM DATE` provides the year
when the image carries none — before, it was missing from the folder name and
the `.nfo`.

Since 0.28.8 the same applies to a CUE with a **single** track. Before, an image
was recognised by several tracks pointing to the same file. `Mix.CUE` is now
found as well, and a CUE without tracks is reported and skipped instead of
taking the file out of the release.

## Compilations and split releases

On a compilation (VA) or a split, the artists stand on their own per track —
in the tags, in the file names and in the `.nfo` track list. **The Artist
field is the switch:**

| Artist field | Kind | Folder | Album artist tag | Files | Track list |
|---|---|---|---|---|---|
| `VA` | compilation | `VA-Sampler-2026-GRP` | Various Artists | `01-artist_eins-erster_song.mp3` | `01. Artist Eins - Erster Song` |
| `Artist 1 / Artist 2 / Artist 3` | split | `Artist_1__Artist_2__Artist_3-…` | Artist 1 / Artist 2 / Artist 3 | `01-artist_1-song.mp3` | `01. Artist 1 - Song` |
| anything else | normal | `Band-Album-…` | Band | `01-band-titel.mp3` | `01. Titel` |

When loading, the field is pre-filled:

1. Album artist "Various Artists"/"VA", or the folder already starts with
   `VA-` → `VA`.
2. Only one artist → normal.
3. Every track artist contains the release's ("Band feat. Guest") → normal;
   the guest stays in the tag, the track list shows the title.
4. Two artists, or three to four in contiguous blocks with several tracks per
   artist → split, `A / B / C`. An album artist like "A & B" is brought into
   that spelling.
5. Another album artist (say the DJ of a mix) stays; the tracks keep their
   artists.
6. Otherwise → `VA`.

The companion files of a split carry the same double separator:
`00-artist_1__artist_2-….nfo`, likewise `.sfv`, `.m3u` and cover (since
0.28.1; in 0.28.0 they were still `00-artist_1_artist_2-…`).

To decide differently, just change the artist. The separator ` / ` needs the
spaces — `AC/DC` stays one artist. Up to 0.27.6 the per-track artists were
lost as soon as an album artist was set, and "Release erstellen" then wrote
the album artist into every track.

## Dupe check

Compares a release name with known ones — a text file or a directory of
releases. The comparison uses a normalised form without the group tag, source
and format information, so that

```
Der_Artist-Das_Album-CDDA-2026-GRP
der.artist-das.album-WEB-2026-ANDERE
```

are recognised as the same release. A group tag is only split off from three
parts onwards (`Artist-Album-GRP`); with `Artist-Album`, the last part is the
album. In addition, a fuzzy comparison finds typos. It returns candidates, not
verdicts.

Building the word list called for restraint: "Album", "Single" and "Sampler"
often appear in the actual title. Removing them made two different releases
collapse into one in a test.

## ID3v1 genres

ID3v1 knows genres only as numbers. Writing "electronic" instead of
"Electronic" gets you 255 ("unknown") there — the information is silently
lost on writing. The name is therefore brought to its canonical spelling, with
aliases for common variants (`DnB`, `Hip Hop`, `rock n roll`,
`Alternative Rock` → `Alt. Rock`). Unknown genres remain as free text and
produce a warning instead of being discarded.

The list is checked against mutagen's in a test so the two do not drift
apart, and another test makes sure every alias resolves.

## Lyrics3v2

A tag format from 1998 that mutagen does not support. It sits at the end of
the file, in front of an ID3v1 block if there is one:

```
[audio data][Lyrics3v2][APEv2][ID3v1]
```

Establishing this order was the tricky part: mutagen always appends ID3v1 at
the very end, so the legacy formats have to be written first and ID3v1 appended
last. In the first attempt, ID3v1 sat between Lyrics3 and APEv2 — and my own
reader could no longer find the block.

An existing block keeps whatever writing tags does not concern: the lyrics, the
indications, fields of unknown programs. Up to 0.28.7 it was replaced by a new
one. A damaged block is left as it is, and the plan says so.

## Three delivery forms

The same program is meant to appear in three forms: as source code for the
command line, as a bundled application (AppImage) and as a container with a
web interface. They differ not in **what** they can do but in **what they
require**.

For this to hold, the entire workflow logic lives in `service.py` and writes
nothing to the console. The interfaces are thin layers on top. Anyone building
another one calls the service layer and writes no workflow logic of their own
— otherwise the forms drift apart, and the presentation would no longer
compare three packagings of the same program but three different programs.

One test pins this down: the guided mode produces exactly the same files as
the direct call.

### `metrics` — measuring the differences instead of claiming them

The output below is German; the rows are: form, start-up time, memory, program
code, third-party libraries, total, privileges needed, where the data lives.

```
$ python3 -m releaser metrics
  Form                             Quelltext / CLI
  Startzeit                        80 ms
  Arbeitsspeicher                  17.8 MB
  Programmcode                     502.2 KB
  Fremdbibliotheken                1.4 MB
  zusammen                         1.9 MB
  Rechte nötig                     nein
  Daten liegen                     beim Nutzer, im eigenen Dateisystem

  * Setzt eine passende Python-Version voraus - und die Bereitschaft,
    eine Kommandozeile zu benutzen.
```

The form is detected at run time: `APPIMAGE`/`APPDIR` in the environment,
`/.dockerenv` or a container hint in `/proc/self/cgroup`, otherwise source.
`--json` prints the same in machine-readable form so that the three outputs
can be laid side by side.

Only what can honestly be determined is measured. Where that is not possible,
it says `unbekannt` ("unknown") instead of a plausible number.

The most uncomfortable row is "privileges needed": of all things, the most
modern form demands the most. Whoever may start a container effectively has
root on the host.

## Fields: the original's design decision, reassessed

The original built its form from the loaded `.skl`: fields without a matching
tag were greyed out. That was right in 2003, because the template was the only
consumer of the input.

Today the same model feeds **three** consumers: the NFO via the template, the
file names via the name patterns, the tags via the tag profile. A field
without a tag in the template may still be needed — `#Catnr` ends up in the
album tag with `catalog_in_album`, `#Source` is part of the default directory
pattern (as a field of its own, "Quelle (Name)", see
[Naming scheme](#naming-scheme)). Greying out would mean that you cannot enter
values the program uses right afterwards.

`fields.py` therefore keeps the insight and drops the restriction: all fields
stay, but the template determines how they look. The group headings in the
output are German ("in the template", "in the directory name", "not used"):

```
$ releaser fields /path/to/release template.skl

in der Vorlage
   Artist              59  'Ein ziemlich langer Artistname'  (aus den Tags)
   Quelle              59  ''
   Format              59  'MP3'  (abgeleitet)

im Verzeichnisnamen
   Artist              59  ...
   Quelle (Name)        -  ''

nicht verwendet
   Subgenre             -  ''
```

Three things appear there that no other software shows:

**The field width.** A value wider than its space in the template is cut off
in the NFO — silently. `overflow_warnings()` reports it beforehand, together
with the part that would remain. What counts is the length in the NFO: `ü`
takes two characters there (see [Umlauts in the .nfo](#umlauts-in-the-nfo)).

**The usage.** A field can appear in several groups. Whatever is not used
anywhere ends up in a group of its own: visible and collapsed, not disabled —
the template may change after all.

**The origin.** `provenance.py` remembers where each value came from: from the
tags, from a file name, from a CUE, from the directory name, or derived. A
title from a well-kept tag deserves different confidence than one guessed from
`03-from-the-file-name.mp3`. `origins.uncertain()` lists exactly the fields
worth a look.

The scanner knew all this already — it just threw it away until now.

## Delivery as a bundle

```
./packaging/build.sh binary     # one file, a little over 20 MB, runs without Python
./packaging/build.sh appdir     # AppDir, directly startable via ./AppRun
./packaging/build.sh            # additionally the AppImage (needs appimagetool)
PYTHON=python3.12 ./packaging/build.sh   # with a specific interpreter
```

PyInstaller bundles the Python interpreter and mutagen into one file. This is
checked with `env -i` and `PATH=/nonexistent`: without Python, without
libraries, without PATH, the complete workflow runs through — tag, rename,
NFO, SFV, M3U — and `verify` afterwards reports "2 ok".

**GTK is not bundled.** The library is too closely interwoven with the system;
two GTK versions in the same process do not get along. The graphical interface
therefore uses the host's GTK, and `metrics` says so — instead of making a
claim the bundle does not keep.

Only the Python side of PyGObject is bundled, including the **GTK overrides**
(`gi.overrides.Gtk`, `gi.overrides.Gdk`). PyInstaller only picked those up
when its GTK 3 hook kicked in; on a machine with GTK 4 only they were missing,
and the interface crashed on start-up. They are now listed explicitly in the
spec.

**Everything GTK loads comes from the host.** A library in the bundle takes
precedence over the system's; if it is older, the system's GTK misses
functions and cannot be loaded. This happened twice: 0.25.0 brought Pango
from the build system (Ubuntu 24.04) and failed on Debian 13, 0.25.1 brought
GLib 2.80 and failed on Debian testing — there GTK 4.24 links GStreamer, which
needs GLib 2.82. So these stay out (`HOST_PROVIDED` in `pyinstaller.spec`):
graphics (X11, xcb, cairo, fontconfig, freetype … — the same names as on the
AppImage community's exclude list), text layout (Pango, HarfBuzz, Graphene),
GTK itself, and GLib, GObject, GIO including the GIO modules. Whatever only
these libraries needed (GnuTLS, Kerberos, libproxy, libmount …) goes as well:
the spec keeps only what the interpreter and its extension modules request.
What remains is Python, OpenSSL, zlib, bzip2, xz, libffi, libyaml and
PyGObject's libgirepository; the AppImage shrank by a third.

The bundle looks for typelibs on the system first, including `/usr/lib64`
(Fedora) — the bundled libgirepository only knew the Debian/Ubuntu paths, and
on Fedora the interface never started. The bundle's own typelibs remain as a
fallback behind them; slim installations of Arch, for instance, lack
`cairo-1.0.typelib` (`packaging/entrypoint.py`).

If GTK still cannot be loaded, the interface says so and exits; the command
line is not affected. A test starts the interface from the AppDir under
`xvfb-run`; a second one checks the built bundle for any of these libraries.

The interface only makes it into the bundle if the building interpreter can
import PyGObject and GTK 4; otherwise `build.sh` warns. The finished AppImage
needs glibc 2.38 or newer, the interface also GLib 2.80 or newer — both are
determined by the machine it is built on.
`build.sh` also runs `appimagetool` without FUSE, so it works in containers
and CI.

### Publishing a new version

GitHub Actions builds the AppImage (`.github/workflows/release.yml`) as soon
as a version tag is pushed:

```bash
# bump the version in pyproject.toml and releaser/__init__.py, commit, then:
git tag v0.22.2
git push origin v0.22.2
```

The workflow builds on Ubuntu 24.04 with the same setup as above, runs the
complete test suite first (under `xvfb` with GTK 4 and WebKitGTK), then the
bundle tests including starting the interface, starts the AppImage without
Python and without `PATH`, opens the interface in fresh installations of
Debian 13, Debian testing, Fedora and Arch (`packaging/check-start.sh`, each
with a newer GTK than the build system's) — and only then creates the release
with the AppImage and `SHA256SUMS`. If the tag does not match the version in the code,
it aborts. `appimagetool` is pinned to one version with a checksum. Started by
hand (*Actions → Release → Run workflow*) it only produces an artifact for
trying out, no release.

`AppRun` needs no external programs: no `readlink`, no `dirname`. A bundle
that requires a working `PATH` variable would miss its purpose. A test starts
it with `PATH=/nonexistent`.

## The three forms side by side

The rows are: start-up time, memory, delivery size, privileges needed, where
the data lives.

```
$ releaser metrics --json > cli.json
$ ./build/AppDir/AppRun metrics --json > appimage.json
$ docker compose run --rm releaser metrics --json > container.json
$ releaser metrics --compare cli.json appimage.json container.json

                    Quelltext / CLI   AppImage          Container
------------------  ----------------  ----------------  --------------------
Startzeit           120 ms            140 ms            310 ms
Arbeitsspeicher     37.7 MB           34.7 MB           30.3 MB
Auslieferungsgröße  2 MB              15 MB             210 MB
Rechte nötig        nein              nein              ja
Daten liegen        beim Nutzer       beim Nutzer       im Container
```

Same software, same capabilities, different requirements. The row
"privileges needed" is the most uncomfortable one: of all things, the most
modern form demands the most.

## Web interface

```bash
RELEASER_MOUNTS="incoming:/data/incoming,archive:/data/archive:ro" releaser web
docker compose up
```

Once again a thin layer over `uistate` — only this time there is a network
between state and display. That has three consequences that are visible in the
code.

**The state lives on the server.** Every session has its own `AppState` there,
addressed by a cookie, expiring after an hour. Whoever runs the service has
access to it. In the other two forms the same state lives in the memory of
your own computer. One test pins down that two clients do not see each other's
input. The session store is thread-safe, because FastAPI runs the endpoints in
a thread pool.

Since 0.28.4 **the requests of one session run one after another** as well
(`OneAtATime`, a middleware). Before, a double click on "Release erstellen"
started two runs on the same release at once: the second wrote tags while the
first was already renaming. Different sessions still run side by side. The
undo log, shared by all sessions, is changed under a lock and written next to
the old one first, then moved into its place — an aborted write leaves the old
one intact.

**The file browser is restricted.** There is only `MountedSource` here. What
is visible is what someone put into the Compose file beforehand — the user of
the interface does not decide that. The page says so too, in a banner above
the browser ("This version only sees the mounted folders: … What is entered
here lives on the server, not on this computer."):

> Diese Fassung sieht nur die eingehängten Ordner: eingang, archiv (nur
> lesen). Was hier eingegeben wird, liegt auf dem Server, nicht auf diesem
> Rechner.

**No uploading.** Browsers cannot rename the original files; the result would
be a copy in the container and a ZIP back. Full functionality only works via
mounted folders — which is why there is deliberately no drag and drop.

### Settings in the container

Two files, one on top of the other:

| File | belongs to | inside the container |
|---|---|---|
| `config/mp3releaser/config.toml` next to `docker-compose.yml` | whoever runs the service | `/config/mp3releaser/config.toml`, read-only |
| settings file in the `settings` volume | the web interface | `/settings/settings.toml`, writable |

**"Als Standard"** (save as default) in the web interface's header writes the
template, group, the folder currently open, directory and file patterns, both
letter cases, the "00-" prefix and the output folder to the settings file. Every new session
starts with them, also after `docker compose restart` or `down`/`up`; running
sessions keep their state. The values lie on top of those in `config.toml` —
whatever is set there and cannot be set in the interface (`[tags]`,
`audio_crc` …) still applies. The command line in the container
(`docker compose run --rm cli …`) reads the same file.

```bash
docker compose logs releaser | grep -E "Konfiguration|Einstellungen|Undo"
docker compose run --rm -T cli config                  # both files, merged
docker compose exec releaser cat /settings/settings.toml
docker compose exec releaser rm /settings/settings.toml  # reset
```

The settings file lives in a **named volume**, not in a folder next to the
compose file: such a volume takes over owner and permissions of the image's
folder when first mounted — the service does not run as root and may write
there. `docker compose down -v` removes the volume and with it the settings —
and the undo log, which lives next to them since 0.28.7 (see [Undo](#undo)).

The compose file mounts `config.toml` read-only at `/config`, and the image
sets `XDG_CONFIG_HOME=/config`. Without it the defaults apply.

```bash
cp ~/.config/mp3releaser/config.toml config/mp3releaser/config.toml   # the AppImage's
docker compose restart releaser          # read at start
```

The folder is mounted on purpose, not the file: if a mounted file is missing,
Docker creates an empty folder in its place — owned by root, so getting rid of
it takes `sudo`. The folder `config/mp3releaser/` is therefore already part of
the repository, and `.gitignore` excludes the `config.toml` inside it. In the
container `[naming]`, `[tags]`, `[build]` and `[web]` apply; `[gui]` is for
the desktop application only. `[build] template` names the template every
session starts with — a name from `templates/`.

### Keeping the container's packages current

The Python packages are not pinned to versions in the `Dockerfile`: every
build fetches the current ones, and `pip` itself is upgraded first. Docker
reuses cached layers when building, though, and only refreshes the base image
`python:3.12-slim` when asked. The image is also built from the local folder
(`build: .`): a new version only gets in with `git pull` — a mere `git fetch`
changes no file there. The web interface's header shows which version runs.
To update:

```bash
git pull
docker compose build --pull --no-cache && docker compose up -d
docker compose run --rm --entrypoint pip cli list --outdated   # should be empty
```

### Tested in a real browser engine

The other web tests go through the API — the JavaScript never runs there.
`tools/webcheck.py` therefore loads the page with **WebKitGTK** from a real
server and operates it: click, double-click, type, open dialogs. Twenty
checks, under `xvfb-run`, included as a regular test.

```
  [ok ] Banner nennt Beschränkung und Datenlage
  [ok ] ohne Auswahl sind alle Aktionen gesperrt
  [ok ] Doppelklick öffnet den Ordner
  [ok ] Gruppe „nicht verwendet“ ist eingeklappt
  [ok ] Überlänge wird rot markiert ({'counter': '92/59', 'red': True})
  [ok ] Tab: Cursor und Getipptes bleiben
  [ok ] Umbenennungsplan erscheint im Dialog
  [ok ] Schreibweise wählbar (… → DER_ARTIST-DAS_ALBUM-2026-GRP)
  [ok ] Als Standard gespeichert
  20 von 20 Pruefungen bestanden
```

The test rig itself had two bugs that only the run revealed: exceptions in
GObject callbacks were swallowed, so the chain silently stopped instead of
reporting — and all scripts shared the global namespace, which is why a
`const` from step one broke the second step. A dedicated test now checks that
the rig does report errors.

### What goes out

Never a path of the host system. The browser sees
`incoming/Artist-Album-2026-GRP`; the way back in runs exclusively through
`MountedSource.resolve()`. Messages created deep down with real paths
("Ziel existiert bereits: …", system errors) still went out like that up to
0.26.0; since 0.27.0 a middleware passes every JSON response through
`MountedSource.mask()`, which replaces the mount paths with their names.
Template names must not contain path separators or
null bytes, otherwise they would be a second way out.

The container runs as its own user, without capabilities, with
`no-new-privileges`, and the port is bound to `127.0.0.1`. One test checks
that `RELEASER_MOUNTS` and the Compose file's `volumes` match — a mount point
without a volume would be a folder that does not exist.

## Desktop application (GTK 4)

The labels are German: *Einlesen* (read in), *Vorlage* (template),
*Release erstellen* (make the release); `⋯` holds the single steps *Tags*,
*Umbenennen* (rename) and *Dateien erzeugen* (create files).

```
+----------------------------------------------------------+
| Header bar: Einlesen  Vorlage  |  Release erstellen  ⋯   |
+--------------------+-------------------------------------+
| Browser            | Fields, grouped by usage              |
| (tree on the left) | with width, character counter, origin |
+--------------------+-------------------------------------+
| Status line        | Messages (collapsible)                |
+----------------------------------------------------------+
```

`gtkui.py` is pure presentation — every decision lives in `uistate.py`. The
input fields are as wide as their space in the template; next to them a
counter `29/9` turns red before anything gets cut off.

### One button: make the release

"Release erstellen" turns the loaded folder into the finished release: write
the tags, rename, create `.nfo`, `.sfv` and `.m3u` — in this order, with one
click. Before, these were three buttons, each with its own preview. The
single steps are still there, in the `⋯` menu next to it.

There is deliberately no intermediate dialog: the "Namen" and "NFO" tabs show
beforehand what will be created. And before anything is touched,
`AppState.produce` checks that everything can work — a template is loaded,
the folder is writable, renaming has no collision. Otherwise nothing changes,
and a window says why. Afterwards a window shows what was done. Undo with
`↶`: first the created files, then the rename, then the tags.

The same exists on the web ("Release erstellen" button, `POST /api/produce`)
and on the command line as a single input:

```bash
releaser release /path/to/release --group GRP
```

Without a template on the command line, `release` uses the saved one,
otherwise the bundled one. Here too: if renaming would collide, nothing is
written — `build --tag --rename` used to have written the tags already.

### Output folder

If an output folder is set, "Release erstellen" moves the finished release
there as its last step — the inbox then only holds what is still to do. It is
set in the "Namen" tab (desktop: field with "Wählen …"; web: field suggesting
the writable folders, plus "Ordner links"), saved with "Als Standard" or by
hand:

```toml
[build]
output_dir = "~/Music/Done"      # in the container: "/data/ausgang"
```

```bash
releaser release /path/to/release --output-dir ~/Music/Done
```

* **Checked beforehand, like everything else.** If the output folder already
  has a folder with the name the release will carry *after* renaming, nothing
  changes at all — no tags, no rename. A finished release that stays behind in
  the inbox does not happen.
* **Across drives.** In the container, inbox and output are usually two
  volumes, two file systems to the kernel; `rename` fails there. Then the
  release is copied and the original deleted only after a complete copy. If
  the copy fails (disk full), the remainder in the target is removed and the
  original stays untouched.
* **In the container only what is mounted** — and writable. A path only
  inside the container would be lost on the next rebuild. `docker-compose.yml`
  mounts `data/ausgang` at `/data/ausgang` for this. The real path is saved,
  the selection path (`ausgang`) is shown: that way the command line in the
  same container understands it too.
* **Only `release`.** `build` only moves with an explicit `--output-dir` —
  someone just regenerating the `.nfo` does not want their release moved.
* Undo with `↶` like everything else: first the move, then the created
  files, then the rename, then the tags. The list stays in the input folder,
  at the release (see [Undo](#undo)).

The module can be **imported without GTK**. `is_available()` says whether the
library is present; `requirements_hint()` names the package and a way that
works without a graphics stack. Otherwise the package could not even be
loaded on a server.

### Save as default

The button with the save icon in the header bar remembers:

| saved | key |
|---|---|
| the loaded `.skl` | `[build] template` |
| the group name | `[naming] group` |
| the folder the file list on the left currently shows | `[gui] start` |
| directory and file patterns | `[naming] dir_pattern`, `file_pattern` |
| the letter case of folder and files (`upper`, `lower` …) | `[naming] case_dir`, `case_file` |
| the "00-" in front of the companion files | `[naming] companion_prefix`, `prefix_all` |
| the output folder | `[build] output_dir` |

A window confirms what was saved where. On the next start — including a
double click on the AppImage — everything is set again, and the file list
opens the saved folder. If it no longer exists, the list starts at the root,
with a notice.

Settings are saved to the file they were read from at start; without one, to
`~/.config/mp3releaser/config.toml`. Hand-maintained sections such as `[tags]`
are kept. The bundled template is stored by name only (`standard.skl`): in the
AppImage it lives under a path that changes on every start
(`/tmp/.mount_…`). If a saved template is missing, the program loads the
bundled one and says so. A broken configuration file does not prevent the
start: the window opens with the defaults and names the error.

### Tested against real GTK

GTK calls would otherwise only fail on first start. The tests therefore really
build the window — under `xvfb-run`, in a subprocess, because GTK crashes
without a display instead of raising an exception. Tested are the window
construction, the rows of the browser, writing an input through to the model,
rejecting invalid input and building the plan windows.

This revealed an operating bug no logic test would have found: selecting a row
triggered a redraw, and the redraw threw away the selection just made —
"Einlesen" had no effect. The list is now only rebuilt when its contents have
changed, and the selection is a separate piece of state next to the opened
directory.

## Standard template

`templates/standard.skl` contains every field that can be entered in an
interface, plus the computed values — bitrate, sample rate, durations, size,
track list with continuation line, notes and group news. 78 columns wide,
frame from code page 437, original design.

```
╠════════════════════════════════[ RELEASE ]═════════════════════════════════╣
║   Artist          : Die Ärzte                                              ║
║   Full title      : Ein Album (Deluxe)                                     ║
╠═══════════════════════════════[ TRACKLIST ]════════════════════════════════╣
║       CD1                                                                  ║
║   01. Intro                                                      [01:05]   ║
║   02. Ein ziemlich langer Titel, der in die Fortsetzungszeile    [03:35]   ║
║       umbricht                                                             ║
```

It is **loaded automatically** in all three forms: on the desktop and on the
command line from `templates/`, in the AppImage from `usr/share/mp3releaser/`,
in the container from the mounted template folder. An explicitly chosen or
saved template takes precedence.

The only tags left out are those that would repeat an existing value with a
different alignment (`Tpti#` next to `#Tpti`, `#Releasenc` next to `#Release`
…), the position markers `#Notesmark` and `#Notesmarkend`, and `#Bm`, which
the original never used. One test makes sure every other tag is in there — a
forgotten one would stand out.

The file is generated by `tools/make_standard_skl.py`: an `.skl` is exact to
the column, and one space too many shifts the right-hand frame. The generator
builds every line to the same width and checks that itself.

## Checking

One command, two subjects — the path decides what gets checked.

**A template**, before anyone uses it (German output: "4 notes", "#Album is
missing — the album appears nowhere", "#Artist only has 8 characters of room,
at least 24 are recommended"):

```
$ releaser check eng.skl
eng.skl: 4 Hinweise
  ! #Album fehlt - das Album taucht nirgends auf [#Album]
  ! #Trk fehlt - die Trackliste taucht nirgends auf [#Trk]
  ! weder #Release noch #Artist und #Album - die Kopfzeile bleibt leer
  ! #Artist hat nur 8 Zeichen Platz, empfohlen sind mindestens 24 [#Artist]
```

Checked are fields that are too narrow, missing tags, typos such as
`#Quatsch`, naming-only tags such as `#Grp` (they would end up verbatim in the
NFO), a missing continuation line in the track list, and the overall width.
All of that is in the `.skl` itself and would otherwise only show up with a
release whose values happen to be long enough. In the interface there is a
"Vorlage prüfen" (check template) button for it.

**A finished release**, after everything has been created ("checksum differs:
expected …, found …", "no image in the directory"):

```
$ releaser check /path/to/release
Der_Artist-Das_Album-FLAC-2026-GRP: 1 Fehler, 1 Anmerkungen
  x Prüfsumme weicht ab: erwartet 2CFAFC5D, gefunden B7C5EC05 [01-….flac]
  - kein Bild im Verzeichnis
```

NFO, SFV and playlist present, checksums match, all tracks tagged, no
duplicate track numbers, names not too long — and with `--against`
additionally the dupe check. The exit code is 1 if something is really broken;
a missing image is merely a note.

## Undo

Renaming is the operation that cannot be recomputed from the files —
afterwards nobody knows what things used to be called. Every executed plan is
therefore logged, in `~/.local/state/mp3releaser/undo.json`.

```
$ releaser undo --list
 1. 2026-09-19 14:27  Der_Artist-Das_Album-FLAC-2026-GRP  (3 Umbenennungen)
$ releaser undo --apply
3 Umbenennung(en) zurueckgenommen.
```

Not in the release directory, because that is itself renamed and possibly
cleaned up on the next `--clean`.

**Tags can be undone as well.** Before writing, the old values of the changed
fields are recorded — only those fields; writing back unchanged ones would
touch files nobody modified. Both kinds share the same log ("renames",
"tagged files"):

```
$ releaser undo --list
 1. 2026-09-20 14:23  Der_Artist-Das_Album-FLAC-2026-GRP  (3 Umbenennungen)
 2. 2026-09-20 14:22  rel  (2 getaggte Dateien)
```

The log is written in `apply_tags`, not in the service layer above it. There
is a reason: the `tag` command bypassed the service layer and therefore
initially remained unlogged — the same mistake that had shown up with `rename`
before. At the point every write has to pass through, nobody can bypass it any
more. A single damaged entry in the log is skipped instead of making the whole
log unreadable.

**What comes back is what was in the file** — not what the preview shows of it.
Up to 0.28.7 the two were the same, and after an undo `2020-03-14` had become
`2020` and two artists one. `tagstate.py` now saves the affected fields in their
original form, for MP3 per tag block. One exception: covers and other items
above 64 KB removed by `--strip-tags` would be too large for the log; the
preview warns about it.

**A different recording does not get the old tags.** For every file the log
records how to recognise its audio data (length, and a checksum of beginning,
middle and end). If something else lies at that path by now, `undo` refuses, and
`--force` skips the file. Having retagged it is fine.

The undo runs in reverse order: first the root directory, then the disc
folders, finally the files. That is also the reason for a pitfall I tripped
over first: the logged path of a file points to the *old* folder name. The
pre-check therefore has to work out where the file is today — checked naively,
every file would be "no longer present". If one of the old names has been taken
meanwhile, nothing happens, not even with `--force`. And if a step fails,
everything is back where it was before the attempt.

**Entries from older versions** still work, with three limits that cannot be
fixed afterwards: tags come back the way the preview showed them. An exchanged
recording goes unnoticed. And if a relative path was given on the command line
(`releaser rename album`), the entry does not say in which folder that was —
only `--force` undoes it, from that very folder.

**Moving into the output folder** is logged as well, as its own entry
("1 Verschiebung(en) in den Ausgabeordner"). Undoing it brings the release
back to where it was — across drives by copying, like on the way there.

**The created files** (`.nfo`, `.sfv`, `.m3u`) are in the log as well since
0.28.3 ("3 erzeugte Datei(en)"), and `↶` removes them again. Before, they
stayed behind after an undo: with the name of the finished release, and
`.sfv` and `.m3u` pointed to file names that no longer existed. A finished
release with an output folder is now undone in four steps — move, created
files, rename, tags — and afterwards the input folder looks as before. Two
safety rules:

* **Only what this run newly created.** An `.nfo` that already existed and
  was merely rewritten is not logged — undo must not delete it.
* **Only what still looks the same.** Each file's SHA-256 checksum is in the
  log. Anyone who touched up an `.nfo` by hand afterwards keeps it; the
  message names it ("Seit dem Erzeugen verändert, deshalb behalten: …"). Such
  a file does not block the undo — the rename and tags behind it can still be
  undone.

The confirmation dialog (web, desktop, `releaser undo`) lists the files
beforehand, with "(verändert – bleibt)" where it applies.

**In the container**, `↶` survives a long break, a restart and a rebuild since
0.28.7. Before, it only covered the running session, which ends after an hour
without use. Two things make this work:

* **The log lives in the `settings` volume**
  (`/settings/mp3releaser/undo.json`), no longer in the container itself.
* **The service recognises the browser** by a random number in a cookie
  (`releaser_browser`, one year, extended by every visit). The log only holds
  its fingerprint. So it remains true that nobody sees or undoes what someone
  else did.

Another browser, another device or another address of the same page
(`localhost` instead of `127.0.0.1`) counts as someone else. For those cases
there is the command line, which sees everything:
`docker compose exec releaser python -m releaser undo --list`.

**What is gone is skipped.** Finished releases rarely stay in the output
folder. The newest one that was already gone used to block all older ones. `↶`
(web and desktop) now takes the newest that is still there, and the dialog
names what it skipped. The last 200 steps are kept, about 50 finished releases.

**Where you end up.** Up to 0.28.1 the list jumped to the roots after every
undo of a rename or move — the old path pointed nowhere, after all. Anyone
bringing a finished release back from the output folder first had to click
their way back into the input folder, and again for the move, the rename and
the tags. Since 0.28.2 the list (web and desktop) stays where the release lies
again, with it selected. If it was loaded, it is loaded again afterwards, at
its old place — a run can be undone step by step without losing sight of it.
The message says where ("1 Verschiebung(en) in den Ausgabeordner
zurückgenommen – liegt jetzt wieder unter eingang/…"). `undo.release_place`
works the place out from the log: for a move it is written there directly,
for a rename it is the move whose target carries the new folder name. If it
lies outside what is visible (in the container: no mount), the list goes to
the roots as before.

If no release was loaded, it stays that way. Up to 0.28.8 the last step (tags)
loaded the folder shown in the list instead, for example the whole input folder
as a single release.

## NFO preview

A third tab shows the finished `.nfo` and changes with every input — you type
into a field and watch the ASCII frame fill up (German status: "41 lines,
widest 78 characters · template: example.skl"):

```
+------------------------------------------------------------------+
|                    Der Artist - Das Album                        |
|   Artist      : Der Artist                                       |
|   Album       : Das Album                                        |
|   01.Titel 1                                          [03:35]    |
+------------------------------------------------------------------+
41 Zeilen, breiteste 78 Zeichen · Vorlage: example.skl
```

If a note such as "2 Feld(er) werden abgeschnitten" (2 fields will be cut off)
appears below the preview, a value does not fit into its space — you now see
that before the file is created, not afterwards inside it.

The same applies to the track list, but with a condition: if the template has
a continuation line, a long title wraps and is not lost. If it lacks one, the
title is cut off — and *that* is reported.

No line wrapping: the template is exact to the column; wrapping would tear the
frame apart. The view scrolls horizontally instead.

**On a fixed grid, not as text.** At first the preview was a text field. If
the font lacked the block characters of code page 437 (`█ ▄ ▀ ▌ ▐ ░ ▒ ▓`),
text rendering took them from a fallback font — with a different width. Every
line with block graphics shifted against the others and looked indented;
reproduced with "Noto Mono". And since a font's line height is larger than its
characters, a gap remained between blocks stacked on top of each other, and
vertical frame lines were dashed.

Now every character has its cell, as in an NFO viewer. `nfoview.py` describes
the 48 graphics characters from `0xB0` to `0xDF` — blocks, shades, all single,
double and mixed box characters — as rectangles filling their cell to the
edge; double lines bend outside at corners and stop inside. The desktop draws
them via `Gtk.Snapshot`, the web page on a canvas — with the same geometry,
which the server sends along. Only ordinary characters still come from the
font, each one placed in its cell. A test draws the same graphics with
different fonts and measures that blocks have no gaps; the browser check
measures the frame line of the standard template pixel by pixel. "Text
kopieren" (copy text) puts the `.nfo` on the clipboard as text.

Both interfaces have it, from the same source. On the web it is an endpoint of
its own instead of a field in the state — the file is a few kilobytes and is
only loaded when the tab is open.

## Window logic without a window

`uistate.py` contains everything a window does, just without a window: which
folder is open, which release was loaded, which fields were changed, **which
buttons can be used** and what happens on a click.

The GTK and browser layers on top remain pure presentation. There are two
reasons for this. First, desktop and web then do not merely behave similarly
but identically — one test loads the same release via `LocalSource` and via
`MountedSource` and compares the result field by field. Second, the behaviour
can be tested without a graphical environment; whatever goes wrong after that
is layout.

### `enabled()` instead of scattered event handlers

Which button is active when is defined in one place:

```python
Action.APPLY_RENAME: bool(plan and plan.changes and plan.is_safe)
```

This yields rules the interface does not need to know itself:

* "Umbenennen" (rename) can only be used after a preview — and only if the
  plan has no collisions.
* If someone changes a field, both plans expire. They referred to the old
  state, and a button that executes an outdated plan is worse than a grey
  button.
* "Dateien erzeugen" (create files) needs a template — unless the `.nfo` is
  deselected.

### Input is not lost, but not waved through either

`set_field()` checks the type before writing to the model: letters in the year
field are reported, not accepted. Every manual change sets the field's origin
to "by hand" — so the "uncertain" warning disappears exactly when someone has
had a look.

Errors from deep down become messages instead of crashes: a path leading out
of the mount point ends up as a red line in the message list and the browser
stays empty. The same applies to failing write actions — missing write
permission, for example, is shown as a message on the web instead of a bare
server error 500. And if something changed between preview and execution so
that the rename plan is no longer safe, nothing is renamed and the interface
says so.

## File browser

Both interfaces show a tree on the left. What they are allowed to show differs
— and that is the point:

| | `LocalSource` | `MountedSource` |
|---|---|---|
| Reach | the entire file system | only what was mounted |
| Paths going out | real paths | virtual, `mountpoint/subfolder` |
| Who decides | the user | whoever runs the container |

The output is German ("source: local file system — reach: the user's entire
file system"; "mounted directories — only what was mounted"):

```
$ releaser browse --start /tmp/mnt /tmp/mnt
Quelle: lokales Dateisystem - Reichweite: das gesamte Dateisystem des Nutzers
  [R] /tmp/mnt/eingang  (2 Audiodateien)
  [ ] /tmp/mnt/geheim

$ releaser browse --mounts "eingang:/tmp/mnt/eingang"
Quelle: eingehängte Verzeichnisse - Reichweite: nur was eingehängt wurde
  eingang: schreibbar
  [R] eingang  (2 Audiodateien)
```

The same directory, two forms — in the second case `geheim` ("secret") does
not exist for the program. The web interface therefore gets **no** drag and
drop variant: browsers cannot rename the original files; the result would be a
copy in the container and a ZIP back. Full functionality only exists via
mounted folders, and someone enters those into the Compose file beforehand.

Configuration works as usual with Docker:

```
RELEASER_MOUNTS=incoming:/data/incoming,archive:/data/archive:ro
```

### The restriction has to hold

`MountedSource` never hands out host paths and checks every way back in. Not
only the normal case is tested, but above all what has to fail: `..` in every
spelling, absolute paths, unknown mount points, null bytes — and **symlinks**
that lead out of the mount point. The last case is the least conspicuous: the
path looks harmless until it is resolved, which is why the check happens
afterwards, not before.

### Folders that no longer exist

The file list shows what was on disk when it was last read. Meanwhile a
folder may have disappeared: renamed, moved into the output folder, deleted
by hand. Opening it now leads to the nearest folder above that still exists,
the roots at worst, with a notice. Up to 0.27.0 nothing changed, and every
click ended in an error message.

The web interface keeps its session even when the page is closed. On
reopening it therefore first compares itself with the disk
(`AppState.revisit`): the list is read again, and a loaded release that is
gone is forgotten. The path line and "↑ eine Ebene" follow the folder the
list shows, not the loaded release.

Since 0.27.2 **"⌂ Wurzel"** (web and desktop) leads from any folder straight to
the top level. And the web interface also compares when you return to the
tab — tidying up in the file manager meanwhile no longer needs a page reload.
Browsing no longer changes which release is loaded: before, a release from a
read-only mount counted as writable after a click on the roots, and "reload"
read the folder shown instead.

## Guided mode

`wizard` guides you through the four steps and shows what would happen before
every modifying action. It has no workflow logic of its own, only questions.

Without a terminal it aborts instead of waving the defaults through — a
question nobody sees must not be silently answered "yes" when files are
renamed behind it. For demonstrations and tests there is `--batch` as an
explicit opt-in.

## Status

The feature set of the original is covered, plus four interfaces (command
line, guided mode, GTK 4, web) in three delivery forms. 1210 tests, each layer
checked at its own level:

| Level | How it is tested |
|---|---|
| core, service layer | directly, without an interface |
| window logic | without a window, with a scripted input/output object |
| GTK 4 | window really built, under `xvfb-run` |
| web API | over HTTP with `TestClient` |
| web page | operated in WebKitGTK — clicks, input, dialogs |
| bundle | started with `env -i` and `PATH=/nonexistent`; GUI started from the AppDir |
| EC-3 parser | against `ffprobe` as an independent oracle |
| checksums | against a separate bit-by-bit CRC32 implementation |
| this README | against the command list, the module tree and the test count |

The last row has a reason: the head of the (German) README long reflected the
state of the first day, because text replacements silently failed to apply — a
replacement without a match reports nothing. `tests/test_readme.py` now checks
for both language versions that every command mentioned exists, every existing
command is mentioned, the module tree is correct and the stated test count is
current.

The fixes from the bug review for 0.22.1 and all changes since are listed
with cause and effect in [`CHANGE.md`](CHANGE.md) (German).

### From the first trial

Three pieces of feedback from the first real start of the AppImage:

* **The "Namen" (names) tab.** Directory and file patterns can now be changed
  in the interface, with a preview that updates while typing. The directory
  name can also be set **by hand**: a pattern without tags is taken
  literally, and the character rules still apply.
* **Notes and group news** have become multi-line. Before, they sat in a
  single-line input with substitute characters — unusable.
* **Fields were hidden.** Without a loaded template almost everything ends up
  in the "nicht verwendet" (not used) group, and that was collapsed. It now
  stays open as long as no template is loaded, and a hint explains what is
  missing without a template.

**The crash when changing a tag.** On every change of a value, the entire form
was rebuilt — while the changed input field still had the focus. GTK
destroyed the widget, whose focus controller then fired again and accessed
memory that had already been freed. The result was a crash, not an exception,
and therefore not a message either.

Two safeguards: a pure change of value no longer rebuilds the form at all —
groups and field widths do not change in that case anyway; only the origin
label is updated in place. And a field that still reports "leave" while being
torn down writes nothing any more. Both paths are tested.

In addition: exceptions from event handlers are caught and appear as a red
message *and* on standard error. GTK would otherwise swallow them — the window
simply stood still without anyone learning why.

### From the second trial

* **Separate letter case.** Directory and files each have their own rule — in
  the scene the folder is capitalised and the files are lower case.
  `--case-dir` and `--case-file`, in the interface two drop-downs.
* **Prefix for all companion files.** `--prefix-all` includes `.sfv` and
  `.m3u`; without the option the original behaviour remained (only `.nfo` and
  images). Until then, SFV and M3U built their names themselves and did not
  know the prefix rule at all.
* **Images** in the release folder are detected and renamed along with the
  rest, with the same stem as the other companion files. The preview names the
  image found.
* **Save as default.** A button in the header bar writes template, patterns,
  group, letter case and prefix to `~/.config/mp3releaser/config.toml`. On the
  next start everything is set — crucial for a demonstration. Saving merges
  into the existing file; hand-maintained sections such as `[tags]` are kept.
* **A single click opened the folder.** `GtkListBox` triggers `row-activated`
  on a single click by default. Now a click selects and a double click opens.

### From the third trial

* **Directory capitalised, files lower case.** The interface default is now
  `capitalize` for the folder and `lower` for the files:
  `Die_Aerzte-Ein_Album-CDDA-2026-GRP` with `01-die_aerzte-erster_titel.flac`
  inside.
* **Underscores are word boundaries.** In Python, `_` counts as a word
  character — without special handling `der_artist` became a single word and
  thus `Der_artist`. After the rule chain, however, the words look exactly
  like that.
* **Acronyms stay as they are**, up to four characters: `CDDA`, `WEB`, `GRP`,
  `DJ`. Longer ones are normalised so that `REMIXED` does not remain in
  capitals for good.
* **Companion files follow the file letter case**, not the directory's. They
  are files — a folder may be capitalised and the `.nfo`, `.sfv`, `.m3u` and
  image inside it still consistently lower case:

```
Der_Artist-Das_Album-2026-GRP/
    00-der_artist-das_album-2026-grp.jpg
    00-der_artist-das_album-2026-grp.m3u
    00-der_artist-das_album-2026-grp.nfo
    00-der_artist-das_album-2026-grp.sfv
    01-der_artist-titel_1.flac
    02-der_artist-titel_2.flac
```

### From the fourth trial

* **`00-` is the default**, for all companion files. It can be switched off
  with `--no-prefix` and restricted to `.nfo` and images via
  `prefixed_suffixes` (configuration: `prefix_all = false`).
* **Format marker in the folder name.** The new naming tag `#Fmt` inserts a
  marker before the year, derived from what the scanner found:

  | detected | marker | folder |
  |---|---|---|
  | MP3 | none | `der_artist-das_album-cdda-2026-grp` |
  | FLAC | `FLAC` | `der_artist-das_album-cdda-flac-2026-grp` |
  | AAC | `AAC` | `der_artist-das_album-cdda-aac-2026-grp` |
  | EC-3 with JOC | `ATMOS` | `der_artist-das_album-cdda-atmos-2026-grp` |

  MP3 is the implicit normal case and gets no marker — that is how the scene
  handled it too. Atmos trumps the container format: an EC-3 file with JOC is
  an Atmos release to the listener, not an EAC3 release. If the marker is
  missing, no double separator remains; the `collapse` rule takes care of
  that.

### What the fifth pass revealed

* **One default for all interfaces.** It was scattered: the library said
  "lower case for both", the drop-down on the desktop showed "capitalize" and
  the web interface used something else again. Now
  `service.naming_from_config()` provides it in one place, and a test compares
  desktop and web field by field.
* **Display and reality.** The letter-case drop-downs were preset instead of
  reading the state — they showed "capitalize" while "lower" applied.
* **Typos in the pattern.** `#Quatsch` survived the rule chain and ended up
  verbatim in the name. Unknown tags are now reported.
* **Empty directory pattern.** It targeted the *parent* directory. The
  collision check happened to catch it, because the parent always exists. It
  is now rejected explicitly.
* **Names tab on the web as well.** Patterns, group and preview were only
  reachable on the desktop, although the logic is shared.

### What the sixth pass revealed

* **Three places bypassed the default.** `service.build()`,
  `service.process()` and the guided mode fell back to the library default
  without a profile — so they named things differently from every interface.
  A test now checks that no `NamingProfile()` remains there.
* **Bitrate warning for lossless formats.** FLAC has a different bitrate for
  every file; the "different bitrates" message appeared for every FLAC release
  and was pure noise. It now only applies to lossy formats. MP3 files encoded
  with ABR count as variable as well.
* **Overlong paths.** A path component beyond 255 characters made the
  operating system throw — on the web a server error with a traceback instead
  of a message. It is now rejected beforehand.
* **Control characters in the NFO.** A null byte from a broken tag survived
  into the output and would have destroyed the column alignment. File names
  were already protected, the NFO was not.

Cross-checked without findings: all sixteen commands, the audio layer with
damaged files of every format, the SKL renderer with degenerate templates
(1000 tracks, tags without room, only continuation lines) and a second `build`
run on the same release.

### From the seventh trial

Special characters from titles ended up unchanged in file names. The new rule
`alnum` keeps only letters, digits and separators; everything else becomes a
separator. Apostrophes disappear entirely, otherwise `Don't` would become
`don_t`.

It runs **after** `transliterate` — first `ä` becomes `ae`, then filtering
happens. In the opposite order the umlaut would vanish without a trace.

**For names only, not for tags.** In the files, commas, brackets and umlauts
are preserved; they belong there. One test keeps both side by side (folder,
file, tag):

```
Ordner   Die_Aerzte-Ein_Album_Deluxe_Teil_2-FLAC-2026-GRP
Datei    02-die_aerzte-rocknroll_live_koeln.flac
Tag      'Die Ärzte' | 'Ein Album (Deluxe), Teil 2' | "Rock'n'Roll (Live @ Köln)"
```

This revealed a follow-up bug: a special character directly in front of a
pattern hyphen swallowed it — `…(Mix)-CDDA…` became `…mix_cdda…`. When a run
of separators meets, the hyphen now wins, because it separates the components
in the pattern.

### What the eighth pass revealed

* **Backslashes in the M3U.** The original ran on Windows and wrote
  `CD1\01-….flac`. On Linux no player finds that. Forward slashes are now the
  default; `--m3u-windows-paths` restores the old behaviour.
* **Pattern field and reality.** Setting the directory name by hand changes
  the pattern — the input field above it kept showing the old one.
* **The dupe check did not know the new formats.** `ATMOS`, `EAC3`, `ALAC`,
  `OPUS` and `MPC` did not count as format information, so a FLAC and an Atmos
  version of the same album counted as different releases.

Cross-checked without findings: the content of all generated files for a
two-disc release with umlauts (NFO in CP437, SFV with audio CRC, super M3U,
`verify` reports "2 ok" per disc), a release with a single untagged file, a
source folder with a comma in its name, and a run over sixty files.

### What the ninth pass revealed

* **Truncated track titles were not reported.** `overflows()` only knows the
  header data. Whether a long title wraps or gets lost depends on whether the
  template has a continuation line — that is now shown below the preview.
* **Two cryptic messages.** `metrics --compare` did not name the file when the
  JSON was broken, and a `KeyError` brought its quotation marks along:
  `Fehler: 'unbekannte Namensregel: …'`.

Cross-checked without findings: empty titles, titles consisting only of
special characters, duplicate track numbers (the collision is detected), disc
folders with spaces in their names, the preview for compilations and
multi-disc releases, and whether the overflow warning matches the actually
rendered text — with 200-character values the NFO stays exactly 78 columns
wide.

### What the tenth pass revealed

* **Unusable input became program errors instead of findings.** `check` on a
  directory without audio files aborted with exit code 2 instead of delivering
  a report with one error. Now it is a finding about the release, not an error
  of the program.
* **A binary file counted as a template** — with four notes about missing
  tags. A file without a single tag is now an error, and an unusual extension
  a remark.
* **Parity.** Checking and undo existed only on the command line and half on
  the desktop. Both now live in `uistate` and are available in all three
  interfaces — on the desktop as buttons, on the web via `/api/check` and
  `/api/undo`.

Cross-checked without findings: undo after deleting a file (detected and
refused; `--force` reverts what it can), undo of a multi-disc run, two stacked
runs in the log and a failed plan that logs nothing.

### What the eleventh pass revealed

* **In the service, one user could undo another user's rename.** The log
  exists once on the server and is shared by all sessions. Bernd saw in the
  log what Anna had renamed — including the release name — and could revert it
  with one click. Reproduced with two clients against the same service.

  Now every session remembers which entries it created itself, and in the
  service it may only see and undo those. On your own computer the shared log
  remains: there you should also be able to undo what the command line did.
  Since 0.28.7, "its own" includes what the same browser did in an earlier
  session.

  For the presentation this is a tangible case: the same function is harmless
  on your own computer and an intrusion in the shared service. The difference
  is not in the function's code, but in who owns the place where the state
  lives.
* **Undoing tags left traces.** The values came back, but an ID3v1 block
  created by the tag run remained — as did APEv2 and Lyrics3v2. For MP3 the log
  now records which blocks existed before, and the undo removes the others.

* **Folders mounted read-only were written to.** `:ro` in `RELEASER_MOUNTS`
  was part of the mount point's description but was not checked before
  renaming, tagging and creating files. In a real container the kernel would
  have refused — in the middle of the operation, with a system error. Now
  previews remain allowed, execution is blocked, and the status line says "nur
  lesend" (read-only).

Cross-checked without findings: undoing tags for MP3, AAC, Ogg and FLAC — each
exactly the original state, including the total `3/12` — and the audio CRC is
unchanged after writing and undoing.

### While building the standard template

* **The build script used a stale bundle.** `build.sh appdir` only built the
  single file if there was none. An old one stayed around — the AppImage then
  did not know `check` and `undo`, although the source had long had them. Now
  it rebuilds as soon as a source file is newer than the bundle, and
  `releaser --version` tells you which version you have.
* **A skipped test was outdated.** The bundle's end-to-end test had not run
  here for weeks, because no bundle had been built. It therefore never saw the
  changed default for letter case — it still expected the lower-case folder.
  Skipped tests rot unnoticed; an additional test now checks that the bundle
  knows every command of the source.

### The tests and the user directory

With tag undo, every test that sets tags wrote an entry into the undo log —
the real one, under `~/.local/state`. One test run left seventeen entries, and
a subsequent `releaser undo` would have touched test files instead of your own
releases. In addition, the interface tests depended on what had last been
saved as the default.

`tests/conftest.py` now redirects `XDG_STATE_HOME` and `XDG_CONFIG_HOME` into a
throw-away directory for every test. One test checks that the redirection
takes effect.

### From the twelfth trial

* **File names by hand.** The rule chain turned "Los Marañones I - Nattern
  Narren" into `los_maranones_i-nattern_narren` — `_-_` was meant. In the
  "Namen" tab every file name can now be overwritten individually, in the
  AppImage as well as on the web (see [Naming scheme](#naming-scheme)).
* **Two sources instead of one.** "Quelle" appeared under "in the template"
  and under "in the directory name" — and was the same field: a change in one
  group showed up in the other. Now they are two independent fields; `#Source`
  in the name patterns reads "Quelle (Name)".

### From the thirteenth trial

* **"Save as default" had no effect.** The settings were written, but the
  AppImage, started by double click without arguments, never read the
  configuration: `run()` then built an empty state. Only `releaser gui` loaded
  it. On top of that, the confirmation went into the collapsed message list —
  a click showed nothing. Now both ways start the same, and a window confirms
  the save (see [Save as default](#save-as-default)).
* **The folder is saved as well.** The file list opens the last saved folder
  at start.
* **Release date from the system clock.** An empty release date is pre-filled
  with today's date when a release is read (`2026-09-28`, origin "aus der
  Systemzeit"). An existing value is kept; `[build] release_date_format` sets
  the format, `""` turns it off. Command line, desktop and web enter the same
  date.
* **FLAC version.** For MP3 the encoder came from the LAME header; for FLAC
  only an `ENCODER` tag was read — which the reference encoder does not
  write. Its version is in the vendor string (`reference libFLAC 1.4.3
  20230623`) and now shows as `FLAC 1.4.3`.
* **Where is the configuration?** For the container there was no answer: the
  image contained none, and `docker-compose.yml` mounted none. Now it lives in
  `config/mp3releaser/config.toml`, and the service names the file it reads
  at start (see [Settings in the container](#settings-in-the-container)).
  `releaser config` also left out the `[gui]` section and, without a file,
  did not say where it had looked.

### From the fourteenth trial

* **Group as typed.** The directory's letter case turned the group "GRP" into
  "grp". Now it appears in the directory name as typed; the files inside keep
  their letter case (see [Naming scheme](#naming-scheme)).
* **One button for the finished release** instead of "Tags", "Umbenennen"
  and "Dateien erzeugen" — on the desktop, on the web and on the command line
  as `releaser release` (see [One button](#one-button-make-the-release)).
* **NFO preview with block graphics.** If the font lacked the block
  characters, lines shifted; gaps remained between lines. The preview now
  draws on a fixed grid (see [NFO preview](#nfo-preview)).
* **0.25.0 did not start on Debian 13.** With the new NFO preview,
  PyInstaller put Pango, HarfBuzz and Graphene from the build system (Ubuntu
  24.04) into the bundle. On Debian 13 the system's GTK then loaded the old
  Pango from the bundle, and the start aborted with `undefined symbol:
  pango_font_description_set_features`. 0.25.1 leaves GTK's text layout and
  its typelibs out; the release workflow now also starts the AppImage in a
  fresh Debian 13 (see [Delivery as a bundle](#delivery-as-a-bundle)).
* **0.25.1 did not start on Debian testing** — this time the bundle brought
  GLib 2.80, and Debian testing's GTK 4.24 needs `g_sort_array` from GLib 2.82
  via GStreamer. Even `--help` aborted, because the command line checks the
  interface when loading. 0.25.2 takes GLib from the system, also looks for
  typelibs where Fedora keeps them — the interface never started there — and
  starts it before every release on Debian 13, Debian testing, Fedora and
  Arch.

### From the fifteenth trial (container)

* **Letter case on the web.** The web interface lacked the choice the
  desktop has had for a long time: directory and files stayed at the default.
  The "Namen" tab now offers "as typed", "lower", "UPPER" and "Capitalised"
  for both, plus the "00-" prefix.
* **Tab between fields.** Every server response rebuilt the form; tabbing
  into the next field lost the cursor there and whatever had been typed in
  the meantime. The fields are now updated in place, and Tab moves from field
  to field instead of stopping on the group headers.
* **Saving in the container.** The configuration is mounted read-only there.
  "Als Standard" now writes to a file of its own in the `settings` volume,
  which lies on top of the configuration (see
  [Settings in the container](#settings-in-the-container)).
* **Packages.** A freshly built image has all runtime packages at their
  latest versions; only the base image's `pip` was old and had known
  vulnerabilities. The build now upgrades it (see
  [Keeping the container's packages current](#keeping-the-containers-packages-current)).

### From the sixteenth trial (container, Atmos album)

* **NFO without block graphics.** A single character CP437 does not know —
  typographic apostrophe `’`, `™`, Japanese in a title — sent the *whole* NFO
  through the ASCII conversion. That dropped every character above 127,
  including the template's frame and block graphics (`█▓▒░╔═╗`). 0.27.0 only
  replaces the single character (`’` → `'`, `™` → `TM`, otherwise `?`);
  decomposed umlauts from macOS names are composed first (since 0.28.5 the
  .nfo spells umlauts out, and .sfv/.m3u name files exactly as on disk). The
  same applies to .sfv and .m3u.
* **Result window with only "Cancel".** After "Create release" the summary
  window stayed open offering only "Cancel" (Abbrechen), although there was
  nothing left to cancel. Messages (created, checked, saved) now have a
  single "OK" button in the web interface, focused so Enter closes it. Plans
  keep "Cancel" and "Run".
* **Output folder.** The wish was to move the finished release into a folder
  of its own. 0.27.0 does that as the last step of "Release erstellen" (see
  [Output folder](#output-folder)) — checked beforehand, across volume
  boundaries, and undoable with `↶`.

### Review before 0.27.0

The complete code went through once more; every finding comes with a test
that fails against the old state:

* **CUE image:** got the title and number of the last track as tags and the
  name of the first track as file name — after that the CUE no longer
  matched. See [CUE sheets](#cue-sheets).
* **MP3 and EC-3 without tags:** the reader set the whole file name as the
  title; `01 - Intro.mp3` got the title "01 - Intro", origin "tag". Now the
  scanner derives it as for FLAC: "Intro".
* **Catalogue number as file name:** went into the SFV and M3U names
  unfiltered; `ABC/001` aborted the build.
* **Paths going out:** messages with real paths reached the browser (see
  [What goes out](#what-goes-out)).
* **File list after renaming:** still showed the old folder name; clicking it
  led nowhere.
* **Desktop:** three fields checked focus on the `Gtk.Entry` instead of its
  inner text field — so the check was always false.

### From the seventeenth trial (container)

* **No way back to the roots.** After closing and reopening the page, the
  file list still stood in the last folder shown, which no longer existed.
  0.27.1 compares with the disk on reopening and leads out of vanished
  folders to the nearest existing one (see
  [Folders that no longer exist](#folders-that-no-longer-exist)).
* **Stuck anyway — and a button to the roots.** The rebuild ran from a
  checkout only updated with `git fetch`; the container still held the old
  code, and the interface showed its version nowhere. 0.27.2 shows it in the
  header, adds "⌂ Wurzel" and also compares on returning to the tab. The
  instructions now say `git pull`.
* **Output folder walked through in the container** (0.27.3): real image from
  `main`, inbox and output as separate volumes, `archiv` read-only. Moving,
  the SFV afterwards, undo and the saved setting across a restart worked.
  Found: a rejected output folder ("archiv") stayed in its field as if it
  were set — now every field shows what the service accepted after Enter.
* **AppImage walked through** (0.27.4): command line without Python on the path
  and the interface on a fresh Ubuntu 24.04 with GTK 4.14, operated by mouse —
  loading, collision in the output folder, making a release across a file
  system boundary, undo, "⌂", folder chooser. Found: a CUE image without a year
  tag did not get the year from `REM DATE`; on the desktop `/` had no name at
  the top level, "Erzeugt: …" stayed after undo, the window title named no
  version, and the letter case read "capitalize" instead of the web's
  "Wörter Groß".
* **AppImage walked through further** (0.27.5): E-AC-3 5.1 in M4A and as a raw
  stream, AAC, Ogg, Opus, guided mode, `web`, on the desktop fields, the NFO
  tab, "Prüfen", "Als Standard". Found: a character CP437 lacks that becomes
  several ("™" → "TM") was only replaced when writing — the line was one
  column too wide, the frame jumped, and the preview differed from the file.
  Now the renderer replaces before aligning.
* **Container variants walked through** (0.27.6): output folder in the same
  volume (`eingang/fertig`) and nested (`ausgang/2026`), 1 GB across a mount
  point (1.4 s, the service kept answering), two sessions with separate undo —
  all fine. Found: an output folder owned by root only showed up when moving —
  tags, renaming and companion files were already done. Now "Release
  erstellen" checks the actual write permissions (output, release folder,
  files) beforehand, and entering the output folder already says what is
  missing.
* **Compilations and splits** (0.28.0): on a compilation with album artist
  "Various Artists" the per-track artists were lost, and "Release erstellen"
  wrote "Various Artists" into every track. Now they stay, and the Artist
  field switches between VA, split (`A / B / C` → `A__B__C`) and normal (see
  [Compilations and split releases](#compilations-and-split-releases)).
* **Container and AppImage tried with 0.28.1**: all formats, compilation,
  splits with two and three artists (also entered by hand), collision,
  missing write permissions — all fine. Found: after undo the list jumped to
  the roots instead of staying in the input folder where the release lay
  again. 0.28.2 stays there (see [Undo](#undo)).
* **Container tried with 0.28.2**: everything fine as before, `↶` stays in
  the input folder. Found: after a complete undo the created `.nfo`, `.sfv`
  and `.m3u` were still in the folder — with the name of the finished release
  and references to files that no longer existed. 0.28.3 removes them too
  (see [Undo](#undo)).
* **Code review after 0.28.3** — five findings, all fixed in 0.28.4: since
  0.28.1 the doubled split separator also hit ordinary releases when the space
  character was "-" or "." (`band-das-album--2026-GRP`, `warten...mp3`). `↶`
  refused to undo as soon as the list showed a read-only mount — what counts
  now is what the undo touches. In the web, two requests of one session ran at
  the same time (double click on "Release erstellen"). The shared undo log was
  written without a lock and not in one piece. On the desktop, a rejected
  output folder stayed in the field and the message came twice.
* **Code review after 0.28.4**, this time every module — all findings fixed in
  0.28.5, the list is in `CHANGE.md`. The most important ones: writing tags
  also overwrote fields that were already right (the date `2026-03-14` became
  `2026`, of two artists one was left) without the preview showing it. If the
  tags in both CD1 and CD2 said "disc 1", the two became one disc. A directory
  name set by hand also applied to every further release. On the desktop,
  tabbing through the form put a just-changed artist back, and changing a
  pattern or the output folder and then clicking "Felder" froze the program. In
  the web, a
  single symlink leading out of the mount, or a file name in an old encoding,
  made the whole folder inaccessible.
* **AppImage tried with 0.28.5**: command line and desktop fine. Found: when
  switching back to "Felder", the list jumped to its end. Since 0.28.6 every
  tab opens the way it was left — same position, cursor in the same field.
* **Container tried with 0.28.6**: eight releases in all formats to the output
  folder and back, fine. Found: after a restart of the container, `↶` no longer
  knew the earlier runs. 0.28.7 recognises the browser and keeps the log in the
  volume (see [Undo](#undo)).
* **External review of 0.28.7** — 27 findings, each one reproduced, all real, all
  fixed in 0.28.8. The list is in `CHANGE.md`. The most serious ones: swapping
  names cost a file when the run was aborted or undone. When moving between two
  drives, a failed run could delete another run's folder. And of two windows
  sharing a session, one confirmed what the other had planned.
* **AppImage tried with 0.28.8**: command line and desktop fine. Found: undoing
  everything with `↶` while no release was loaded left the whole input folder
  loaded as one release, and "Release erstellen" would have tagged and renamed
  all releases in it together. Since 0.28.9 `↶` only reloads what was loaded
  before, and a mounted folder can no longer be renamed or moved itself.
* **Container tried with 0.28.9**: ten releases to the output folder and back, a
  name already taken, missing permissions, two browsers at once, a crash in the
  middle of copying — fine. Found: a link inside the release pointed nowhere
  after renaming and blocked `↶`, and after the crash the partial copy stayed
  forever, invisible in the interface. Both fixed in 0.28.10.
* **AppImage 0.28.10 tried out**: eleven releases by command line and interface
  to a second drive and back, plus a name already taken, a full drive and a
  crash in the middle of copying — fine. Found: with a relative path
  (`release album`) links holding a full path did not follow along, and
  `release .` failed when renaming. Fixed in 0.28.11.

### What is open

* **Musepack** is read and written but only tested on a synthetic file header
  — ffmpeg cannot create MPC.
* **Atmos (JOC)** is only tested against synthetic sync frames; ffmpeg's EC-3
  encoder does not produce JOC.
* **Three assumptions about the SKL engine** (see "Assumptions made") have not
  yet been verified against real reference NFOs.
* **The container measurement** in the comparison table is estimated until
  `docker compose` has run once.
