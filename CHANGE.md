# Änderungen – 0.28.11: Relative Pfade auf der Kommandozeile

Stand: 25.12.2026 · Version 0.28.10 → **0.28.11**

Das AppImage 0.28.10 durchgespielt: elf Releases über Kommandozeile und
Oberfläche auf ein zweites Laufwerk und zurück, dazu die Störfälle. In Ordnung
bis auf Kleinigkeiten, alle ohne Datenverlust. Weboberfläche und Desktop
arbeiten immer mit vollen Pfaden; dort war nur die Anzeige der Vorlage betroffen.

| | 0.28.10 | 0.28.11 |
|---|---|---|
| `release album`, darin eine Verknüpfung mit vollem Pfad | zeigt nach dem Umbenennen ins Leere | zieht mit, wie bei `release /musik/album` |
| `release .` im Ordner des Releases | bricht beim Umbenennen ab, Tags schon geschrieben | geht, auch mit `--output-dir ../fertig` |
| Vorlage in der Bestätigung nach „Als Standard“ (AppImage) | `/tmp/.mount_…/standard.skl` | `standard.skl (mitgeliefert)` |

## Änderung

* **Beim Einlesen wird der Pfad des Releases voll ausgeschrieben**, ebenso der des
  Ausgabeordners. `..` löst dabei das System auf; am Text gekürzt käme hinter
  einer Verknüpfung ein anderer Ordner heraus.
* **Verknüpfungen mit vollem Pfad ziehen auch dann mit**, wenn das Release über
  einen verknüpften Ordner angegeben ist (`/home` → `/var/home`). Ihre
  Schreibweise bleibt.
* **Die mitgelieferte Vorlage erscheint so, wie sie gespeichert wird**, auch in der
  Zeile `Vorlage: …` von `release`. Eigene Vorlagen stehen weiter mit vollem Pfad
  da.
* `release` nennt den Ordner am Ende (`Ordner: …`) jetzt immer mit vollem Pfad.

Unverändert: Beim Verschieben in den Ausgabeordner ziehen Verknüpfungen mit
vollem Pfad nicht mit. Nach `↶` stimmen sie wieder.

## Tests

| | vorher | nachher |
|---|---|---|
| Tests | 1200 | 1210 |
| `pyflakes` | sauber | sauber |

* `tests/test_service.py`: `release` aus fünf verschiedenen Ordnern heraus, mit und
  ohne Ausgabeordner, und zurück; `..` hinter einer Verknüpfung.
* `tests/test_undo.py`: Verknüpfungen mit vollem Pfad, das Release voll, relativ
  und über einen verknüpften Ordner angegeben.
* `tests/test_gtkui.py`: Anzeige der Vorlage im AppImage und mit eigener Vorlage.

---

# Änderungen – 0.28.10: Verknüpfungen und Reste eines Absturzes

Stand: 25.12.2026 · Version 0.28.9 → **0.28.10**

0.28.9 im Container durchgespielt: zehn Releases in den Ausgabeordner und
zurück, belegter Name, fehlende Rechte, zwei Browser gleichzeitig, Absturz mitten
im Kopieren. Alles in Ordnung bis auf zwei Randfälle, beide ohne Datenverlust.

| | 0.28.9 | 0.28.10 |
|---|---|---|
| `folder.jpg` ist eine Verknüpfung auf `cover.jpg`, das Release wird umbenannt | zeigt danach ins Leere | zieht mit |
| `↶` danach | verweigert („nicht mehr vorhanden“), ältere Releases dahinter nicht mehr erreichbar | geht, die Verknüpfung steht wieder wie vorher |
| Absturz beim Kopieren in den Ausgabeordner | halbe Kopie `.mp3releaser-…` bleibt für immer | der nächste Lauf räumt sie weg |

## Änderung

* **Verknüpfungen ziehen mit**, wenn sie auf etwas im Release zeigen, auf Dateien
  wie auf Ordner. Was hinauszeigt oder schon vorher ins Leere ging, bleibt, wie es
  ist. Scheitert das Umbenennen, stehen auch die Verknüpfungen wieder wie vorher.
* **Eine Verknüpfung ins Leere hält `↶` nicht mehr auf.** Damit lassen sich auch
  Läufe aus älteren Fassungen zurücknehmen, die daran hingen.
* **Halbe Kopien verschwinden**, sobald ein Release wieder in denselben Ordner
  kopiert wird und an ihnen eine Stunde lang nichts mehr geschah. Verloren geht
  dabei nichts: Das Original wird erst gelöscht, wenn die Kopie fertig ist und
  ihren Namen hat.

Beim Verschieben ziehen Verknüpfungen mit vollem Pfad (`/data/eingang/…`) nicht
mit. Nach `↶` stimmen sie wieder.

## Tests

| | vorher | nachher |
|---|---|---|
| Tests | 1192 | 1200 |
| `pyflakes` | sauber | sauber |

* `tests/test_undo.py`: Verknüpfungen in alle Richtungen, hin und zurück, mit
  einem Fehler an jeder Stelle; Protokolleinträge aus älteren Fassungen.
* `tests/test_output.py`: Welche Reste verschwinden und welche nicht – Dateien,
  die beim Umbenennen auf ihren neuen Namen warten, heißen ähnlich und sind
  Originale. Dazu: Wird eine laufende Kopie doch weggeräumt, bleibt das Original.
* Einmalig, nicht im Projekt: 11 600 zufällige Ordner mit Verknüpfungen, davon
  3600 mit einem Fehler unterwegs – ohne Abweichung.

---

# Änderungen – 0.28.9: ↶ lädt nicht mehr den ganzen Eingang

Stand: 25.12.2026 · Version 0.28.8 → **0.28.9**

Gefunden beim Durchspielen des AppImage 0.28.8, vorhanden aber schon länger, in
Web und Desktop: Wer ein Release mit `↶` ganz zurücknahm, ohne dass eines
eingelesen war (etwa nach einem Neustart), hatte danach den **ganzen
angezeigten Ordner** als ein einziges Release geladen. „Release erstellen“ gab
dann allen Releases im Eingang gemeinsame Tags und neue Dateinamen und benannte,
wo die Rechte reichten, sogar den Eingangsordner um.

**Ursache.** Nach der Rücknahme von Tags wird das Release neu eingelesen, damit
die Felder den Stand der Dateien zeigen. Ohne eingelesenes Release nennt
derselbe Pfad aber den Ordner, den die Liste zeigt.

| | 0.28.8 | 0.28.9 |
|---|---|---|
| `↶` für Tags, nichts eingelesen | liest den angezeigten Ordner ein | liest nichts ein |
| `↶` für Tags, ein **anderes** Release eingelesen | liest es neu ein, Eingaben weg | lässt es, wie es ist |
| `↶` für Tags, dieses Release eingelesen | liest es neu ein | unverändert |
| „Release erstellen“ oder „Umbenennen“ für einen eingehängten Ordner selbst (`eingang`) | taggt und benennt alles darin um | abgelehnt, mit Hinweis; geändert wird nichts |

Einlesen und ansehen lässt sich ein eingehängter Ordner weiterhin. Ist genau
ein Release eingehängt und heißt der Ordner schon richtig, geht auch „Release
erstellen“ – nur in einen Ausgabeordner verschieben lässt er sich nicht.

## Tests

| | vorher | nachher |
|---|---|---|
| Tests | 1187 | 1192 |
| `pyflakes` | sauber | sauber |

* `tests/test_uistate.py`: `↶` ohne eingelesenes und mit einem anderen Release,
  eingehängter Ordner mit und ohne Ausgabeordner.
* `tests/test_web.py`: Nach Neustart und vollständiger Rücknahme ist nichts
  eingelesen.

---

# Änderungen – 0.28.8: Funde einer externen Durchsicht

Stand: 25.12.2026 · Version 0.28.7 → **0.28.8**

Eine externe Durchsicht von 0.28.7 meldete 27 Funde. Jeder ist an 0.28.7
nachgestellt; **alle 27 sind echt und behoben**. Beim Beheben kamen fünf
weitere dazu.

## Dateien und Rücknahme

| | 0.28.7 | 0.28.8 |
|---|---|---|
| **M01** Fehler nach einem Namenstausch (`01` ↔ `02`) | Das Zurückrollen überschrieb eine der Dateien – **Datei weg** | Hin- und Rückweg laufen über Zwischennamen; danach liegt alles, wo es lag |
| **M02** `undo` nach einem Namenstausch | verweigert | nimmt zurück |
| **M03** alter Name inzwischen vergeben | Release halb zurückbenannt | vorher geprüft, ganz oder gar nicht; überschrieben wird nie, auch nicht mit `--force` |
| **M04** `releaser rename album`, danach `undo` aus einem anderen Ordner | traf dort gleichnamige Dateien | Das Protokoll enthält vollständige Pfade |
| **M05** Verschieben zwischen zwei Laufwerken scheitert, während ein anderer Lauf denselben Namen belegt | löschte den Ordner **des anderen** | Kopiert wird in einen eigenen Zwischenordner, nur der wird aufgeräumt |
| **M06** erzeugte Datei lässt sich beim Zurücknehmen nicht löschen | Eintrag weg, Datei bleibt für immer | Der Eintrag bleibt, ein neuer Versuch ist möglich |
| **M07** Vorlage fehlt beim „Release erstellen“ | erst nach Taggen, Umbenennen und Aufräumen bemerkt | vorher gelesen, nichts geändert |
| **M08** `.nfo` geschrieben, `.sfv` scheitert | halbe Begleitdateien, `↶` kannte sie nicht | Der vorige Stand kommt zurück, samt überschriebener und aufgeräumter Dateien |
| **M23** CD-Ordner heißt wie das Release | Nach dem Umbenennen galt der CD-Ordner als Release | Das Protokoll kennt die Stufen Datei, CD, Release |
| **M24** Dienst und Kommandozeile schreiben gleichzeitig | Ein Eintrag ging verloren | Sperre über Prozesse hinweg (`undo.json.lock`) |
| **M25** Datei inzwischen durch eine andere Aufnahme ersetzt | bekam die Tags der alten | Das Protokoll erkennt die Audiodaten; `undo` verweigert, `--force` überspringt |

## Tags

| | 0.28.7 | 0.28.8 |
|---|---|---|
| **M09** `undo` bei `2020-03-14` und zwei Artists | `2020`, ein Artist | Die Felder kommen zurück, wie sie in der Datei standen |
| **M10** `--no-totals` bei `TOTALTRACKS` | blieb stehen | wird mit ersetzt |
| **M11** APEv2 neu angelegt, sonst nichts zu ändern | nicht in der Vorschau, nicht zurückzunehmen | Zeile `APEv2` im Plan, steht im Protokoll |
| **M12** Titel ändern bei vorhandenem Lyrics3-Block | **Liedtext weg** | Der Block behält alles, was nicht geändert wird |
| **M13** `undo` bei ID3 und APEv2 mit verschiedenen Werten | APEv2 bekam die Werte aus ID3 | je Block gesichert |
| **M14** FLAC mit `DESCRIPTION` | nach jedem Lauf wieder „Kommentar entfernen“ | Der zweite Lauf findet nichts mehr |
| **M22** „Release erstellen“ mit gewünschtem APEv2, Felder stimmen schon | kein APEv2 | wird angelegt |

## Formate

| | 0.28.7 | 0.28.8 |
|---|---|---|
| **M15** leeres oder abgeschnittenes `.sfv` | „0 ok“ und bestanden | nicht bestanden, mit Zeilennummer; auch in `check` |
| **M16** fragmentierte `.m4a`, hinten beschädigt | „nur umgetaggt“ | fehlerhaft |
| **M17** `Mix.CUE` | übergangen | gelesen |
| **M18** CUE ohne Tracks | nahm die Audiodatei aus dem Release | gemeldet und übergangen |
| **M19** CUE mit einem einzigen Track | umbenannt, Verweis kaputt | behandelt wie jedes CUE-Image |
| **M20** `#01.flac` in der `.m3u` | galt als Kommentar | `./#01.flac` |
| **M26** `東京-夜明け-GRP` in der Dupe-Prüfung | nie ein Treffer | wird gefunden; Umlaute zählen mit |
| **M27** abgeschnittener letzter EC-3-Frame | zählte als ganzer | zählt nicht, mit Warnung |

## Weboberfläche

* **M21 – zwei Fenster, ein falsches Album.** Zwei Fenster desselben Browsers
  teilen sich eine Sitzung. War im ersten noch „Tags schreiben“ für Album A
  offen und im zweiten Album B geladen, schrieb die Bestätigung im ersten **auf
  Album B**. Jetzt schickt der Dialog mit, welchen Plan er zeigt; passt er nicht
  mehr, geschieht nichts, und die Meldung sagt es. Dasselbe gilt für
  „Umbenennen“, „Release erstellen“, „Dateien erzeugen“ und die Eingabefelder.

## Außerdem gefunden

* `--id3v2 3` schrieb das Jahr in ein Feld, das es in ID3v2.3 nicht gibt
  (`TDRC`); ältere Abspieler zeigten keines. Jetzt `TYER` und `TDAT`.
* Beim Wechsel zwischen ID3v2.3 und 2.4 änderten sich Felder, die nicht im Plan
  standen; `undo` stellt jetzt auch die Fassung wieder her.
* Ein APEv2-Block von genau 131 Bytes wurde für ID3v1 gehalten: In `APETAGEX`
  steht `TAG`.
* Reichte der Platz im Ausgabeordner nicht, zeigte die Meldung eine
  Python-Liste aller Dateien. Jetzt: Grund, erste Datei, Zahl der übrigen.
* `↶` suchte bei vollem Protokoll (200 Schritte) sieben Sekunden nach dem
  nächsten Eintrag, jetzt anderthalb.

## Grenzen

* **Einträge aus älteren Fassungen** lassen sich weiter zurücknehmen, wissen aber
  nicht mehr als damals: Tags kommen zurück, wie die Vorschau sie zeigte, und eine
  ausgetauschte Aufnahme fällt nicht auf. Einträge mit relativem Pfad nimmt nur
  `--force` zurück.
* **Cover und andere Angaben über 64 KB**, die „Vorhandene Tags entfernen“ löscht,
  kommen nicht zurück. Die Vorschau warnt davor.
* **Fragmentierte `.m4a` in einem `.sfv` mit Audio-CRC von 0.28.7 oder älter**:
  Nach einem Umtaggen gelten sie als fehlerhaft, denn der alte Wert beschreibt
  nur den ersten Block.
* Wer die Audiodaten selbst ändert (etwa mit `mp3gain`), hat für das Protokoll
  eine andere Aufnahme.
* **Zwei Fenster** teilen sich weiterhin eine Sitzung. Nebeneinander an zwei
  Releases arbeiten geht mit zwei Browsern oder einem privaten Fenster.

## Tests

| | vorher | nachher |
|---|---|---|
| Tests | 1090 | 1187 |
| `pyflakes` | sauber | sauber |

* `tests/test_review_files.py`, `test_review_tags.py`, `test_review_formats.py`,
  `test_review_workflows.py`: die Prüffälle der Durchsicht, dazu eigene. Gegen
  0.28.7 schlagen sie fehl. M21 brauchte dort einen Browser und wurde meist
  übersprungen; hier läuft er über die Schnittstelle.
* `tests/test_undo.py`: Ein Test erwartete im Protokollordner genau eine Datei;
  jetzt liegt die Sperrdatei daneben.
* Einmalig, nicht im Projekt: 24 000 Umbenennungen mit einem Fehler an jeder
  möglichen Stelle, 6192 Kombinationen von Tags, Formaten und Einstellungen, hin
  und zurück – ohne Abweichung.
* Im Container: Releases aus 0.28.7, Update auf 0.28.8, weitere dazu, alles
  mit `↶` zurück; volles Ziellaufwerk; zwei Fenster. Der Desktop unter Xvfb.

---

# Änderungen – 0.28.7: ↶ überdauert Pause, Neustart und Neubau des Containers

Stand: 25.12.2026 · Version 0.28.6 → **0.28.7**

0.28.6 im Container durchgespielt: acht Releases in den Ausgabeordner und
zurück, in Ordnung. Nach einem Neustart aber sagte `↶` „Nichts rückgängig zu
machen“, obwohl alle Läufe im Protokoll standen: Die Weboberfläche nahm nur
zurück, was die *laufende Sitzung* getan hatte, und die endet mit dem Neustart
– und nach einer Stunde Pause. Mit einem Neubau war auch das Protokoll weg.

| | 0.28.6 | 0.28.7 |
|---|---|---|
| eine Stunde Pause | `↶` leer | geht weiter |
| `docker compose restart` | `↶` leer, nur noch über die Kommandozeile | geht weiter |
| Neubau (`up -d --build`) | Protokoll weg | geht weiter |
| anderer Nutzer | sieht nichts davon | sieht nichts davon |

## Änderung

* **Der Browser bekommt eine Kennung** – eine Zufallszahl im Cookie
  `releaser_browser` (ein Jahr, für Skripte unsichtbar). Das Protokoll merkt
  sich zu jedem Lauf deren SHA-256-Fingerabdruck. Allen alles zu zeigen, wäre
  einfacher gewesen, hätte aber zurückgebracht, was früher behoben wurde: dass
  einer zurücknimmt, was ein anderer getan hat.
* **Das Protokoll liegt im Volume `settings`**, neben den Einstellungen. Gelöst
  im Image (`XDG_STATE_HOME`) – eine angepasste `docker-compose.yml` muss
  nichts nachtragen. Dort ist nur die Kommandozeile (`cli`) jetzt auch
  schreibend eingehängt, weil sie dasselbe Protokoll führt.
* **Was nicht mehr da ist, wird übergangen** (Web und Desktop). Wer ein fertiges
  Release aus dem Ausgabeordner wegbewegt hatte, dem stand es als neuester
  Eintrag im Weg, und ältere waren nicht mehr erreichbar. Der Dialog nennt, was
  übergangen wurde.
* **Zurückgenommen wird genau, was der Dialog zeigt.** War ein zweites Fenster
  schneller, geschieht nichts, und die Meldung sagt es.
* Aufgehoben werden 200 statt 50 Schritte (ein fertiges Release sind vier).
* Lässt sich das Protokoll nicht schreiben, steht das im Startprotokoll des
  Dienstes und als Warnung nach dem Lauf. Vorher hieß es „Zurücknehmen mit ↶“,
  und `↶` kannte nichts.
* Nebenbei: Ein fremdes Cookie, das Pythons `SimpleCookie` nicht lesen mochte,
  setzte die Sperre gegen Doppelklicks außer Kraft (unter `localhost` teilen
  sich alle Dienste die Cookies). Gelesen wird jetzt wie in FastAPI selbst.

## Tests

| | vorher | nachher |
|---|---|---|
| Tests | 1070 | 1090 |
| `pyflakes` | sauber | sauber |

* `tests/test_web.py`: Release erstellen, Dienst neu starten, mit demselben
  Browser alles zurücknehmen – der Ordner ist wieder wie vorher; ein anderer
  Browser sieht nichts. Ablauf der Sitzung, Eigenschaften des Cookies,
  erfundene Kennungen, fremde Cookies.
* `tests/test_uistate.py`, `tests/test_undo.py`: verschwundene Releases,
  zweites Fenster, nicht schreibbares Protokoll.
* `tests/test_packaging.py`: Protokoll und Einstellungen im selben Volume. Der
  Test, der die Kommandozeile auf „nur lesen“ festlegte, ist angepasst.

---

# Änderungen – 0.28.6: Reiter öffnen sich, wie sie verlassen wurden

Stand: 25.12.2026 · Version 0.28.5 → **0.28.6**

Gefunden beim Durchspielen des AppImage 0.28.5, vorhanden aber schon länger:
Wer im Desktop auf „Namen“ oder „NFO“ und zurück auf „Felder“ klickte, fand die
Liste am Ende statt dort, wo er war, dazu nach rechts verschoben.

**Ursache.** Beim Klick auf einen Reiter reicht GTK den Fokus durch dessen
Felder und setzt ihn zuletzt auf die unterste Gruppe („nicht verwendet“); die
Liste scrollt dem Fokus nach.

**Änderung.** Während des Wechsels scrollt die Liste nicht mit. Danach steht
der Cursor wieder im selben Feld an derselben Stelle, auch eine Markierung
bleibt. Wurde das Formular inzwischen neu gebaut, bleibt die Stelle in der
Liste, der Fokus liegt auf dem Reiter. Mit Tab durch die Felder scrollt sie mit
wie bisher, und die Pfeiltasten wandern weiter durch die Reiter.

## Tests

| | vorher | nachher |
|---|---|---|
| Tests | 1069 | 1070 |
| `pyflakes` | sauber | sauber |

* `tests/test_gtkui.py`: Position, Feld und Cursor nach dem Wechsel; dasselbe
  mit neu gebautem Formular und mit der Tastatur. Gegen 0.28.5 schlägt er fehl.

---

# Änderungen – 0.28.5: Umlaute in der .nfo ausgeschrieben, Funde aus der Durchsicht

Stand: 25.12.2026 · Version 0.28.4 → **0.28.5**

## Umlaute in der .nfo

`ä` → `ae`, `ö` → `oe`, `ü` → `ue`, `ß` → `ss`; in groß geschriebenen Wörtern
groß (`ÜBER` → `UEBER`, `Übermut` → `Uebermut`). Neue Funktion
`text.expand_umlauts`, angewandt auf jeden eingesetzten Wert **vor** Umbruch
und Ausrichtung – aus einem Zeichen werden zwei, der Rahmen bleibt trotzdem
gerade. Vorschau und Datei sind gleich.

* Die Zähler an den Feldern (Web und Desktop), „wird abgeschnitten“ und die
  Tracktitel-Warnung rechnen mit der Länge in der .nfo.
* Unverändert: Tags und Eingabefelder, Adressen (`mueller.de` ist nicht
  `müller.de`), der feste Text einer eigenen Vorlage und andere Akzente (`é`).

## Funde aus der Durchsicht

Diesmal jedes Modul gelesen, nicht nur das Neue. Jeder Fund erst
nachgestellt, dann behoben:

| Fund | Folge vorher | Änderung |
|---|---|---|
| **Tag-Schreiben überschrieb Felder, die schon stimmten** | Aus dem Datum `2026-03-14` wurde `2026`, von zwei Artists blieb der erste – in der Vorschau stand davon nichts, und `↶` brachte es nicht zurück | Geschrieben wird nur, was die Vorschau nennt. Bei „vorhandene Tags entfernen“ und für neu entstehende Zusatztags weiterhin alles |
| **CD1 und CD2, in den Tags beide „Disc 1“** | Beide wurden zu einer CD mit doppelten Tracknummern, das Erzeugen der M3U brach ab | Widersprechen sich Ordner und Tags, gelten die Ordner, mit Hinweis. Erkannt werden auch „CD-1“, „CD1 - Titel“, „Disc 1 (Bonus)“ |
| **Verzeichnisname von Hand galt für alle weiteren Releases** | Das nächste Release hieß wie das vorige, und „Als Standard“ machte den Namen zum Muster | Er gilt für dieses eine Release; danach wieder das Muster, das auch gespeichert wird |
| **Desktop fror ein** | Muster, Gruppe oder Ausgabeordner geändert, dann auf den Reiter „Felder“ geklickt: Das Formular wurde neu gebaut, während GTK den Fokus dorthin gab – Endlosschleife, nur noch abzuschießen | Diese Eingaben ziehen im Formular nur die Werte nach, gebaut wird nichts |
| **Desktop: Tab stellte die Eingabe zurück** | Artist steht in mehreren Gruppen. Wer nach der Änderung durch die zweite Zeile ging, schrieb deren alten Wert zurück | Alle Zeilen eines Felds ziehen mit; geschrieben wird nur, was jemand geändert hat |
| **Desktop: Verzeichnisname galt nur nach Enter** | Tippen, dann „Release erstellen“ – und der Ordner hieß nach dem Muster | Gilt auch beim Verlassen des Felds, wie im Web |
| **Web: ein Symlink aus dem Einhängepunkt hinaus** | Der ganze Ordner ließ sich nicht öffnen | Der Link bleibt unsichtbar, der Ordner geht auf |
| **Dateinamen in alter Kodierung (Latin-1)** | „Internal Server Error“ im Web, das Tag-Schreiben brach ab | Sie erscheinen lesbar (`Für Elise`) und führen zur richtigen Datei |
| **SFV und M3U mit Namen, die CP437 nicht kennt** | `??.mp3` darin; die Prüfung meldete die Datei als fehlend | Dann wird die Datei UTF-8; gelesen wird beides |
| **M3U eines Samplers** | „VA - Titel“ vor jedem Track | Der Artist des Tracks. Ein CUE-Image heißt wie das Release statt wie sein erster Track |
| **Zwei CDs mit gleichnamigem Image** (`CD1/image.flac`, `CD2/image.flac`) | Die Trackliste von CD 1 landete auf CD 2 | Es zählt die Datei neben dem CUE |
| **Zwei CDs in einem Ordner** | Umbenennen brach ab; das SFV für beide hieß `…-cd1.sfv` | Der Ordner behält seinen Namen, das SFV trägt keine Nummer |
| **Tracks einer CD in zwei Ordnern** | Das Erzeugen der M3U brach ab | Die M3U liegt im gemeinsamen Ordner darüber |
| **Notizen** | „abgeschnitten“ gemeldet, obwohl sie umbrechen; im Web klebten eingefügte Zeilen aneinander | Keine falsche Warnung; im Web ein mehrzeiliges Feld |
| **`²` in Tracknummer oder Jahr, beschädigte `dec3`-Box** | Der ganze Ordner ließ sich nicht einlesen | Wird übergangen bzw. als Hinweis gemeldet |

Kleineres: Zerlegte Umlaute aus macOS wurden in Namen zu `u` statt `ue`. Ein
CUE mit „Various Artists“ ergibt `VA` wie beim Einlesen aus Tags. Ein Titel nur
aus Zeichen, die in Namen nicht vorkommen, ergab mit `#Trk` die versteckte
Datei `.mp3`, jetzt die Tracknummer. Ein Zeilenumbruch in einem Tag klebte
Wörter in der .nfo aneinander. Eine unbekannte `--codepage` endete in einem
Traceback, `dupe` nannte eine fehlende Liste „None“.

Bekannte Grenze: Ändert man das Jahr selbst, steht danach nur das neue Jahr im
Tag, und `↶` stellt „2026“ wieder her, nicht „2026-03-14“.

## Tests

| | vorher | nachher |
|---|---|---|
| Tests | 993 | 1069 |
| Prüfungen in der echten Browser-Engine | 25 | 26 |
| `pyflakes` | sauber | sauber |

Neu ist `tests/test_umlauts.py`; die Tests zu den Funden stehen bei ihren
Modulen. Gegen 0.28.4 laufen gelassen, schlagen sie fehl – bis auf die, die
festhalten, was gleich bleiben soll. Zwei vorhandene Tests erwarteten das alte
Verhalten („Die Ärzte“ in der .nfo, Tabulator ersatzlos gestrichen) und sind
angepasst.

---

# Änderungen – 0.28.4: Funde aus der Code-Durchsicht

Stand: 25.11.2026 · Version 0.28.3 → **0.28.4**

Den Code noch einmal durchgesehen, mit Schwerpunkt auf dem, was seit der
letzten vollen Durchsicht (0.27.0) neu ist: Ausgabeordner, Rücknahme
(Verschieben, erzeugte Dateien, Liste danach), Sampler und Split, Web und
Desktop. Fünf Funde, jeder erst nachgestellt, dann behoben:

| Fund | Folge vorher | Änderung |
|---|---|---|
| **Doppelter Split-Trenner traf gewöhnliche Releases** (seit 0.28.1) | Mit „-“ als Ersatzzeichen hieß ein Ordner mit zwei leeren Feldern `band-das-album--2026-GRP`, ein Titel „Ende -- Teil 2“ `ende--teil-2`; mit „.“ wurde aus „Warten...“ `warten...mp3`; mit „_“ blieb „A__B“ doppelt | Im Muster gilt ein doppeltes Ersatzzeichen nur bei einem Split als Trenner, und nur, wo es über `#Fullrelease` aus dem fertigen Ordnernamen kommt. Von Hand gesetzte Namen bleiben, wie getippt. Namen gewöhnlicher Releases wieder wie in 0.28.0 |
| **`↶` hing am falschen Ordner** | Ein Blick in den nur lesend eingehängten `archiv` genügte, und `↶` verweigerte die Rücknahme eines Releases im Eingang | Entscheidend sind die Ordner im Protokolleintrag. Liegt einer davon nur lesend eingehängt, sagt die Meldung, welcher |
| **Web: zwei Anfragen einer Sitzung zugleich** | Ein Doppelklick auf „Release erstellen“ startete zwei Läufe: Der zweite schrieb Tags, während der erste umbenannte, scheiterte an „No such file“ und meldete „bis dahin: noch nichts geändert“. Ebenso lief der Abgleich bei der Rückkehr in den Tab mitten in einen Lauf | Middleware `OneAtATime`: Anfragen einer Sitzung nacheinander, verschiedene Sitzungen weiter nebeneinander. Gewartet wird in einem Hilfsthread, die Ereignisschleife bleibt frei. Die Seite sperrt den Knopf außerdem, solange ein Lauf unterwegs ist |
| **Undo-Protokoll ohne Sperre, nicht am Stück geschrieben** | Zwei Sitzungen, die gleichzeitig ein Release erstellten, lasen dasselbe Protokoll und schrieben es nacheinander zurück – die Einträge der ersten waren weg. Ein Abbruch beim Schreiben hinterließ eine halbe Datei, die als leer galt: nichts mehr zurückzunehmen | Lesen-Ändern-Schreiben unter einer Sperre; geschrieben wird neben das alte Protokoll, dann an dessen Platz gerückt |
| **Desktop: abgelehnter Ausgabeordner blieb im Feld** | Nach Enter stand der abgelehnte Wert weiter da; beim Verlassen des Felds kam dieselbe Fehlermeldung ein zweites Mal | Das Feld zeigt danach, was übernommen wurde. Beide Handler fangen Ausnahmen wie die übrigen ab (`@guarded`) |

Nachgestellt:

* Doppelklick: zwei gleichzeitige `POST /api/produce` und ein `GET
  /api/state` gegen einen echten Server. Vorher scheiterte der zweite Lauf
  mittendrin; jetzt läuft er nach dem ersten und hat nichts mehr zu tun – das
  Protokoll enthält genau die vier Einträge des ersten.
* Trenner: dieselben drei Releases mit „-“, „.“ und „_“ gegen 0.28.0 – die
  Namen sind wieder gleich, Splits behalten `--`, `..` und `__`.

## Tests

| | vorher | nachher |
|---|---|---|
| Tests | 980 | 993 |
| Desktop-Tests mit echtem GTK 4.14 (Python 3.12) | 55 grün | 56 grün |
| `pyflakes` | sauber | sauber |

* `tests/test_various.py`: gewöhnliches Release mit „-“, „.“ und „_“ ohne
  doppelte Trenner; Split mit jedem der drei behält ihn, auch in den
  Begleitdateien.
* `tests/test_undo.py`: zwölf Threads schreiben gleichzeitig – kein Eintrag
  geht verloren; ein mitten im Schreiben abgebrochener Lauf lässt das alte
  Protokoll stehen, ohne Reste.
* `tests/test_uistate.py`: `↶` nach einem Blick ins Archiv; `↶` in einem nur
  lesend eingehängten Ordner wird abgelehnt, mit Meldung, ohne etwas
  anzufassen.
* `tests/test_web.py`: zwei gleichzeitige Läufe einer Sitzung überschneiden
  sich nicht; zwei Sitzungen laufen weiter nebeneinander.
* `tests/test_gtkui.py`: abgelehnter Ausgabeordner – eine Meldung, das Feld
  zeigt wieder den übernommenen Wert.

Gegen 0.28.3 laufen gelassen, schlagen die neuen Tests fehl – bis auf die
zwei, die festhalten, was gleich bleiben soll (Splits behalten ihren Trenner,
zwei Sitzungen laufen nebeneinander).

---

# Änderungen – 0.28.3: Zurücknehmen entfernt auch die erzeugten Dateien

Stand: 25.11.2026 · Version 0.28.2 → **0.28.3**

0.28.2 im Container durchgespielt: alle Formate, Sampler, Splits, Kollision,
Neustart – in Ordnung, und `↶` bleibt im Eingang. Gefunden beim
vollständigen Zurücknehmen eines Splits (Verschieben, Umbenennung, Tags):

| | 0.28.2 | 0.28.3 |
|---|---|---|
| nach dem letzten `↶` im Ordner | 6 MP3 mit altem Namen und alten Tags **und** `00-band_eins__band_zwei__band_drei-drei_split-2026.nfo/.sfv/.m3u` – `.sfv` und `.m3u` verweisen auf Dateien, die es nicht mehr gibt | nur die 6 MP3, wie vor „Release erstellen“ |
| Schritte für ein fertiges Release mit Ausgabeordner | Verschieben, Umbenennung, Tags | Verschieben, **erzeugte Dateien**, Umbenennung, Tags |

## Änderung

* Neue Art im Protokoll: `Kind.CREATED` („erzeugte Datei(en)“), je Datei mit
  SHA-256 des Inhalts. `service.build` trägt sie ein – damit gilt es für
  „Release erstellen“, „Dateien erzeugen“, `releaser build` und
  `releaser release` gleich.
* **Nur, was neu ist:** Dateien, die vor dem Lauf schon da waren und nur neu
  geschrieben wurden, kommen nicht hinein – die Rücknahme darf sie nicht
  löschen.
* **Nur, was noch so aussieht:** Eine seitdem von Hand veränderte Datei bleibt
  liegen, die Meldung nennt sie. Sie hält die Rücknahme nicht auf, Umbenennung
  und Tags dahinter lassen sich weiter zurücknehmen. Fehlende Dateien werden
  übergangen.
* Das eingelesene Release bleibt dabei samt Eingaben – `.nfo`, `.sfv` und
  `.m3u` gehören nicht zum Modell. Die Liste bleibt beim Release, die Meldung
  sagt „3 erzeugte Datei(en) entfernt aus eingang/…“.
* Der Bestätigungsdialog listet die Dateien vorher auf – den Ordner einmal,
  darunter die Namen, mit „(verändert – bleibt)“ wo es zutrifft –, im
  Desktop, im Web (bisher nur die Kopfzeile) und bei `releaser undo`. Mit
  vollen Pfaden lief der Hinweis im Desktop-Dialog aus dem Bild.
* Der Hinweis nach „Release erstellen“ („Zurücknehmen mit ↶ – erst …“) stand
  dreimal im Code (Web, Desktop, Kommandozeile); jetzt einmal,
  `undo.produce_hint`.
* Protokolle älterer Fassungen werden weiter gelesen.

## Tests

| | vorher | nachher |
|---|---|---|
| Tests | 968 | 980 |
| Desktop-Tests mit echtem GTK 4.14 (Python 3.12) | 54 grün | 55 grün |
| Browser-Prüfung in WebKitGTK | 25 von 25 | 25 von 25, Hinweistext mitgeprüft |
| `pyflakes` | sauber | sauber |

* `tests/test_undo.py`: Eintrag samt Speichern und Laden; leerer Lauf ohne
  Eintrag; veränderte Datei bleibt, fehlende hält nicht auf; alte Protokolle;
  Hinweistext; `build` protokolliert nur Neues; `process` protokolliert alle
  vier Schritte in Reihenfolge, und vier Rücknahmen stellen den Ordner wieder
  her; `releaser undo` zeigt und entfernt.
* `tests/test_uistate.py`: nur „Dateien erzeugen“, dann `↶` – Eingaben
  bleiben, veränderte `.nfo` bleibt mit Meldung; Sitzungstrennung im Dienst;
  der ganze Lauf mit Ausgabeordner endet mit einem Eingang wie vorher.
* `tests/test_web.py`: über HTTP, mit Pfaden der Auswahl statt Serverpfaden
  im Dialog.
* `tests/test_gtkui.py`: Der Dialog im echten Fenster nennt die Dateien.

Gegen 0.28.2 laufen gelassen, schlagen die 14 neuen und geänderten Tests fehl.

Durchgespielt:

* **Container** (Image aus diesem Stand, Eingang ext4, Ausgang tmpfs): der
  volle Ablauf wie bei 0.28.2, danach vier `↶` auf den Drei-Artist-Split. Der
  Web-Dialog nennt die drei Dateien unter `eingang/…` (kein Serverpfad), die
  Liste bleibt im Eingang. Danach ist „Drei Split“ wie vor „Release
  erstellen“: dieselben sechs Dateinamen, dieselben Tags.
* **Desktop** (AppImage aus dem Prüflauf, dann der geänderte Dialog aus dem
  Quellstand): Split von Hand eingetragen, erstellt, `↶`, dann die `.nfo` von
  Hand ergänzt, `↶` – Dialog zeigt „(verändert – bleibt)“, `.sfv` und `.m3u`
  gehen, die `.nfo` bleibt. Nach vier Schritten: die vier MP3 mit altem
  Namen und die bearbeitete `.nfo`.

---

# Änderungen – 0.28.2: Nach dem Zurücknehmen bleibt die Liste im Eingang

Stand: 24.11.2026 · Version 0.28.1 → **0.28.2**

0.28.1 im Container und als AppImage durchgespielt: alle Formate (MP3, FLAC
mit zwei CDs, CUE-Image, E-AC-3 im M4A und roh, Ogg, Opus), Sampler, Split
mit zwei und drei Artists – automatisch erkannt und im Desktop von Hand als
„Krach Eins / Krach Zwei“ eingetragen –, Kollision im Ausgabeordner,
Ausgabeordner ohne Schreibrecht. Alles in Ordnung, Begleitdateien der Splits
mit `__`. Ein Wunsch daraus:

| | 0.28.1 | 0.28.2 |
|---|---|---|
| Zurücknehmen von Verschieben oder Umbenennen | Liste springt zur Wurzel, Release ist nicht mehr eingelesen | Liste bleibt im Ordner, in dem das Release wieder liegt, mit ihm markiert; war es eingelesen, ist es das wieder |
| Meldung | „1 Verschiebung(en) in den Ausgabeordner zurückgenommen.“ | „… zurückgenommen – liegt jetzt wieder unter eingang/Krach_Eins__Krach_Zwei-Krach_EP-2026-GRP.“ |

Ein fertiges Release lässt sich damit Schritt für Schritt zurücknehmen –
Verschieben, Umbenennung, Tags –, ohne sich nach jedem Schritt wieder in den
Eingang zu klicken.

## Änderung

* `undo.release_place(entry)`: wo der Releaseordner nach der Rücknahme liegt
  und wo jetzt. Beim Verschieben steht das im Eintrag; beim Umbenennen ist es
  die Bewegung, deren Ziel den neuen Ordnernamen trägt, sonst (nur Dateien
  umbenannt) der Ordner dieses Namens über den Dateien.
* `AppState.undo_last` folgt dem Release dorthin (Web und Desktop). Betrifft
  die Rücknahme ein anderes Release als das eingelesene, bleibt das
  eingelesene samt Eingaben. Liegt der Ort außerhalb des Sichtbaren (im
  Container: kein Einhängepunkt), geht es wie bisher zur Wurzel.
* Nach jeder Rücknahme steht als letzte Meldung, was der Knopf getan hat.
  Bei Tags stand dort bisher „N Track(s) eingelesen“ vom Neueinlesen.
* Desktop: Die Liste markiert die Zeile, die der Zustand als ausgewählt
  führt – auch, wenn sie nicht neu gezeichnet wird. Vorher zeigte sie eine
  so gesetzte Auswahl gar nicht, und beim Neuzeichnen ging die Auswahl
  verloren.

## Tests

| | vorher | nachher |
|---|---|---|
| Tests | 960 | 968 |
| Desktop-Tests mit echtem GTK 4.14 (Python 3.12) | 53 grün | 54 grün |
| Browser-Prüfung in WebKitGTK (`tools/webcheck.py`) | 24 von 24 | 25 von 25 |
| `pyflakes` | sauber | sauber |

* `tests/test_undo.py`: `release_place` nach Verschieben, nach Umbenennen des
  Ordners, wenn nur Dateien umbenannt wurden, bei Tags und fremden Einträgen.
* `tests/test_uistate.py`: Rücknahme einer Umbenennung bleibt im Eingang und
  liest neu ein; ein ganzer Lauf (Verschieben, Umbenennung, Tags) Schritt
  für Schritt; Rücknahme ohne eingelesenes Release; Rücknahme eines anderen
  Releases lässt das eingelesene samt Eingabe; Ort außerhalb der
  Einhängepunkte → Wurzel.
* `tests/test_web.py`: über HTTP bleibt das Release eingelesen und markiert.
* `tests/test_gtkui.py`: Im echten Fenster steht die Liste nach dem
  Zurücknehmen im Eingang, das Release markiert.
* `tools/webcheck.py`: neuer Schritt „Zurücknehmen bleibt im Eingang“ im
  Browser, nach „Release erstellen“.

Gegen 0.28.1 laufen gelassen, schlagen die neuen Prüfungen fehl (Zustand,
HTTP, GTK-Liste, Browser).

---

# Änderungen – 0.28.1: Begleitdateien eines Splits mit doppeltem Trenner

Stand: 24.11.2026 · Version 0.28.0 → **0.28.1**

Den Ausgabeordner mit 0.28.0 im Container durchgespielt – der volle Ablauf
(MP3 mit Cover, zwei CDs, CUE, Sonderzeichen, Kollision, Rücknahme,
Neustart) und neu Sampler und Split, Eingang auf ext4, Ausgang auf tmpfs.

| Fall | Ergebnis |
|---|---|
| Sampler, Albumartist „Various Artists“ | Artist-Feld „VA“, Ordner `VA-Sampler-2026`, Dateien `01-artist_eins-erster_song.mp3`, Tags je Track erhalten (Albumartist „Various Artists“), NFO „Artist Eins - Erster Song“ |
| Split, Albumartist „Artist A & Artist B“ | Artist-Feld „Artist A / Artist B“, Ordner `Artist_A__Artist_B-Split_EP-2026`, Dateien und Tags je Track richtig – **aber Begleitdateien `00-artist_a_artist_b-…` mit einfachem Unterstrich** |
| übriger Ablauf | wie bei 0.27.6, alles in Ordnung |

## Ursache und Änderung

Die Begleitdateien leiten ihren Namen vom fertigen Verzeichnisnamen ab
(`#Fullrelease`). Die Regelkette fasste das `__` darin zu `_` zusammen. Ein
Cover dagegen entsteht aus dem Muster und behielt `__` – die Namen in einem
Split-Release waren uneinheitlich. Jetzt übersteht der doppelte Trenner die
Regelkette auch auf diesem Weg (`NamingProfile._mark_split`): `.nfo`, `.sfv`,
`.m3u` und Cover heißen `00-artist_a__artist_b-…`. Im neu gebauten Container
nachgeprüft, SFV 4 ok.

## Tests

| | vorher | nachher |
|---|---|---|
| Tests | 958 | 960 |
| Desktop-Tests mit echtem GTK 4.14 (Python 3.12) | 53 grün | 53 grün |
| `pyflakes` | sauber | sauber |

* `tests/test_various.py`: Begleitdateien und Cover eines Splits mit `__`;
  Einlesen, Umbenennen und Erzeugen eines Splits von Anfang bis Ende.
  Gegen 0.28.0 laufen gelassen, schlagen beide fehl.

---

# Änderungen – 0.28.0: Sampler und Split-Releases

Stand: 24.11.2026 · Version 0.27.6 → **0.28.0**

Wunsch aus der Erprobung: Bei Various-Artists- und Split-Releases müssen die
Artists und ihre Titel für sich stehen, auch in der `.nfo`. Vorgaben:
VA-Verzeichnis `VA-Album-…`; ein Split wird im Artist-Feld als
„Artist 1 / Artist 2 / Artist 3“ eingetragen und erscheint im Verzeichnis als
`Artist_1__Artist_2__Artist_3`.

## 1. Was vorher passierte

| Fall | 0.27.6 |
|---|---|
| VA ohne Albumartist-Tag | Artists je Track blieben, Dateien aber `01-va-artist_eins-erster_song.mp3` |
| VA mit Albumartist „Various Artists“ (so taggen fast alle Shops) | **Artists je Track verloren; NFO ohne Artists; Dateien `01-various_artists-…`; „Release erstellen“ schrieb „Various Artists“ in jeden Track** |
| Split mit Albumartist „A & B“ | ebenso: „A & B“ in jedem Track |

Ursache: Der Scanner warf die Artists je Track weg, sobald ein Albumartist
gesetzt war; der Tag-Schreiber nahm dann den des Releases.

## 2. Änderung

* **Artists je Track bleiben** immer, wenn sie vom Release abweichen.
* **Das Artist-Feld ist der Schalter:** `VA` → Sampler, `A / B / C` →
  Split, sonst normal (`Release.multi_artist`). Kein zusätzliches
  Bedienelement – wer umschalten will, ändert den Artist. Hinweis im Feld:
  „VA für Sampler, „A / B / C“ für Split“.
* **Vorbelegung beim Einlesen** (`scan._release_artist`): Albumartist
  „Various Artists“/„VA“ oder Ordner `VA-…` → VA; ein Artist → normal;
  „Band feat. Gast“ → normales Album; zwei Artists, oder drei bis vier in
  Blöcken mit mehreren Tracks je Artist → Split; ein anderer Albumartist
  (DJ-Mix) bleibt; sonst VA.
* **Verzeichnis:** „ / “ im Artist wird zu `__`, jeder Artist eines Splits
  bekommt die Schreibweise für sich („Artist_A__Artist_B“, nicht
  „Artist_a__…“). Ein von Hand eingetragener Name behält sein `__`.
* **Dateien:** `#Artist` ist bei mehreren Artists der des Tracks, `#Trk`
  dann ohne vorangestellten Artist – `01-artist_eins-erster_song.mp3`.
* **Tags:** `artist` je Track, `albumartist` „Various Artists“ bei VA,
  sonst der Artist des Releases.
* **NFO:** Kopf mit „VA“ bzw. „Artist 1 / Artist 2 / Artist 3“, Trackliste
  „Artist - Titel“ – nur bei mehreren Artists; ein Album mit Gast zeigt den
  Titel wie gewohnt.

## 3. Tests

| | vorher | nachher |
|---|---|---|
| Tests | 936 | 958 |
| Ergebnis hier (Python 3.13, ohne GTK) | 904 grün, 32 übersprungen | 926 grün, 32 übersprungen |
| Desktop-Tests mit echtem GTK 4.14 (Python 3.12) | 53 grün | 53 grün |
| `pyflakes` | sauber | sauber |

* `tests/test_various.py` (neu, 22): Erkennungsregeln, VA mit Albumartist
  (Tags, Namen, NFO), VA ohne Albumartist, Split, Album mit Gast,
  Artist-Feld als Schalter in allen Schreibweisen, von Hand gesetzter Name.
* Geändert: Albumartist-Tag eines Samplers ist „Various Artists“
  (`test_api`); zwei Artists mit je einem Track sind jetzt eine
  Split-Single, der Herkunfts-Test nimmt deshalb drei (`test_fields`).
* Gegenprobe: 0.27.6 schrieb bei einem VA-Release mit Albumartist dreimal
  „Various Artists“ in die Artist-Tags.

---

# Änderungen – 0.27.6: Schreibrechte werden vorher geprüft

Stand: 21.11.2026 · Version 0.27.5 → **0.27.6**

Den Ausgabeordner im Container in Varianten durchgespielt, die im echten
Docker-Betrieb vorkommen – mit dem Image aus `v0.27.5`, Dienst als Benutzer
1000.

| Variante | Ergebnis |
|---|---|
| Ausgang gehört root (mit `sudo` angelegt) | **eingetragen ohne Einwand; beim Erstellen erst Tags, Umbenennung und Begleitdateien, dann „Permission denied“ beim Verschieben – ein halb fertiges Release im Eingang** |
| Ausgabeordner im selben Volume (`eingang/fertig`) | verschoben, Liste links aktuell |
| verschachtelt (`ausgang/2026`) | verschoben |
| 1 GB (4 × 250 MB) über einen Einhängepunkt | 1,4 s samt Tags und Prüfsummen; eine zweite Sitzung bekam ihre Antworten in höchstens 49 ms; SFV 4 ok |
| zwei Sitzungen | jede sieht und nimmt nur die eigenen Schritte zurück |

| | vorher | nachher |
|---|---|---|
| Tests | 931 | 936 |
| Desktop-Tests mit echtem GTK 4.14 (Python 3.12) | 53 grün | 53 grün |
| `pyflakes` | sauber | sauber |

## Änderung

Der Schalter `:ro` eines Einhängepunkts sagt nicht, ob der Dienst wirklich
schreiben darf. Jetzt:

* **Beim Eintragen des Ausgabeordners** (Web und Desktop): nicht
  beschreibbar → abgelehnt, im Container mit Hinweis auf den Benutzer des
  Dienstes und `sudo chown 1000:1000 <Ordner>`.
* **Vor „Release erstellen“** – neben Kollisionen und Ausgang: Schreibrecht
  im Release-Ordner (Begleitdateien), im Ordner darüber (Umbenennen,
  Verschieben), an jeder Audiodatei (Tags) und im Ausgabeordner. Fehlt
  etwas, wird nichts angefasst. Gilt auch für `release` auf der
  Kommandozeile (`output.check_move`).
* Im neu gebauten Container nachgeprüft: Ausgang root → beim Eintragen
  abgelehnt; Recht nachträglich entzogen → „Nichts geändert“, Eingang
  unverändert; Recht wieder da → verschoben; eine Audiodatei root → „keine
  Schreibrechte für 02 - T 2.mp3“, nichts geändert.
* EINRICHTUNG.md: Hinweis auf die Rechte der `data/`-Ordner.

## Neue Tests

* `tests/test_output.py`: Ausgang und Ordner um das Release nicht beschreibbar
* `tests/test_uistate.py`: nicht beschreibbarer Ausgang ändert nichts und wird
  beim Eintragen abgelehnt; nicht beschreibbare Audiodatei wird vor dem
  Taggen erkannt

Die Tests verweigern das Schreibrecht über `os.access` – sie laufen auch als
root, und root darf alles. Gegen 0.27.5 laufen gelassen, schlagen alle fünf
fehl.

---

# Änderungen – 0.27.5: Sonderzeichen verschieben den NFO-Rahmen nicht mehr

Stand: 21.11.2026 · Version 0.27.4 → **0.27.5**

Das AppImage 0.27.4 weiter durchgespielt – was beim ersten Test nicht dran
war:

| Ablauf | Ergebnis |
|---|---|
| E-AC-3 5.1 im M4A (Titel mit `’`, `–`, `™`, `東京`) | Format EAC3, „3/2 + LFE“, 640 kbps; Tags behalten die Originalzeichen; SFV ok; Blockgrafik der Standardvorlage erhalten – **aber die Zeile mit „™“ eine Spalte zu breit** |
| roher EC-3-Stream ohne Tags | Titel „Intro“, „Zweiter Teil“ aus dem Dateinamen; „.ec3 kann keine Tags tragen“; SFV ok |
| AAC, Ogg Vorbis, Opus | getaggt, umbenannt, SFV ok |
| geführter Modus | alle vier Schritte |
| `web --mounts` aus dem AppImage | läuft, meldet 0.27.4 |
| Desktop: Felder bearbeiten, Tab, NFO-Vorschau | Vorschau ändert sich mit; zeigte „™“, die Datei aber „TM“ |
| Desktop: „Prüfen“, „Als Standard“ | Befund richtig; gespeichert samt Ausgabeordner – Bestätigung nannte die Schreibweise noch „capitalize“ |

| | vorher | nachher |
|---|---|---|
| Tests | 929 | 931 |
| Ergebnis hier (Python 3.13, ohne GTK) | 897 grün, 32 übersprungen | 899 grün, 32 übersprungen |
| Desktop-Tests mit echtem GTK 4.14 (Python 3.12) | 53 grün | 53 grün |
| `pyflakes` | sauber | sauber |

## 1. Rahmen und Sonderzeichen

Zeichen, die CP437 nicht kennt, wurden erst beim Schreiben der Datei
ersetzt (`to_codepage`). Manche Ersetzungen sind länger als das Original:
„™“ wird „TM“, „…“ wird „...“. Die Spalten waren da schon ausgerichtet – die
Zeile wurde länger, der rechte Rahmen sprang aus der Reihe. Und die
Vorschau zeigte „™“, die Datei „TM“. Der Fehler bestand schon vor 0.27.0;
damals verschwand die Blockgrafik ganz, und er fiel nicht auf.

Jetzt ersetzt der Renderer selbst (`text.fit_codepage`), bevor Werte in
ihre Spalten gesetzt und Titel umbrochen werden. Die Codepage steht dafür in
`Settings.codepage` (Voreinstellung CP437; mit UTF-8 bleibt jedes Zeichen).
`to_codepage` nutzt dieselbe Funktion. Vorschau (Web und Desktop) und Datei
sind damit gleich.

## 2. Kleineres

* Desktop, Bestätigung von „Als Standard“: nennt die Schreibweise wie das
  Auswahlfeld, dahinter den Wert der Datei – „Wörter Groß (capitalize)“.

## 3. Beobachtet, nicht geändert

* Der geführte Modus (`wizard`) schiebt nicht in den Ausgabeordner, auch
  wenn einer eingestellt ist – das hat er nie gekonnt.
* Ein E-AC-3-Release ohne Atmos bekommt keine Formatkennung im
  Verzeichnisnamen (`#Fmt` kennt FLAC, AAC und ATMOS) – so vorgesehen.
* CJK-Zeichen fallen in Dateinamen weg („東京 Nacht“ → „nacht“) – die
  Regelkette erzeugt ASCII-Namen.

## 4. Neue Tests

* `tests/test_skl.py`: Rahmen bleibt mit „™“, „…“ und „東京“ bündig, Gerendertes
  gleich Datei; mit UTF-8 bleibt jedes Zeichen
* `tests/test_gtkui.py`: Bestätigung nennt „Wörter Groß (capitalize)“

Gegen 0.27.4 laufen gelassen, schlagen die neuen Tests fehl.

---

# Änderungen – 0.27.4: aus dem Test des AppImage

Stand: 21.11.2026 · Version 0.27.3 → **0.27.4**

Das veröffentlichte AppImage 0.27.3 durchgespielt: die Kommandozeile in einer
Umgebung ohne Python im Pfad, die Oberfläche auf einem frischen Ubuntu 24.04
mit GTK 4.14 (virtueller Bildschirm), per Maus bedient. Eingang auf ext4,
Ausgang auf tmpfs.

| Ablauf | Ergebnis |
|---|---|
| `--version`, `--help`, `metrics` | 0.27.3, alle Kommandos, Start in 290 ms |
| MP3 ohne Tags (`scan`) | Titel „Intro“, „Outro Teil 2“ – aus dem Dateinamen |
| `release --output-dir` über die Dateisystemgrenze | verschoben, SFV 3 ok, `check` ohne Beanstandung |
| `undo --list` / `--apply` | Verschieben, Umbenennen, Taggen einzeln; zurück über die Grenze |
| CUE-Image mit `FILE "C:\Rips\mix.flac"` | Name bleibt, nur Albumfelder, 3 Tracks nach erneutem Einlesen – **aber ohne Jahr** |
| `output_dir` in der Konfiguration | `release` verschiebt, `build` nicht |
| Ziel im Ausgang belegt / Ausgang fehlt | nichts geändert / klare Fehlermeldung |
| Oberfläche: Start per Doppelklick-Aufruf | Startverzeichnis aus der Konfiguration, ⌂ und ↑ da |
| Oberfläche: Kollision, Erstellen, ↶, ⌂, „Wählen …“ | wie erwartet; Liste links folgt; keine Fehler im Protokoll |

| | vorher | nachher |
|---|---|---|
| Tests | 925 | 929 |
| Ergebnis hier (Python 3.13, ohne GTK) | 894 grün, 31 übersprungen | 897 grün, 32 übersprungen |
| Desktop-Tests mit echtem GTK 4.14 (Python 3.12) | – | 53 grün |
| `pyflakes` | sauber | sauber |

## Funde und Behebung

* **CUE-Image ohne Jahr:** `REM DATE` wurde nicht ausgewertet. Trägt das
  Image keinen Jahres-Tag, fehlte das Jahr im Verzeichnisnamen
  (`Mix_Artist-Der_Mix-FLAC-GRP`) und in der `.nfo`. Jetzt füllt das CUE ein
  fehlendes Jahr (Herkunft „aus dem CUE“); ein getaggtes Jahr bleibt. Dazu
  verschwinden die überholten Hinweise zum Image selbst („keine
  Tracknummer“, „Titel aus dem Dateinamen“) – die Trackliste kommt ja aus
  dem CUE.
* **Desktop, oberste Ebene:** `/` stand ohne Namen da (`Path("/").name` ist
  leer).
* **Desktop, Reiter „Namen“:** Nach dem Zurücknehmen stand unter „Kein
  Release geladen“ noch „Erzeugt: …“ des vorigen Releases.
* **Desktop, Fenstertitel:** nennt jetzt die Fassung, wie die Kopfzeile im
  Web.
* **Desktop, Schreibweise:** zeigte „capitalize“/„lower“; jetzt dieselben
  Bezeichnungen wie im Web („Wörter Groß“, „klein“ …), an einer Stelle
  festgelegt (`text.CHARCASE_LABELS`).

## Neue Tests

* `tests/test_extras.py`: Jahr aus `REM DATE`, getaggtes Jahr bleibt
* `tests/test_browse.py`: `/` hat in der obersten Ebene einen Namen
* `tests/test_gtkui.py`: Fenstertitel mit Fassung, Bezeichnungen der
  Schreibweise, keine veraltete „Erzeugt“-Zeile

Gegen 0.27.3 laufen gelassen, schlagen die drei Tests zu den Funden fehl.

---

# Änderungen – 0.27.3: abgelehnte Eingaben bleiben nicht im Feld stehen

Stand: 21.11.2026 · Version 0.27.2 → **0.27.3**

Der Ausgabeordner im Container durchgespielt – mit dem echten Image aus
`main` (0.27.2), gestartet wie in `docker-compose.yml`: Benutzer 1000, ohne
Capabilities, Eingang und Ausgang als getrennte Volumes, `archiv` nur
lesend, Einstellungen im eigenen Volume.

| Schritt | Ergebnis |
|---|---|
| Vorschläge für den Ausgabeordner | `eingang`, `ausgang` – `archiv` (nur lesend) nicht |
| `archiv` eintragen | abgelehnt: „nur lesend eingehängt“ – **aber das Feld zeigte weiter „archiv“** |
| `ausgang` eintragen, „Als Standard“ | übernommen und gespeichert |
| „Release erstellen“ | Tags, Umbenennen, NFO/SFV/M3U, Cover, dann über die Volume-Grenze nach `ausgang/` verschoben; Eingang leer |
| SFV danach (`releaser verify` im Container) | 3 ok |
| `↶` | „1 Verschiebung(en) in den Ausgabeordner“ – Release wieder im Eingang |
| Container neu gestartet, neue Sitzung | Ausgabeordner steht auf `ausgang` |
| Protokoll des Dienstes | keine Fehler |

| | vorher | nachher |
|---|---|---|
| Tests | 924 | 925 |
| `pyflakes` | sauber | sauber |

## Änderung

Nach Enter bleibt der Cursor im Feld, und die Seite lässt Felder mit Cursor
beim Neuzeichnen in Ruhe – sonst ginge Getipptes verloren. Ein abgelehnter
Wert blieb dadurch stehen. Jetzt setzt jedes Feld im Reiter „Namen“ nach dem
Abschicken den Wert, den der Dienst übernommen hat: ein abgelehnter
Ausgabeordner weicht dem eingestellten, `ausgang/` wird zu `ausgang`, ein
bereinigter Verzeichnisname erscheint bereinigt. Im neu gebauten Container
nachgeprüft.

## Neue Tests

* `tests/test_web.py`: jedes Feld des Reiters „Namen“ übernimmt nach dem
  Abschicken den Wert des Dienstes

---

# Änderungen – 0.27.2: Knopf zur Wurzel, Version in der Kopfzeile

Stand: 21.11.2026 · Version 0.27.1 → **0.27.2**

Rückmeldung nach dem Neubau des Containers: Die Auswahl blieb weiter im
gelöschten Ordner stehen; gewünscht ist ein Knopf, der direkt zur obersten
Ebene führt.

| | vorher | nachher |
|---|---|---|
| Tests | 921 | 924 |
| Ergebnis hier (ohne GTK/WebKitGTK, Python 3.12) | 890 grün, 31 übersprungen | 893 grün, 31 übersprungen |
| Prüfungen im echten Browser (`tools/webcheck.py`) | 23 | 24 |
| `pyflakes` | sauber | sauber |

## 1. Warum 0.27.1 nicht ankam

`docker-compose.yml` baut aus dem lokalen Ordner (`build: .`). Nach dem
Release war der Ordner nur per `git fetch` aktualisiert worden – so stand es
in der Anleitung zum Taggen –, die Dateien darin waren also noch die alten.
Der Neubau brachte deshalb nicht 0.27.1 in den Container. Erkennen ließ sich
das nicht: Die Oberfläche zeigte ihre Fassung nirgends.

## 2. Änderungen

* **„⌂ Wurzel“** neben „↑ eine Ebene“ – im Web und im Desktop (Haus-Symbol).
  Führt aus jedem Ordner direkt zur obersten Ebene, auch aus einem, den es
  nicht mehr gibt.
* **Version in der Kopfzeile** der Weboberfläche (`/api/info` liefert sie).
* **Abgleich beim Zurückkehren in den Tab:** Wer nebenher im Dateimanager
  aufräumt, bekommt beim Wechsel zurück die aktuelle Liste (über
  `visibilitychange`; dazu `pageshow`, falls der Browser die Seite aus
  seinem Zwischenspeicher zurückholt).
* **Blättern ändert das eingelesene Release nicht mehr.** `navigate` und
  `show_roots` setzten auch bei eingelesenem Release dessen Pfad
  (`current_path`) um. Daran hängen Schreibrecht und „Neu einlesen“: Ein
  Release aus einem nur lesend eingehängten Ordner galt nach einem Klick auf
  die Wurzel als beschreibbar, und „Neu einlesen“ las den angezeigten
  Ordner. Aufgefallen beim Einbau des Wurzel-Knopfs, der genau diesen Weg
  häufiger macht.
* **Anleitung:** EINRICHTUNG.md und README nennen `git pull` vor dem
  Neubau des Containers.
* Im Browser nachgeprüft (Chromium): Version in der Kopfzeile; im
  Release-Ordner stehen, Ordner nebenher löschen, zurück in den Tab – die
  Liste zeigt den Eingang mit Hinweis; „⌂ Wurzel“ führt zur obersten Ebene.
  Keine JavaScript-Fehler.

## 3. Neue Tests

* `tests/test_uistate.py`: Blättern lässt das eingelesene Release, sein
  Schreibrecht und „Neu einlesen“ unberührt
* `tests/test_web.py`: Version in `/api/info`; Wurzel-Knopf und Abgleich
  beim Zurückkehren in der Seite
* `tools/webcheck.py`: Schritt „⌂ Wurzel“ (24 Prüfungen)

Gegen 0.27.1 laufen gelassen, schlagen alle drei neuen Tests fehl.

---

# Änderungen – 0.27.1: Verzeichnisbaum nach verschwundenen Ordnern

Stand: 21.11.2026 · Version 0.27.0 → **0.27.1**

Rückmeldung aus der Erprobung des Containers: Nach dem Schließen und
Wiederöffnen der Seite stand der Verzeichnisbaum noch im zuletzt gezeigten
Ordner, den es inzwischen nicht mehr gab – die Wurzel war nicht mehr
erreichbar.

| | vorher | nachher |
|---|---|---|
| Tests | 915 | 921 |
| Ergebnis hier (ohne GTK/WebKitGTK, Python 3.12) | 884 grün, 31 übersprungen | 890 grün, 31 übersprungen |
| `pyflakes` | sauber | sauber |

Gegen 0.27.0 laufen gelassen, schlagen alle sechs neuen Tests fehl.

## 1. Ursache

Die Weboberfläche behält ihre Sitzung über das Schließen der Seite hinaus
(Cookie, eine Stunde). Beim Wiederöffnen lieferte sie die Verzeichnisliste,
die sich die Sitzung zuletzt gemerkt hatte – ohne nachzusehen, ob es die
Ordner noch gibt. Wurde ein Ordner inzwischen umbenannt, verschoben oder
gelöscht, endete jeder Klick in „kein Verzeichnis“, und `navigate` ließ den
Zustand dann unverändert. Dazu richteten sich Pfadzeile und „↑ eine Ebene“
nach dem eingelesenen Release statt nach dem angezeigten Ordner: Nach dem
Verschieben stand oben „ausgang/…“, während die Liste den Eingang zeigte.

## 2. Änderung

* `AppState.navigate`: Fehlt der Ordner, geht es zum nächsten vorhandenen
  darüber, notfalls zur Wurzel – mit Hinweis. Unzulässige Pfade (außerhalb
  des Einhängepunkts) bleiben ein Fehler.
* `AppState.revisit` (neu): gleicht die Sitzung mit der Platte ab. Die Liste
  wird neu gelesen, ein verschwundener Ordner führt zum nächsten
  vorhandenen, ein eingelesenes Release, das es nicht mehr gibt, wird
  vergessen. Die Weboberfläche ruft das beim (Wieder-)Öffnen der Seite
  (`GET /api/state`).
* Pfadzeile und „↑ eine Ebene“ (Web und Desktop) folgen dem angezeigten
  Ordner (`listed_path`), nicht dem eingelesenen Release.
* Im Browser nachgeprüft (Chromium): Im Release-Ordner stehen, Release
  außerhalb der Oberfläche in den Ausgang räumen, Seite schließen und wieder
  öffnen – die Liste zeigt den Eingang mit Hinweis, „↑“ führt zur Wurzel;
  ebenso nach „Release erstellen“ mit Ausgabeordner. Keine
  JavaScript-Fehler.

## 3. Neue Tests

* `tests/test_uistate.py`: verschwundener Ordner beim Öffnen, `revisit`
  nach Umbenennen von außen, verschobenes Release wird vergessen,
  eingelesenes Release bleibt und die Liste wird frisch, „↑“ nach dem
  angezeigten Ordner
* `tests/test_web.py`: Wiederöffnen nach einer Änderung auf der Platte

## 4. Dokumentation

README, README.en.md (Abschnitt „Ordner, die es nicht mehr gibt“,
„Aus der siebzehnten Erprobung“, Testzahl, Versionsbeispiel),
EINRICHTUNG.md (Testzahl), GITHUB.md.

---

# Änderungen – 0.27.0: Ausgabeordner, Blockgrafik der NFO, „OK“ im Ergebnisfenster

Stand: 21.11.2026 · Version 0.26.0 → **0.27.0**

Rückmeldung aus der Erprobung der Container-Fassung mit einem Atmos-Album:
In der erzeugten .nfo fehlten alle Zeichen der Blockgrafik. Nach „Release
erstellen“ blieb das Ergebnisfenster mit nur einem Knopf „Abbrechen“ stehen.
Und gewünscht: ein Ausgabeordner, in den das fertige Release geschoben wird.

| | vorher | nachher |
|---|---|---|
| Tests | 880 | 915 |
| Ergebnis hier (ohne GTK/WebKitGTK, Python 3.12) | – | 884 grün, 31 übersprungen |
| Prüfungen im echten Browser (`tools/webcheck.py`) | 20 | 23 |
| `pyflakes` | sauber | sauber |

Gegen 0.26.0 laufen gelassen, schlagen die neuen Tests und ein angepasster
fehl. Die Zwischenstände dieser Arbeit trugen kurz die Nummer 0.26.1; die
wurde nie getaggt und geht in 0.27.0 auf.

## 1. Ursache

`to_codepage` (`releaser/text.py`) kodierte den fertigen Text nach CP437 und
fiel bei einem `UnicodeEncodeError` für den **ganzen** Text auf `to_ascii`
zurück. `to_ascii` behält nur 7-Bit-Zeichen – damit verschwanden Rahmen,
Schattierungen und Umlaute der Vorlage, sobald irgendwo in den Tags ein
einziges nicht abbildbares Zeichen stand – schon ein typografischer
Apostroph `’`, ein Halbgeviertstrich `–`, `™`, `東` oder ein Emoji.

## 2. Änderung

* Die Rückfallebene greift jetzt je Zeichen: Was CP437 kennt, bleibt
  unverändert; nur das einzelne Zeichen wird umgeschrieben (`’` → `'`,
  `™` → `TM`, ohne Entsprechung `?`).
* Vorab NFC-Normalisierung: Ein zerlegtes `a` + Trema (macOS-Dateinamen)
  wird zu `ä`, das CP437 kennt – zeichenweise behandelt wäre sonst nur `a`
  übrig geblieben.
* Betrifft .nfo, .sfv und .m3u gleichermaßen (alle schreiben über
  `to_codepage`), Desktop, Kommandozeile und Weboberfläche.

## 3. Ergebnisfenster mit „OK“ statt „Abbrechen“

Die Weboberfläche hat einen Dialog für zwei Zwecke: Pläne („Umbenennen“,
„Tags schreiben“, „Zurücknehmen“) mit „Abbrechen“ und „Ausführen“, und
Meldungen („Release erstellt“, „Release/Vorlage geprüft“, „Als Standard
gespeichert“). Bei Meldungen wurde nur „Ausführen“ ausgeblendet – übrig
blieb „Abbrechen“, als liefe noch etwas.

* Zwei Funktionen statt fünf Kopien: `showInfo` (ein Knopf „OK“,
  hervorgehoben und vorausgewählt, Enter schließt) und `showConfirm`
  („Abbrechen“ und „Ausführen“).
* Der Desktop war nicht betroffen – dort hat die Meldung schon immer
  „Schließen“.
* Im Browser nachgeprüft (Chromium): Plan zeigt „Abbrechen“/„Ausführen“,
  das Ergebnis von „Release erstellen“ nur „OK“, Enter schließt es,
  „Zurücknehmen“ zeigt danach wieder beide Knöpfe; keine JavaScript-Fehler.

## 4. Ausgabeordner

„Release erstellen“ schiebt das fertige Release zum Schluss in einen
Ausgabeordner, sofern einer eingestellt ist. Neues Modul
`releaser/output.py`.

* **Einstellung:** `[build] output_dir` – ein Schlüssel für Kommandozeile,
  Desktop und Weboberfläche, immer der echte Pfad. Die Weboberfläche zeigt
  ihn als Pfad der Auswahl (`ausgang`) und nimmt beides an; so versteht die
  Kommandozeile im selben Container die gespeicherte Datei auch.
* **Oberflächen:** Reiter „Namen“. Desktop: Feld und „Wählen …“
  (Ordnerauswahl). Web: Feld mit den beschreibbaren Einhängepunkten als
  Vorschlag und „Ordner links“ für den gerade gezeigten Ordner. „Als
  Standard“ speichert ihn mit.
* **Kommandozeile:** `release --output-dir ORDNER`, ohne Angabe aus der
  Konfiguration; `--output-dir ""` schaltet ab. `build` verschiebt nur mit
  ausdrücklichem `--output-dir` – wer bloß die .nfo neu erzeugt, will
  nichts verschoben haben.
* **Vorher geprüft:** Ausgabeordner vorhanden, beschreibbar eingehängt,
  nicht im Release selbst, und dort noch kein Ordner mit dem Namen, den das
  Release *nach* dem Umbenennen trägt. Sonst ändert sich nichts – keine
  Tags, keine Umbenennung.
* **Über Laufwerksgrenzen:** Im Container sind Eingang und Ausgang zwei
  Volumes; `rename` scheitert dort mit `EXDEV`. Dann wird kopiert und das
  Original erst nach vollständiger Kopie gelöscht; scheitert die Kopie,
  wird der Rest im Ziel entfernt. Nie wird etwas überschrieben.
* **Rückgängig:** eigener Protokolleintrag (`kind = "move"`); `↶` holt das
  Release zurück, auch über Laufwerksgrenzen. Ältere Fassungen lesen den
  Eintrag als Umbenennung – die Rücknahme funktioniert dort ebenso.
* **Auswahl links:** zeigt nach dem Verschieben den Eingang ohne das
  Release.
* **Container:** `docker-compose.yml` hängt `data/ausgang` beschreibbar unter
  `/data/ausgang` ein (Dienst und `cli`).
* Im Browser nachgeprüft (Chromium): Ausgabeordner „ausgang“ gesetzt,
  „Release erstellen“ – Release liegt im Ausgang, Eingang leer,
  Ergebnisfenster nennt „Verschoben nach: ausgang/…“, `↶` bietet „1
  Verschiebung(en) in den Ausgabeordner“ an und holt es zurück; keine
  JavaScript-Fehler.

## 5. Durchsicht des kompletten Codes

Vor der Veröffentlichung alle Module noch einmal durchgegangen. Jeder Fund
hat einen Test, der gegen den Stand davor fehlschlägt.

| Fund | Folge | Behebung |
|---|---|---|
| CUE-Image: alle Tracks zeigen auf eine Datei; `plan_tags` schrieb je Track | Image bekam Titel und Nummer des *letzten* Tracks, jede Änderung stand mehrfach im Plan | nur Albumfelder, je Datei einmal (`tagwriter.IMAGE_EXEMPT`) |
| CUE-Image wurde nach dem ersten Track umbenannt | `FILE` im CUE zeigte ins Leere, beim nächsten Einlesen „CUE wird ignoriert“ | Image behält seinen Namen; Vorschau zeigt es gesperrt (Web schreibgeschützt, Desktop nicht editierbar) |
| `FILE "C:\Rips\mix.flac"` | unter Linux kein Treffer, CUE ignoriert | Dateiname per `PureWindowsPath` |
| MP3 ohne ID3, roher EC-3-Stream: `title = path.stem` | Titel „01 - Intro“ statt „Intro“, Herkunft „Tag“ statt „Dateiname“ | Titel leer lassen, der Scanner leitet ihn ab |
| Katalognummer als SFV-/M3U-Name ungefiltert | `ABC/001` → Abbruch beim Erzeugen | wie das Gruppenkürzel bereinigt (`clean_group`) |
| Meldungen mit echten Pfaden („Ziel existiert bereits“, Rücknahme, Systemfehler, Ausgabeordner) | Wirtspfade im Browser – entgegen „nie ein Pfad des Wirtsystems“ | Middleware `MaskPaths` schickt jede JSON-Antwort durch `MountedSource.mask()` |
| Auswahl links nach dem Umbenennen | alter Ordnername, Klick ins Leere | `AppState._refresh_listing` nach Umbenennen und Verschieben |
| Desktop: `entry.has_focus()` an drei Stellen | bei `Gtk.Entry` immer falsch (Fokus liegt am inneren Textfeld) | vorhandener Helfer `_widget_has_focus` |

Durchgesehen ohne Befund: SKL-Parser und Renderer, Regelkette und
Umbenennungsplan samt Rollback, SFV/M3U, Prüfsummen und Tag-Grenzen,
Tag-Schreiber, Rückgängig, Konfiguration, Dateiauswahl samt
Ausbruchsprüfung, Audio-Leser, Kommandozeile, Geführter Modus, Packaging.

## 6. Neue und geänderte Tests

* `tests/test_output.py` (neu, 9): Verschieben, Pfade im Modell,
  simulierter Dateisystemwechsel (`EXDEV`) hin und zurück, abgebrochene
  Kopie hinterlässt nichts, Ziel belegt, Name nach dem Umbenennen,
  Ausgabeordner im Release, fehlender Ordner, schon dort
* `tests/test_uistate.py` (6): Ablauf mit Rücknahme in drei Schritten,
  belegtes Ziel ändert nichts, ohne Ausgabeordner bleibt alles, nur
  beschreibbare eingehängte Ordner, lokaler Pfad, „lag schon dort“
* `tests/test_web.py` (4): Verschieben per API, unzulässige Ordner,
  „Ordner links“, Speichern als echter Pfad ohne ihn an den Browser zu geben
* `tests/test_api.py` (4): `release` mit Konfiguration, `build` ignoriert
  sie, belegtes Ziel, fehlender Ordner
* `tools/webcheck.py`: zweiter Einhängepunkt `ausgang`, Schritt
  „Ausgabeordner“, Ergebnis prüft „Verschoben nach“. Gezählt wird jetzt je
  gemeldeter Prüfung, nicht je Schritt – ein Schritt darf mehrere melden
  (der erste Lauf im Workflow meldete „23 von 21“). Ob alle Schritte
  durchliefen, sagt ein eigenes Kennzeichen; ein Abbruch wird genannt.
* Durchsicht: `test_extras.py` (CUE-Image durch „Release erstellen“, Plan
  je Datei einmal, Windows-Pfad im CUE), `test_audio.py` (MP3 ohne Tags),
  `test_sfv_m3u.py` (Katalognummer), `test_web.py` (keine Wirtspfade in
  Meldungen, `mask`), `test_uistate.py` (Auswahl nach dem Umbenennen)
* `tests/test_skl.py`:
  `test_one_unmappable_character_keeps_the_block_graphics`,
  `test_standard_template_keeps_its_frame_with_an_unmappable_tag` (die
  mitgelieferte `standard.skl` mit einem Tag wie aus der Erprobung),
  `test_decomposed_umlaut_stays_an_umlaut`
* `tests/test_web.py`: neu `test_result_dialog_offers_ok_instead_of_cancel`;
  `test_plan_dialog_shows_the_apply_button_again` prüft jetzt `showConfirm`
* `tools/webcheck.py` (WebKitGTK): Das Ergebnisfenster hat „OK“, ist
  vorausgewählt und schließt; ein Plan hat weiterhin „Abbrechen“

## 7. Dokumentation

README, README.en.md (Abschnitte „Ausgabeordner“, „Rückgängig machen“,
„Als Standard speichern“, „Aus der sechzehnten Erprobung“, Modulbaum,
Testzahl, Versionsbeispiel), EINRICHTUNG.md (Ordner `data/ausgang`,
Testzahl), `config/mp3releaser/README.md`, GITHUB.md.

---

# Änderungen – 0.26.0: Container – Schreibweise, Tab, eigene Einstellungsdatei

Stand: 01.11.2026 · Version 0.25.2 → **0.26.0**

Rückmeldung aus der Erprobung der Container-Fassung: Sind die Python-Pakete
aktuell? In der Weboberfläche lässt sich nicht einstellen, wie Verzeichnis
und Dateien geschrieben werden; das Weiterschalten mit Tab klappt nicht; und
gespeichert werden soll in eine eigene Datei im Container.

| | vorher | nachher |
|---|---|---|
| Tests | 862 | 880 |
| Ergebnis mit GTK 4, WebKitGTK und gebautem Bündel (Python 3.12) | alle grün | 878 grün, 2 übersprungen (hier ohne `flac`-Programm und PyInstaller-Kommando) |
| Prüfungen im echten Browser (`tools/webcheck.py`) | 17 | 20 |
| `pyflakes` | sauber | sauber |

Gegen 0.25.2 laufen gelassen, schlagen 23 der jetzigen Tests fehl.

## 1. Python-Pakete im Image

Ein frisch gebautes Image (Basis `python:3.12-slim` vom 28.10.2026, Python
3.12.16) geprüft mit `pip list --outdated` und `pip-audit`:

| Paket | Fassung | Stand |
|---|---|---|
| fastapi | 0.162.0 | aktuell, keine bekannte Lücke |
| starlette | 1.10.0 | aktuell, keine bekannte Lücke |
| uvicorn | 0.54.0 | aktuell, keine bekannte Lücke |
| pydantic / pydantic_core | 2.14.2 / 2.50.2 | aktuell, keine bekannte Lücke |
| mutagen | 1.48.1 | aktuell, keine bekannte Lücke |
| anyio, h11, idna, click … | | aktuell, keine bekannte Lücke |
| **pip** | **25.0.1** | **veraltet (26.2.2), sechs bekannte Lücken** (PYSEC-2026-1795, -1796, -196, -2875, -2876, -3721) |

Die Pakete sind im `Dockerfile` nicht festgeschrieben; jeder Bau holt die
aktuellen. Aktuell ist ein Image also, wenn es frisch gebaut ist – Docker
verwendet beim Bauen aber Zwischenstände wieder und erneuert das Basisimage
nur mit `--pull`. Das `pip` kommt aus dem Basisimage und wird zur Laufzeit
nicht gebraucht, nur beim Bauen.

**Geändert:** Das `Dockerfile` hebt `pip` an, bevor es damit installiert. Im
neuen Image steht pip 26.2.2; `pip-audit` meldet für das ganze Image keine
bekannte Lücke mehr. README und EINRICHTUNG nennen den Befehl zum
Aktualisieren: `docker compose build --pull --no-cache && docker compose up -d`.

## 2. Schreibweise in der Weboberfläche

Der Desktop hatte im Reiter „Namen“ seit Langem je eine Auswahl für die
Schreibweise von Verzeichnis und Dateien; der Server konnte beides auch
setzen (`/api/pattern` mit `case_dir`, `case_file`). Nur die Webseite bot
die Auswahl nicht an – und lieferte die aktuellen Werte nicht mit.

**Jetzt** im Reiter „Namen“:

* **Schreibweise Verzeichnis** und **Schreibweise Dateien**, je mit „wie
  eingegeben“ (`unchanged`), „klein“ (`lower`), „GROSS“ (`upper`) und
  „Wörter Groß“ (`capitalize`). Die Gruppe steht im Verzeichnisnamen
  weiterhin so, wie sie eingegeben ist.
* **Begleitdateien mit „00-“ beginnen** – wie im Desktop.

`state_json` liefert `case_dir`, `case_file` und `companion_prefix` mit,
`/api/info` die Bezeichnungen. Eine unbekannte Schreibweise wird gemeldet
und nicht übernommen.

## 3. Tab zwischen den Feldern

Nachgestellt in Chromium: Feld „Artist“ ändern, Tab, sofort „XYZ“ tippen.
Danach stand der Cursor nirgends, im Feld „Album“ stand nur „X“.

**Ursache:** Jede Antwort des Servers baute das ganze Formular neu
(`form.replaceChildren()`). Tab löst im verlassenen Feld `change` aus; die
Antwort kam an, als der Cursor schon im nächsten Feld stand, und ersetzte
dieses Feld durch ein neues – ohne Cursor, ohne das inzwischen Getippte. Dazu
klappten Gruppen, die man zugeklappt hatte, wieder auf.

**Jetzt** wird das Formular einmal gebaut und danach an Ort und Stelle
aktualisiert: Werte, Zähler, Herkunft. Das Feld mit dem Cursor behält, was
darin steht. Neu gebaut wird nur, wenn sich die Felder selbst ändern (anderes
Release, andere Vorlage) – auch dann kommen Cursor, Getipptes und auf- oder
zugeklappte Gruppen zurück. Jedes Eingabefeld ist über Gruppe und Feld
bestimmt: Dasselbe Feld steht oft in mehreren Gruppen (Artist in der
Vorlage, im Verzeichnis- und Dateinamen und in den Tags), und alle Vorkommen
zeigen den neuen Wert. Die Gruppenköpfe liegen nicht mehr in der Tab-Folge –
Tab springt von Feld zu Feld; auf- und zuklappen geht weiter per Klick.

Geprüft in Chromium mit echter Tastatur: fünf Felder nacheinander mit Tab,
jedes kommt beim Server an, der Cursor steht danach im sechsten; dasselbe
gegen den laufenden Container.

## 4. Eigene Einstellungsdatei im Container

Die Konfiguration ist im Container nur lesbar eingehängt
(`./config:/config:ro`) und gehört dem, der den Dienst betreibt. Die
Weboberfläche hatte keinen Speichern-Knopf.

**Jetzt:**

* **Einstellungsdatei** `/settings/settings.toml`, genannt in
  `RELEASER_SETTINGS` (`Dockerfile`). Sie liegt in einem **benannten Volume**
  `settings` (`docker-compose.yml`): Ein solches Volume übernimmt beim ersten
  Einhängen Besitzer und Rechte des Ordners aus dem Image, der Dienst
  (Benutzer `releaser`, nicht root) darf schreiben. Die Datei überlebt
  `restart`, `down`/`up` und einen Neubau; erst `down -v` löscht sie.
* **„Als Standard“** in der Kopfzeile schreibt Vorlage (als Name aus
  `templates/`), Gruppe, den gerade offenen Ordner (`[web] start`), Verzeichnis-
  und Dateimuster, beide Schreibweisen und die Vorsilbe. Was sonst in der
  Datei steht, bleibt; eine kaputte Datei wird nicht überschrieben. Das
  Fenster danach nennt die Werte. Den Pfad der Datei erfährt der Browser
  nicht – wie bei den eingehängten Ordnern geht kein Pfad des Systems hinaus;
  er steht im Protokoll (`docker compose logs releaser`), ebenso die
  Einzelheiten, falls das Speichern scheitert.
* Gespeichertes gilt **für jede neue Sitzung** sofort, ohne Neustart;
  laufende Sitzungen behalten ihren Stand.
* **Rangfolge:** Kommandozeile, dann Einstellungsdatei, dann `config.toml`,
  dann Voreinstellung – Schlüssel für Schlüssel. Was nur in der `config.toml`
  steht (`[tags]`, `audio_crc` …), gilt weiter. Mit `--config` gilt genau
  diese eine Datei, und das Speichern ist abgeschaltet.
* Der Dienst `cli` hängt das Volume nur lesend ein und sieht dieselben
  Einstellungen. `releaser config` zeigt beide Dateien zusammengeführt
  („darüber: /settings/settings.toml“), `docker compose logs releaser` nennt
  sie beim Start.
* Ohne `RELEASER_SETTINGS` (etwa `releaser web` auf dem eigenen Rechner) ist
  „Als Standard“ ausgegraut. Ist der Ort nicht beschreibbar, sagt die
  Oberfläche das mit dem Grund, statt mit einem Serverfehler ohne Grund zu
  enden.
* Neuer Abschnitt `[web]` mit `start`; `[build] template` nennt im Container
  jetzt die Vorlage, mit der jede Sitzung beginnt (vorher ohne Wirkung).

Im echten Container geprüft (Docker 29, Compose 5): frisches Volume gehört
`releaser`; einstellen, speichern, `restart`, `down`/`up` – jede neue Sitzung
beginnt im gespeicherten Ordner mit GROSS/Wörter Groß und Gruppe „GrP“;
„Release erstellen“ ergibt `DER_ARTIST-DAS_ALBUM-2026-GrP/01-Der_Artist-Titel_1.mp3`;
`docker compose run --rm -T cli config` zeigt die Einstellungsdatei.

## 5. Kleineres

* **Startseite ohne Zwischenspeicher:** `/` schickt `Cache-Control:
  no-cache`. Ohne Angabe durfte ein Browser die Seite eine Weile ungefragt
  wiederverwenden – nach einem Update des Containers sah man dann noch die
  alte Oberfläche. Aufgefallen beim Gegenprüfen: WebKit zeigte aus seinem
  Zwischenspeicher die neue Seite, obwohl der Server schon die alte auslieferte.
* `naming_settings()` in `releaser/service.py`: Was Desktop und Web unter
  `[naming]` speichern, steht an einer Stelle.
* Beobachtet, unverändert: Mit „Verzeichnis GROSS“ und „Dateien Wörter Groß“
  heißen die Begleitdateien `00-DER_Artist-DAS_Album-2026-Grp.nfo` – sie
  folgen dem künftigen Verzeichnisnamen in der Schreibweise der Dateien, und
  „Wörter Groß“ lässt kurze Wörter in Großbuchstaben als Abkürzung stehen.

## 6. Dokumentation

* `README.md`, `README.en.md`: „Einstellungen im Container“ neu gefasst (zwei
  Dateien, Rangfolge, Ansehen, Zurücksetzen), neuer Abschnitt „Pakete im
  Container aktuell halten“, Browserprüfung (20), Eintrag „Aus der fünfzehnten
  Erprobung“, Testzahl, Versionsbeispiele.
* `EINRICHTUNG.md`: Einstellungsdatei, Aktualisieren, Testzahl.
* `config/mp3releaser/README.md`: was die Weboberfläche speichert und wo.

## Neue und geänderte Tests

* `tests/test_web.py`: Schreibweisen über HTTP (auch eine unbekannte),
  Vorsilbe, Bezeichnungen in `/api/info`, Speichern abgeschaltet ohne Datei,
  Speichern gilt für neue Sitzungen und nicht für laufende, Neustart mit
  Konfiguration darunter, anderes in der Datei bleibt, kaputte Datei bleibt
  unangetastet, nicht beschreibbarer Ort wird gemeldet, `Cache-Control`.
* `tests/test_extras.py`: Einstellungsdatei über der Konfiguration, ohne
  Konfiguration, fehlende Datei, `--config` ohne Einstellungsdatei,
  `releaser config` und der Start der Weboberfläche nennen sie.
* `tests/test_packaging.py`: Volume und Besitzer des Ordners, `cli` nur
  lesend, `pip` wird vor dem Installieren angehoben.
* `tools/webcheck.py` (WebKitGTK): Tab behält Cursor und Getipptes,
  Schreibweise wählbar, „Als Standard“ speichert. Mit der Seite von 0.25.2
  scheitern genau diese drei.
* `tests/test_readme.py`: Nach `docker compose exec` ist „releaser“ der
  Dienst, kein Kommando.

---

# Änderungen – 0.25.2: GLib vom System, geprüft auf vier Distributionen

Stand: 11.10.2026 · Version 0.25.1 → **0.25.2**

Rückmeldung aus der Erprobung: Auch 0.25.1 brach beim Start ab, diesmal mit
einer anderen Bibliothek – und schon bei der Kommandozeile.

```
Failed to load shared library 'libgtk-4.so.1' referenced by the typelib:
/usr/lib/x86_64-linux-gnu/libgstaudio-1.0.so.0: undefined symbol: g_sort_array
  File "releaser/cli.py", line 9, in <module>
  …
  File "gi/overrides/Gdk.py", line 428, in <module>
AssertionError
```

| | vorher | nachher |
|---|---|---|
| Tests | 860 | 862 |
| Ergebnis mit GTK 4, WebKitGTK und gebautem Bündel (Python 3.12) | alle grün | alle 862 grün, nichts übersprungen |
| Oberfläche startet auf Debian 13 (GTK 4.18) | ja | ja |
| … auf Debian testing (GTK 4.24, GLib 2.90) | nein | ja |
| … auf Fedora 44 (GTK 4.22) | nein, nie | ja |
| … auf Arch (GTK 4.24, schlanke Installation) | nein | ja |
| Größe des AppImage | 22,2 MB | 15,4 MB |
| `pyflakes` | sauber | sauber |

## 1. Ursache

Das System der Rückmeldung ist Debian testing. Dessen GTK 4.24 bindet
GStreamer direkt ein (unter Debian 13 war das noch ein nachladbares Modul),
und die `libgstaudio` von testing ruft `g_sort_array` auf – eine Funktion aus
GLib 2.82. Das Bündel brachte aber GLib 2.80 aus dem Bausystem (Ubuntu 24.04)
mit, samt GIO-Modulen und deren Abhängigkeiten (GnuTLS, Kerberos, libproxy,
libmount …). Eine Bibliothek im Bündel geht der des Systems vor; das GTK des
Systems bekam die alte GLib und ließ sich nicht laden.

Derselbe Fehler wie in 0.25.0 mit Pango, eine Ebene tiefer. Nachgestellt in
einem frischen Debian testing: 0.24.1 und 0.25.1 brechen mit genau dieser
Ausgabe ab.

Dass schon `--help` abbrach, lag an der Prüfung, ob die Oberfläche verfügbar
ist: Sie läuft beim Laden der Kommandozeile mit und fing nur `ImportError` und
`ValueError` ab. Scheitert das Laden der Bibliothek, melden die Overrides von
PyGObject aber einen nackten `AssertionError`.

Beim Gegenprüfen auf Fedora fiel ein älterer Fehler auf: Dort startete die
Oberfläche **nie**. Die mitgebrachte libgirepository, gebaut für
Debian/Ubuntu, sucht Typelibs nur unter
`/usr/lib/x86_64-linux-gnu/girepository-1.0` und `/usr/lib/girepository-1.0`;
Fedora legt sie unter `/usr/lib64` ab. Das AppImage meldete „Namespace Gtk
not available“ und zeigte nur den Hinweis auf fehlendes GTK. Auf Arch
(`/usr/lib`) fand sie GTK, aber einer schlanken Installation fehlt
`cairo-1.0.typelib` – das bis 0.25.0 im Bündel lag und mit 0.25.1
herausfiel.

## 2. Behebung

**`packaging/pyinstaller.spec`** – alles, was GTK lädt, kommt vom System:

* `HOST_PROVIDED` umfasst jetzt auch `libglib-2.0`, `libgobject-2.0`,
  `libgio-2.0` und `libgmodule-2.0`; die GIO-Module (`gio_modules/`) bleiben
  ebenso draußen – die GLib des Systems lädt ihre eigenen.
* Danach behält das Spec nur noch, was der Interpreter und seine
  Erweiterungsmodule anfordern, direkt oder über eine behaltene Bibliothek
  (`objdump -p`, Einträge `NEEDED`). Was allein über GLib und die GIO-Module
  hereinkam, fällt mit weg. Im Bündel bleiben Python, OpenSSL, zlib, bzip2,
  xz, libffi, libyaml und libgirepository-1.0 für PyGObject.
* `HOST_DATA`: Der Cache der GIO-Module, die GSettings-Schemas und die
  MIME-Datenbank des Bausystems bleiben draußen. Sie hätten über
  `XDG_DATA_DIRS` die des Systems verdeckt – ältere Schemas neben einem
  neueren GTK.
* `HOST_TYPELIBS` entfällt: Die Typelibs bleiben im Bündel, aber nur als
  Rückfall (siehe unten).

**`packaging/entrypoint.py`** – `use_host_glib()` läuft vor allem anderen:

* `GIO_MODULE_DIR` wird gelöscht; der Laufzeit-Hook von PyInstaller zeigte
  auf den Ordner im Bündel.
* `GI_TYPELIB_PATH` nennt zuerst die Typelib-Ordner des Systems, die es gibt
  (Debian/Ubuntu, `/usr/lib64`, `/usr/lib`, `/usr/local/lib`), danach den
  Ordner im Bündel. Die Typelibs des Systems passen zu dessen Bibliotheken und
  gehen vor; schlanken Installationen von Fedora oder Arch fehlt aber etwa
  `cairo-1.0.typelib`, und dafür springt das Bündel ein.

**`releaser/frontends/gtkui.py`** – die Prüfung auf GTK fängt jede Ausnahme.
Scheitert GTK, meldet das AppImage „GTK 4 nicht verfügbar (AssertionError)“
mit dem Hinweis auf die Pakete, und die Kommandozeile läuft weiter.

Geprüft in frischen Containern (nur GTK 4, Xvfb, eine Schrift; Fedora dazu
GL ES):

| System | GTK | GLib | 0.25.1 | 0.25.2 |
|---|---|---|---|---|
| Ubuntu 24.04 (Bausystem) | 4.14 | 2.80 | läuft | läuft |
| Debian 13 | 4.18 | 2.84 | läuft | läuft |
| Debian testing | 4.24 | 2.90 | `g_sort_array` | läuft |
| Fedora 44 | 4.22 | 2.88 | „Namespace Gtk not available“ | läuft |
| Arch | 4.24 | 2.90 | „cairo-1.0 not found“ | läuft |

Auf Debian testing durchgeklickt: Release einlesen, NFO-Vorschau mit
Block- und Rahmenzeichen, Dateiauswahl „Vorlage…“. Ohne GLib auf dem System
(nacktes Debian testing) laufen `--version`, `--help` und `metrics`; ohne
Argumente erklärt das AppImage, dass GTK fehlt, und endet mit Status 3.

Bekannt und unverändert: Das Bündel braucht `libexpat` vom System, weil der
Interpreter sie lädt und sie auf der Ausschlussliste der AppImage-Gemeinschaft
steht. Auf jedem Desktop ist sie vorhanden, in einem nackten Container nicht.

## 3. Startprüfung auf vier Systemen

`.github/workflows/release.yml`: Statt eines Schritts in Debian 13 gibt es
einen eigenen Job **„Start auf …“**, der das gebaute AppImage in frischen
Installationen von **Debian 13, Debian testing, Fedora und Arch** startet,
jeweils parallel und ohne beim ersten Fehler abzubrechen. Das Release entsteht
erst, wenn alle vier grün sind. Debian testing, Fedora und Arch ändern sich
laufend; schlägt nur einer dieser Läufe fehl, kann auch das System gerade
klemmen – erneut starten lässt er sich in GitHub einzeln.

`packaging/check-start.sh` startet Xvfb jetzt selbst statt über
`xvfb-run`. Das scheiterte lokal gelegentlich beim Aufräumen seines Ordners
und meldete einen Fehler, obwohl die Oberfläche lief. Xvfb wählt dabei selbst
eine freie Nummer (`-displayfd`). Als Ladefehler zählt jetzt auch der Hinweis
„nicht zur Verfügung“.

Die Befehle der vier Läufe sind lokal gegengeprüft, wörtlich aus dem
Workflow gelesen (nur mit dem Zertifikat des hiesigen Proxys davor).

## 4. Dokumentation

* `README.md`, `README.en.md`: Voraussetzungen (Fedora 40 statt 39 – die
  Oberfläche braucht GLib 2.80; Arch; die vier geprüften Systeme), Abschnitt
  „Auslieferung als Bündel“ bzw. „Delivery as a bundle“ neu gefasst, Ablauf
  des Workflows, Eintrag unter „Aus der vierzehnten Erprobung“, Testzahl,
  Versionsbeispiele.
* `EINRICHTUNG.md`: Voraussetzungen, `check-start.sh` von Hand, Testzahl.
* Release-Text im Workflow: Voraussetzungen, geprüfte Systeme.

## Neue und geänderte Tests

* `tests/test_gtkui.py`: neu `test_probe_survives_a_library_that_does_not_load`
  – ein `AssertionError` beim Laden ergibt „GTK 4 nicht verfügbar
  (AssertionError)“ statt eines Abbruchs.
* `tests/test_packaging.py`:
  * neu `test_bundle_looks_for_typelibs_where_the_host_keeps_them` –
    `GIO_MODULE_DIR` verschwindet, die Typelib-Ordner des Systems stehen vor
    dem des Bündels.
  * `test_spec_leaves_host_graphics_libraries_out` verlangt GLib, GObject,
    GIO und `HOST_DATA`.
  * `test_bundle_contains_no_host_graphics_libraries` prüft am gebauten
    Bündel zusätzlich, dass nichts nur für GIO-Module mitkam (GnuTLS,
    libproxy, Kerberos, libmount, PCRE2), dass Interpreter und
    libgirepository bleiben und keine Daten aus `HOST_DATA` darin liegen.
  * `test_release_workflow_builds_and_checks_before_publishing` verlangt den
    Job `start` mit Debian 13, Debian testing, Fedora und Arch, ohne
    `fail-fast`, und dass das Release auf ihn wartet.

Gegen den Code von 0.25.1 laufen gelassen, schlagen 4 dieser Tests fehl (dazu
die drei Testzahlen); mit einem Bündel von 0.25.1 auch der Bündeltest, der
dort `libglib-2.0` und Co. findet.

---

# Änderungen – 0.25.1: AppImage startet wieder auf Debian 13

Stand: 09.10.2026 · Version 0.25.0 → **0.25.1**

Rückmeldung aus der Erprobung: Das AppImage 0.25.0 brach auf Debian 13 beim
Start ab, noch bevor ein Fenster erschien.

```
Failed to load shared library 'libgtk-4.so.1' referenced by the typelib:
/lib/x86_64-linux-gnu/libpangoft2-1.0.so.0: undefined symbol: pango_font_description_set_features
  File "gi/overrides/Gdk.py", line 428, in <module>
AssertionError
[PYI-…:ERROR] Failed to execute script 'entrypoint' due to unhandled exception!
```

| | vorher | nachher |
|---|---|---|
| Tests | 859 | 860 |
| Ergebnis mit GTK 4, WebKitGTK und gebautem Bündel (Python 3.12) | alle grün | alle 860 grün, nichts übersprungen |
| AppImage auf Debian 13 (GTK 4.18, Pango 1.56) | bricht beim Start ab | Fenster und NFO-Vorschau laufen |
| `pyflakes` | sauber | sauber |

## 1. Ursache

Seit 0.25.0 zeichnet die NFO-Vorschau selbst und bindet dafür
`gi.repository.Pango` und `Graphene` ein. Für jedes so eingebundene Modul
packt PyInstaller die Bibliotheken und Typelibs **des Bausystems** ins
Bündel: `libpango-1.0`, `libharfbuzz`, `libgraphene-1.0`, `libfribidi`,
`libthai`, `libdatrie`, `libgraphite2` aus Ubuntu 24.04 (Pango 1.52).

Beim Start setzt das Bündel seinen eigenen Ordner vor die Bibliotheken des
Systems. Auf Debian 13 lud das GTK des Systems (4.18) deshalb die
`libpangoft2` des Systems (1.56) zusammen mit der **alten** `libpango` aus dem
Bündel – der fehlt die Funktion `pango_font_description_set_features`. GTK
ließ sich nicht laden, die GTK-Overrides von PyGObject brachen ab.

Auf Ubuntu 24.04, wo gebaut und geprüft wird, sind die Fassungen im Bündel
und im System dieselben – dort fiel nichts auf. 0.24.1 war nicht betroffen:
Sein Bündel enthielt kein Pango.

Nachgestellt in einem frischen Debian 13 mit `libgtk-4-1`: 0.24.1 startet,
0.25.0 bricht mit genau der gemeldeten Ausgabe ab.

## 2. Behebung

`packaging/pyinstaller.spec`: Die Liste der Bibliotheken, die vom Wirt kommen
(`HOST_PROVIDED`), umfasst jetzt auch den Textsatz und GTK selbst – `libpango*`,
`libharfbuzz*`, `libgraphene`, `libfribidi`, `libthai`, `libdatrie`,
`libgraphite2`, `libgtk*`, `libgdk*`, `libepoxy`. Neu ist `HOST_TYPELIBS`: Die
Typelibs zu diesen Bibliotheken (Pango, PangoCairo, PangoFT2, HarfBuzz,
Graphene, Gtk, Gdk, GdkPixbuf, Gsk, cairo, freetype2, fontconfig) bleiben
ebenfalls draußen; PyGObject findet die des Systems, passend zu dessen
Bibliotheken.

Im Bündel liegen jetzt nur noch die Typelibs von GLib, GObject, Gio und
GModule. Das AppImage ist rund 1 MB kleiner.

Geprüft in Debian 13: Das AppImage startet per Doppelklick-Weg (ohne
Argumente), öffnet den gespeicherten Startordner, liest ein Release ein und
zeigt die NFO-Vorschau mit Block- und Rahmenzeichen – gezeichnet mit Pango und
Graphene des Systems. Auf Ubuntu 24.04 laufen alle Tests weiter, einschließlich
Start der Oberfläche aus dem AppDir.

## 3. Startprüfung auf Debian 13 im Release-Workflow

Damit so etwas nicht erst beim Nutzer auffällt:

* `packaging/check-start.sh` (neu) startet die Oberfläche eines AppImage
  unter `xvfb-run` und verlangt, dass sie nach 15 Sekunden noch läuft und
  weder `Traceback` noch `undefined symbol` noch `Failed to load shared
  library` ausgibt. Lokal aufrufbar:
  `packaging/check-start.sh build/mp3releaser-x86_64.AppImage`.
* `.github/workflows/release.yml`: neuer Schritt „Oberflaeche auf Debian 13
  starten“ nach „AppImage pruefen“ und vor dem Release. Er startet das
  AppImage in einem frischen `debian:trixie` mit nur `libgtk-4-1`,
  `gir1.2-gtk-4.0`, `xvfb`, `xauth` und einer Schrift.

Gegengeprüft: Mit dem AppImage 0.25.0 schlägt das Skript in Debian 13 fehl
(Status 1, Ausgabe wie oben), mit 0.25.1 meldet es „Oberflaeche laeuft“.

## 4. Dokumentation

* `README.md`, `README.en.md`: Abschnitt „Auslieferung als Bündel“ bzw.
  „Delivery as a bundle“ (was draußen bleibt und warum, der neue Schritt im
  Workflow), Eintrag unter „Aus der vierzehnten Erprobung“, Testzahl,
  Versionsbeispiele.
* `EINRICHTUNG.md`: Testzahl. `GITHUB.md`, Kopf von `release.yml`: Tag-Beispiel.

## Neue und geänderte Tests

* `tests/test_packaging.py`:
  * `test_spec_leaves_host_graphics_libraries_out` verlangt auch `libpango`,
    `libharfbuzz`, `libgraphene` und die Typelibs `Pango-`, `HarfBuzz-`,
    `Graphene-`, `Gtk-`.
  * `test_bundle_contains_no_host_graphics_libraries` prüft am gebauten
    Bündel zusätzlich die Typelibs. Mit dem Spec von 0.25.0 gebaut, schlägt
    er fehl und nennt `libpango-1.0.so.0`, `libharfbuzz.so.0`,
    `libgraphene-1.0.so.0`, `libfribidi.so.0`, `libthai.so.0`,
    `libdatrie.so.1`, `libgraphite2.so.3`, `libharfbuzz-gobject.so.0`. Der
    Test liest die Listen jetzt bis zur schließenden Klammer am Zeilenanfang;
    die Klammer im neuen Kommentar („(0.25.0)“) hätte sie sonst zu früh
    beendet.
  * `test_bundled_gui_starts_without_errors` lehnt auch „Failed to load shared
    library“ ab.
  * Neu: `test_start_check_is_executable`; `test_packaging_files_exist` und
    `test_release_workflow_builds_and_checks_before_publishing` verlangen
    `check-start.sh` und den Schritt mit `debian:trixie`.

Gegen den Code von 0.25.0 laufen gelassen, schlagen 4 dieser Tests fehl, mit
einem unter 0.25.0 gebauten Bündel 5 (dazu die drei Testzahlen).

---

# Änderungen – 0.25.0: Gruppe wörtlich, ein Knopf, NFO im Raster

Stand: 09.10.2026 · Version 0.24.1 → **0.25.0**

Drei Rückmeldungen aus der Erprobung, für Kommandozeile, Docker (Web) und
Desktop. Gegen 0.24.1 laufen gelassen, schlagen 66 der jetzigen Tests fehl:
die 47 neuen und die bestehenden, deren Erwartung sich mit der Gruppe
geändert hat.

| | vorher | nachher |
|---|---|---|
| Tests | 812 | 859 |
| Ergebnis mit GTK 4, WebKitGTK und gebautem Bündel (Python 3.12) | alle grün | alle 859 grün, nichts übersprungen |
| Prüfungen im echten Browser (`tools/webcheck.py`) | 16 | 17 |
| `pyflakes` | sauber | sauber |

## 1. Gruppe im Verzeichnisnamen, wie sie eingegeben ist

**Vorher** lief die Gruppe mit durch Regelkette und Schreibweise: Mit
„Schreibweise Verzeichnis: lower“ wurde aus „GRP“ ein „grp“.

**Jetzt** steht die Gruppe im **Verzeichnisnamen** genau so, wie sie im Feld
steht; die Schreibweise des Verzeichnisses gilt für alles davor. Nur Zeichen,
die kein Ordnername enthalten darf, fallen weg, Leerzeichen werden zum
Trenner. Das gilt nur für das Verzeichnis: Die Dateien darin – Begleitdateien
eingeschlossen – folgen weiter ganz der Schreibweise der Dateien. Ein von Hand
gesetzter Verzeichnisname (ein Muster ohne Tags) behält die Gruppe ebenfalls.

| Schreibweise Verzeichnis | Gruppe | Verzeichnis | Begleitdatei (Dateien: lower) |
|---|---|---|---|
| lower | GrP | `der_artist-das_album-2026-GrP` | `00-der_artist-das_album-2026-grp.nfo` |
| upper | GrP | `DER_ARTIST-DAS_ALBUM-2026-GrP` | `00-der_artist-das_album-2026-grp.nfo` |
| capitalize | GRP | `Der_Artist-Das_Album-2026-GRP` | `00-der_artist-das_album-2026-grp.nfo` |

**Umsetzung:** `NamingProfile.render_name()` in `releaser/naming.py`. Beim
Verzeichnisnamen steht während Regelkette und Schreibweise ein Platzhalter an
der Stelle der Gruppe – nur Buchstaben und Ziffern, die jede Regel unverändert
lässt –, danach die Gruppe selbst. Fehlt sie, verschwindet ihr Trenner wie bei
jedem leeren Tag.

## 2. Ein Knopf: „Release erstellen“

**Vorher** waren es drei Knöpfe – „Tags …“, „Umbenennen …“, „Dateien
erzeugen“ – mit je eigener Vorschau und Bestätigung.

**Jetzt** macht ein Knopf aus dem eingelesenen Ordner das fertige Release:
Tags schreiben, umbenennen, `.nfo`, `.sfv` und `.m3u` erzeugen, in dieser
Reihenfolge. Die Einzelschritte gibt es weiter, im Menü `⋯` daneben.

* **Desktop:** Knopf „Release erstellen“ in der Kopfleiste, danach ein
  Fenster mit dem, was getan wurde.
* **Web/Docker:** derselbe Knopf, `POST /api/produce`.
* **Kommandozeile:** `releaser release /pfad --group GRP` – eine Eingabe.
  Ohne Vorlage nimmt der Befehl die gespeicherte, sonst die mitgelieferte.
  `release` und `build --rename` nennen danach den neuen Ordner.

Kein Zwischendialog: Was entsteht, zeigen die Reiter „Namen“ und „NFO“ schon
vorher. Dafür prüft `AppState.produce()`, **bevor** es etwas anfasst, ob alles
gehen kann – Vorlage geladen, Ordner beschreibbar, keine Namenskollision.
Sonst ändert sich nichts, und ein Fenster nennt den Grund. Zurückgenommen wird
mit `↶`: erst die Umbenennung, dann die Tags.

**Nebenbei behoben:** `build --tag --rename` (`service.process`) schrieb die
Tags, bevor es merkte, dass das Umbenennen an einer Kollision scheitert –
zurück blieb ein halb fertiges Release. Jetzt wird der Umbenennungsplan vorher
geprüft.

## 3. NFO-Vorschau im festen Raster

**Nachgestellt.** Die Vorschau war ein Textfeld. Fehlten der eingestellten
Schrift die Blockzeichen der Codepage 437 (`█ ▄ ▀ ▌ ▐ ░ ▒ ▓`), holte GTK sie
aus einer Ersatzschrift mit anderer Breite: Jede Zeile mit Block-Grafik
verrutschte gegenüber den anderen und sah eingerückt aus (mit „Noto Mono“
nachgestellt). Außerdem blieb zwischen den Zeilen eine Fuge, weil der
Zeilenabstand einer Schrift größer ist als ihre Zeichen – übereinanderliegende
Blöcke hatten Lücken, senkrechte Rahmenlinien waren gestrichelt. Im Web
(`<pre>`) gilt dasselbe.

**Jetzt** zeichnen beide Oberflächen wie ein NFO-Betrachter: Jedes Zeichen hat
seine Zelle.
* `releaser/nfoview.py` (neu) beschreibt alle 48 Grafikzeichen von `0xB0`
  bis `0xDF` – Blöcke, Schattierungen, alle einfachen, doppelten und
  gemischten Rahmenzeichen – als Rechtecke, die ihre Zelle bis zum Rand
  füllen. Doppellinien biegen an Ecken außen um und halten innen an; Halb-
  und Achtelblöcke teilen die Zelle auch bei ungerader Höhe ohne Fuge.
* **Desktop:** `NfoView` zeichnet über `Gtk.Snapshot` (ohne pycairo, das im
  AppImage nicht dabei ist). Gewöhnliche Zeichen kommen aus der Schrift, jedes
  einzeln an seinem Platz; ein breiteres Ersatzzeichen wird in die Zelle
  gestaucht statt die Nachbarn zu verschieben.
* **Web:** Canvas; die Rechtecke liefert der Server mit (`/api/nfo`: `cell`,
  `shapes`), also dieselbe Geometrie wie im Desktop.
* „Text kopieren“ legt die `.nfo` als Text in die Zwischenablage (in beiden
  Oberflächen) – das Textfeld erlaubte vorher das Markieren.

## 4. Dokumentation

* `README.md`, `README.en.md`: Gruppe im Abschnitt „Naming-Schema“, neuer
  Abschnitt „Ein Knopf: Release erstellen“, NFO-Vorschau im Raster, Modulbaum
  (`nfoview.py`), Schnellstart mit `releaser release`, Abschnitt „Aus der
  vierzehnten Erprobung“, Testzahl.
* `EINRICHTUNG.md`: `releaser release` statt `build --tag --rename`, Testzahl.

## Neue und geänderte Tests

* `tests/test_nfoview.py` (neu): Vollblock bis zum Rand, Halb-, Achtel- und
  Viertelblöcke ohne Lücke und Überlappung (fünf Zellgrößen, auch ungerade),
  Schattierungen, alle 40 Rahmenzeichen treffen ihre Ränder an der richtigen
  Stelle, Ecken und Kreuzungen der Doppellinien, alle 48 Grafikzeichen
  werden als Fläche gezeichnet.
* `tests/test_gtkui.py`: Die Desktop-Vorschau zeichnet mit drei Schriften
  dieselbe lückenlose Fläche (gemessen an den Render-Knoten), „Text
  kopieren“, der Knopf „Release erstellen“ im echten Fenster.
* `tests/test_uistate.py`: alles in einem Schritt, Kollision ändert nichts
  (Dateien und Tags gleich), ohne Vorlage, nur lesend eingehängt, zweiter
  Lauf auf einem fertigen Release.
* `tests/test_service.py`: keine Tags vor einer Kollision, `releaser release`
  mit gespeicherter und ohne jede Vorlage.
* `tests/test_web.py`: `/api/produce` mit Erfolg und mit Begründung,
  `/api/nfo` liefert die Flächen.
* `tests/test_naming.py`: Gruppe wörtlich in jeder Schreibweise, ohne
  Regelkette, leere Gruppe, Dateien in Dateischreibweise, von Hand gesetzter
  Name, kein Titelwort wird für die Gruppe gehalten.
* `tools/webcheck.py`: misst im echten Browser die Rahmenlinie der
  Standardvorlage Pixel für Pixel und erstellt ein Release mit einem Klick.
* Geändert: Erwartungen an Verzeichnisnamen mit Gruppe (`…-grp` → `…-GRP`) in
  `test_api`, `test_extras`, `test_naming`, `test_service`, `test_uistate`,
  `test_gtkui`. `test_apply_leaves_no_temporary_files` prüfte einen Ordner,
  den es nicht gab, und lief deshalb leer durch – jetzt prüft er den echten.

---

# Änderungen – 0.24.1: Konfiguration finden, auch im Container

Stand: 28.09.2026 · Version 0.24.0 → **0.24.1**

Anlass war die Frage, wo die Konfigurationsdatei von AppImage und Container
liegt. Beim Nachsehen fielen zwei Lücken auf. Von den 6 neuen Tests schlagen
5 gegen 0.24.0 fehl; einer hält den beschriebenen Pfad im Container fest, den
die Suche schon vorher kannte.

| | vorher | nachher |
|---|---|---|
| Tests | 806 | 812 |
| Ergebnis mit GTK 4, WebKitGTK und gebautem Bündel (Python 3.12) | alle grün | alle 812 grün, nichts übersprungen |
| `pyflakes` | sauber | sauber |

## 1. Wo die Konfiguration liegt

| Form | Datei |
|---|---|
| AppImage, Desktop | `~/.config/mp3releaser/config.toml` – legt der Speichern-Knopf an |
| Kommandozeile | dieselbe; eine `mp3releaser.toml` im aktuellen Verzeichnis hat Vorrang |
| Container | `config/mp3releaser/config.toml` neben `docker-compose.yml` (neu) |

## 2. Container: Konfiguration eingebunden

**Vorher** gab es für den Container keine: Das Image enthielt keine
Konfigurationsdatei, `docker-compose.yml` hängte keine ein, und die
Weboberfläche hat keinen Speichern-Knopf. Der Dienst lief immer mit den
Voreinstellungen.

**Jetzt:**
* `Dockerfile` setzt `XDG_CONFIG_HOME=/config`; der Container liest
  `/config/mp3releaser/config.toml`.
* `docker-compose.yml` hängt `./config` nur lesend unter `/config` ein, für
  den Dienst `releaser` und für `cli`.
* Eingehängt wird bewusst der **Ordner**, nicht die Datei: Fehlt eine
  eingehängte Datei, legt Docker an ihrer Stelle einen leeren Ordner an –
  als root, den man danach nur mit `sudo` wieder loswird. Der Ordner
  `config/mp3releaser/` liegt deshalb schon im Repository, mit einer kurzen
  Beschreibung (`README.md`). Ohne `config.toml` darin gelten die
  Voreinstellungen, genau wie vorher.
* `.gitignore` schließt alles in `config/mp3releaser/` außer der
  Beschreibung aus; `.dockerignore` hält `config/` und `mp3releaser.toml` aus
  dem Build-Kontext – private Einstellungen gelangen nicht ins Image.
* Beim Start nennt der Dienst die Datei: `Konfiguration:
  /config/mp3releaser/config.toml` oder `Konfiguration: keine gefunden - es
  gelten die Voreinstellungen` – zu sehen mit `docker compose logs releaser`.

Im echten Container geprüft: ohne `config.toml` die Voreinstellungen; mit
Datei nach `docker compose restart releaser` Gruppe, Schreibweise und
Datumsformat aus der Datei; `[gui]` und `[build] template` aus einer
kopierten AppImage-Konfiguration stören nicht; `docker compose run --rm -T cli
config --example > config/mp3releaser/config.toml` ergibt eine gültige
Vorlage.

## 3. `releaser config`

* Zeigt alle Abschnitte. `[gui]` fehlte seit 0.24.0 in der Anzeige, obwohl
  der Abschnitt in der Datei stand und wirkte.
* Ohne Datei nennt der Befehl die Orte, an denen er gesucht hat, und wohin
  die Desktop-Anwendung beim ersten Speichern schreibt. Vorher stand dort nur
  „keine Konfiguration gefunden“.
* `config --example` nennt im Kopf die drei Ablageorte.

## 4. Dokumentation

* `README.md`, `README.en.md`: Tabelle „wo die Datei je nach Form liegt“ im
  Abschnitt Konfiguration, neuer Abschnitt „Einstellungen im Container“ bzw.
  „Settings in the container“, Eintrag unter „Aus der dreizehnten
  Erprobung“, Testzahl.
* `EINRICHTUNG.md`: Container-Schritt mit optionaler Konfiguration, Ablageorte.
* `GITHUB.md`: was mit hochgeht und was nicht.

## Neue Tests

* `tests/test_extras.py`: `config` zeigt alle Abschnitte, ohne Datei die
  Suchorte; der Start der Weboberfläche nennt die Konfiguration, mit und ohne
  Datei.
* `tests/test_packaging.py`: `Dockerfile` und `docker-compose.yml` zeigen auf
  denselben Ort, für beide Dienste; der Ordner liegt im Repository, die Datei
  ist von Git und Docker ausgeschlossen; der beschriebene Pfad wird gesucht.

---

# Änderungen – 0.24.0: Standard speichern, Releasedatum, FLAC-Version

Stand: 28.09.2026 · Version 0.23.0 → **0.24.0**

Rückmeldungen aus dem Test des AppImage 0.23.0. Jeder Fehler wurde vor der
Korrektur nachgestellt. Von den 37 neuen Tests schlagen 36 gegen 0.23.0 fehl
und laufen jetzt durch; einer sichert einen Nachbarfall ab, der schon vorher
funktionierte (ein `ENCODER`-Tag bei FLAC ohne brauchbaren Vendor-String).

| | vorher | nachher |
|---|---|---|
| Tests | 769 | 806 |
| Ergebnis mit GTK 4, WebKitGTK und gebautem Bündel (Python 3.12) | alle grün | alle 806 grün, nichts übersprungen |
| `pyflakes` | sauber | sauber |

## 1. „Als Standard speichern“ blieb ohne Wirkung *(schwer)*

**Nachgestellt.** Vorlage laden, Gruppe und Schreibweisen einstellen, auf
das Speichern-Symbol klicken, das AppImage neu starten: nichts davon war
eingestellt.

**Ursachen – drei, die sich gegenseitig verdeckten:**

1. **Das AppImage las die Konfiguration nicht.** Ohne Argumente gestartet
   (Doppelklick) ruft `packaging/entrypoint.py` die Oberfläche über `run()`
   auf. `run()` baute dann einen leeren Zustand
   (`AppState(source=LocalSource())`) – ohne Konfiguration, ohne gespeicherte
   Vorlage, ohne Gruppe, ohne Schreibweisen, sogar ohne die mitgelieferte
   Standardvorlage. Gespeichert wurde also, aber nie wieder geladen. Nur
   `releaser gui` ging über `build_state()` und lud alles.
   *Jetzt:* `run()` ohne Zustand nimmt `build_state()` – beide Wege starten
   gleich.
2. **Die Bestätigung war unsichtbar.** „Standard gespeichert“ stand nur in
   der Meldungsliste, und die ist eingeklappt. Beim Klick passierte sichtbar
   nichts. *Jetzt:* Ein Fenster zeigt, was wohin gespeichert wurde.
3. **Die mitgelieferte Vorlage wurde mit ihrem AppImage-Pfad gespeichert.**
   Das AppImage hängt sich bei jedem Start unter einem neuen Namen ein
   (`/tmp/.mount_XXXXXX`). Ein gespeicherter Pfad dorthin zeigte beim
   nächsten Start ins Leere, und die Oberfläche lud dann **gar keine**
   Vorlage. *Jetzt:* Mitgelieferte Vorlagen stehen nur mit ihrem Namen in der
   Konfiguration (`template = "standard.skl"`) und werden darüber wieder
   gefunden. Fehlt eine gespeicherte Vorlage, lädt das Programm die
   mitgelieferte und meldet es.

**Außerdem:**
* Gespeichert wird in die Datei, aus der die Einstellungen beim Start kamen.
  Lag eine `mp3releaser.toml` im Arbeitsverzeichnis, gewann die beim Start –
  das Speichern ging aber nach `~/.config` und war beim nächsten Start
  wieder verdeckt.
* Eine eigene Vorlage wird mit absolutem Pfad gespeichert; ein relativer
  hinge vom Startverzeichnis ab.
* Eine kaputte Konfigurationsdatei (oder ein unbrauchbarer Wert wie
  `case_dir = "schraeg"`) verhindert den Start nicht mehr: Das Fenster
  öffnet sich mit der Voreinstellung und nennt den Fehler. Per Doppelklick
  gestartet gäbe es sonst keinerlei Rückmeldung. Überschrieben wird eine
  kaputte Datei beim Speichern weiterhin nicht.
* `releaser --config DATEI gui` reicht die angegebene Datei jetzt an die
  Oberfläche weiter; die las vorher selbst nach und übersah `--config`.

## 2. Das ausgewählte Verzeichnis wird mitgespeichert

Gespeichert wird jetzt auch das Verzeichnis, das die Auswahl links zeigt
(`[gui] start`). Beim Start öffnet die Auswahl genau diesen Ordner – bisher
begann sie immer an der Wurzel. Ist ein Release eingelesen, zählt der Ordner,
in dem es liegt, nicht das Release selbst: Beim nächsten Start sieht man so
den Eingangsordner mit dem nächsten Release darin. Gibt es das Verzeichnis
nicht mehr, beginnt die Auswahl an der Wurzel, mit einem Hinweis. Wer an der
Wurzel speichert, startet auch wieder dort. `--start` hat Vorrang und öffnet
das angegebene Verzeichnis jetzt ebenfalls direkt.

Was „Als Standard speichern“ insgesamt festhält:

| | Schlüssel |
|---|---|
| die geladene `.skl` | `[build] template` |
| Gruppenname | `[naming] group` |
| Verzeichnis der Auswahl | `[gui] start` (neu) |
| Verzeichnis- und Dateimuster | `[naming] dir_pattern`, `file_pattern` |
| Schreibweise Ordner / Dateien | `[naming] case_dir`, `case_file` |
| „00-“ vor den Begleitdateien | `[naming] companion_prefix`, `prefix_all` |

## 3. Releasedatum aus der Systemzeit

Ein leeres Releasedatum (`#Rdate`) wird beim Einlesen mit dem heutigen Datum
vorbelegt, als `2026-09-28`. Am Feld steht die Herkunft „aus der
Systemzeit“. Ein vorhandener Wert bleibt unangetastet, von Hand
überschreiben geht wie bei jedem Feld.

Das Format ist einstellbar, ein leerer Wert schaltet das Vorbelegen ab:

```toml
[build]
release_date_format = "%d.%m.%Y"    # 28.09.2026
```

Es gilt überall gleich: Desktop, Web, geführter Modus und die Kommandos
`nfo`, `build`, `scan`, `rename`, `check` und `fields`
(`service.fill_release_date`).

## 4. FLAC: Encoder-Fassung erkannt

Bei MP3 kommt der Encoder aus dem LAME-Header (`LAME 3.100`). Bei FLAC las
das Programm nur ein `ENCODER`-Tag – das schreibt der Referenz-Encoder aber
nicht, das Feld blieb leer. Seine Fassung steht im Vendor-String des
Kommentarblocks: `reference libFLAC 1.4.3 20230623`. Daraus wird jetzt
`FLAC 1.4.3`.

* Wie der LAME-Header bei MP3 geht der Vendor-String einem `ENCODER`-Tag
  vor: Er stammt vom Encoder selbst.
* Andere Encoder bleiben, wie sie sich nennen (ffmpeg: `Lavf60.16.100`).
* `Mutagen …` im Vendor-String ist kein Encoder, sondern das Tag-Programm,
  das einen fehlenden Kommentarblock angelegt hat – dann gilt das
  `ENCODER`-Tag.
* Der Referenz-Encoder schreibt einen Kommentarblock ohne Einträge. mutagen
  meldet ihn als leer, aber nicht als fehlend – die Prüfung unterscheidet
  beides.

## 5. Dokumentation

* `README.md`, `README.en.md`: neuer Abschnitt „Als Standard speichern“ bzw.
  „Save as default“, `[gui]` und `release_date_format` im
  Konfigurationsbeispiel, FLAC in der Formattabelle, Abschnitt „Aus der
  dreizehnten Erprobung“, Testzahl.
* `EINRICHTUNG.md`: Speichern in der Desktop-Anwendung, Testzahl.
* `releaser config --example` nennt `release_date_format` und `[gui] start`.

## Neue Tests

* `tests/test_gtkui.py`: Start ohne Argumente im echten GTK-Fenster (wie
  beim Doppelklick auf das AppImage) mit gespeicherter Gruppe, Vorlage und
  Verzeichnis; kompletter Rundlauf speichern → neu starten; Verzeichnis
  öffnen, fehlendes Verzeichnis, `--start` vor dem Gespeicherten, Speichern
  an der Wurzel; eingelesenes Release speichert seinen Ordner; mitgelieferte
  Vorlage über zwei verschiedene AppImage-Einhängepunkte; kaputte und
  unbrauchbare Konfiguration; Speichern in die gelesene Datei; `--config`
  bei `gui`; Bestätigungsfenster und Zusammenfassung.
* `tests/test_service.py`: Releasedatum vorbelegen, vorhandenes behalten,
  Format und Abschalten, `[build] release_date_format`, über `scan`, `nfo`
  (mit `--config`), `build` und `scan -o`.
* `tests/test_web.py`: Releasedatum samt Herkunft im Webformular.
* `tests/test_audio.py`: Vendor-String → Encoder (Referenz-Encoder, ffmpeg,
  mutagen, leer), Vorrang vor dem `ENCODER`-Tag, Rückfall auf das Tag, eine
  echte Datei aus dem `flac`-Programm ohne jedes Tag.
* Geändert: `test_missing_saved_template_is_reported` erwartet jetzt die
  mitgelieferte Vorlage statt gar keiner.

---

# Änderungen – 0.23.0: Dateinamen von Hand, zwei Quellen

Stand: 27.09.2026 · Version 0.22.1 → **0.23.0**

Zwei Rückmeldungen aus der Erprobung des AppImage.

| | vorher | nachher |
|---|---|---|
| Tests | 736 | 769 |
| Ergebnis mit GTK 4, WebKitGTK und gebautem Bündel (Python 3.12) | alle grün | alle 769 grün, nichts übersprungen |
| Prüfungen im echten Browser (`tools/webcheck.py`) | 15 | 16 |
| `pyflakes` | sauber | sauber |

## 1. Dateinamen im Reiter „Namen“ von Hand bearbeiten

**Anlass.** Aus dem Titel „Los Marañones I - Nattern Narren“ machte die
Regelkette `los_maranones_i-nattern_narren`. Gemeint war `_-_`. Ursache ist
die Regel `collapse`, die Folgen von Trennzeichen wie `_-_` zu einem `-`
zusammenzieht – für die meisten Titel gewollt, für diesen nicht. Die
Dateinamen ließen sich nur über das Muster beeinflussen, nicht einzeln.

**Jetzt.** Im Reiter „Namen“ steht jede Datei in einer eigenen Zeile:
bisheriger Name, ein Eingabefeld mit dem neuen Namen (ohne Endung), die
Endung, und `↺`. Das gilt für die Desktop-Anwendung (AppImage) wie für die
Weboberfläche.

* Das Feld ist mit dem Namen aus dem Dateimuster vorgefüllt. Überschreiben
  und Eingabetaste (bzw. Feld verlassen) übernimmt den Namen; die Zeile ist
  dann als „von Hand“ markiert.
* Ein Name von Hand wird **wörtlich** übernommen: keine Regelkette, keine
  Schreibweise. Nur was keinen gültigen Dateinamen ergäbe, fällt weg –
  verbotene Zeichen (`/ \ : * ? " < > |`), Punkte am Rand (ein führender
  Punkt versteckte die Datei). Leerzeichen werden zum eingestellten
  Trennzeichen, eine mitgetippte Endung (`.mp3`) wird nicht verdoppelt.
* Leer lassen oder `↺` nimmt wieder den Namen aus dem Muster. Wer genau den
  Namen des Musters eintippt, bleibt ebenfalls beim Muster – die Datei folgt
  dann weiter späteren Änderungen am Muster.
* Ein Name von Hand bleibt bestehen, wenn das Muster geändert wird. „Neu
  laden“ verwirft ihn, wie ungespeicherte Feldänderungen auch.
* Zwei gleiche Namen im selben Ordner werden als Kollision markiert (Zeile
  rot, Hinweis darunter), der Umbenennungsplan ist dann nicht ausführbar.
* Eine Änderung verwirft eine bereits erstellte Umbenennungsvorschau – der
  Plan bezog sich auf die alten Namen.
* Im Web sind alle Dateien bearbeitbar, auch bei großen Releases; die
  Vorschau war vorher auf die ersten Dateien begrenzt.

**Umsetzung.**
* `releaser/model.py`: `Track.manual_stem` (am Ende der Felder, damit
  positionale Aufrufe gültig bleiben).
* `releaser/naming.py`: `track_stem()` nimmt den Namen von Hand, sonst
  `pattern_stem()` (die bisherige Logik). `clean_manual_stem()` bereinigt
  die Eingabe. Umbenennungsplan und Vorschau gehen beide über
  `track_stem()` und zeigen damit dasselbe.
* `releaser/uistate.py`: `preview_names()` liefert zusätzlich `rows` – je
  Datei Index, alter Name, Unterordner, neuer Name, Name aus dem Muster,
  Markierung „von Hand“ und Kollision. `set_file_name(index, text)` setzt
  oder löscht den Namen von Hand und meldet ungültige Eingaben.
* Web: neuer Endpunkt `POST /api/filename` (`index`, `value`); die Seite
  zeigt eine Tabelle mit Eingabefeldern statt der Textliste. Escape stellt
  den vorigen Namen wieder her. Wird die Tabelle neu gezeichnet, während
  schon im nächsten Feld getippt wird, bleibt das Getippte stehen.
* GTK: Die Zeilen werden nur neu aufgebaut, wenn sich die Dateien selbst
  ändern (Laden, Umbenennen); sonst werden nur Texte nachgezogen. Ein
  Neuaufbau zerstörte sonst das Feld mit dem Fokus – derselbe Absturzweg,
  der früher im Formular aufgetreten war (siehe unten, 0.22.1).

## 2. „Quelle“ in der Vorlage und im Verzeichnisnamen getrennt

**Anlass.** „Quelle“ stand im Formular unter „in der Vorlage“ und unter „im
Verzeichnisnamen“ – war aber dasselbe Feld (`#Source`). Eine Eingabe in der
einen Gruppe erschien in der anderen, und die Quelle für die NFO („Vinyl
(180 g)“) landete zwangsläufig auch im Ordnernamen.

**Jetzt.** Zwei eigenständige Felder:

| Feld | Gruppe | wirkt auf |
|---|---|---|
| Quelle | in der Vorlage | `#Source` in der `.nfo` |
| Quelle (Name) | im Verzeichnisnamen / im Dateinamen | `#Source` in den Namensmustern |

Keins füllt das andere aus. **Wer die Quelle bisher im Ordnernamen hatte,
trägt sie jetzt in „Quelle (Name)“ ein** – ohne Eintrag fällt `#Source` im
Namen weg (samt Trennzeichen, wie jeder leere Tag).

**Umsetzung.** `Release.dir_source` in `releaser/model.py`; in
`releaser/naming.py` löst `#Source` in Mustern auf `dir_source` auf. In
`releaser/fields.py` kennt `FieldSpec` jetzt `pattern_tag` (Tag in den
Namensmustern, falls er vom SKL-Tag abweicht) und `in_patterns`; danach
richtet sich die Gruppierung im Formular.

## 3. Dokumentation

* `README.md`, `README.en.md`: Namen von Hand und die zwei Quellen im
  Abschnitt „Naming-Schema“, Beispielausgabe von `releaser fields`, neuer
  Abschnitt „Aus der zwölften Erprobung“, Testzahl.
* `README.md`: Die Beispiel-Regelkette nannte die Voreinstellung ohne
  `alnum` – sie lautet `inch transliterate alnum forbidden spaces collapse
  trim`.
* `EINRICHTUNG.md`: Testzahl.

## Neue Tests

* `tests/test_naming.py`: Bereinigung von Hand-Namen (Endung, verbotene
  Zeichen, Punkte am Rand, Trennzeichen, keine Schreibweise), Vorrang vor
  dem Muster, Rückfall bei leerem Ergebnis, Plan und Ausführung mit
  Hand-Namen, Kollision zweier Hand-Namen.
* `tests/test_uistate.py`: Zeilen der Vorschau, Setzen, Zurücksetzen, Name
  gleich Muster, Muster ändern, Kollision, ungültige Position, nur verbotene
  Zeichen, ohne Release, Neu laden.
* `tests/test_web.py`: `rows` im Zustand, `/api/filename` bis zur
  ausgeführten Umbenennung, Zurücksetzen, ungültige Position.
* `tests/test_gtkui.py`: Namen von Hand im echten GTK-Fenster (Eingabe,
  Markierung, `↺`, Feld bleibt dasselbe Widget); der bestehende
  Namens-Test liest die neuen Widgets.
* `tests/test_fields.py`: beide Quellen unabhängig, jede in ihrer Gruppe.
* `tools/webcheck.py`: neuer Schritt im echten Browser – Dateiname
  überschreiben, bereinigter Name und Markierung erscheinen.

---

# Änderungen – Fehlerdurchsicht 0.22.1

Stand: 26.09.2026 · Version 0.22.0 → **0.22.1**

Der gesamte Code (Kern, Audio-Layer, alle vier Oberflächen, Web-JavaScript,
Build-Skript, Tests) wurde Zeile für Zeile durchgesehen. Jeder unten
aufgeführte Fehler wurde vor der Korrektur **nachgestellt** und ist jetzt
durch einen Regressionstest abgesichert. Die neuen Tests wurden zusätzlich
gegen den alten Code laufen gelassen: jeder Test zu einem behobenen Fehler
schlägt dort fehl und läuft mit den Korrekturen durch. Einige wenige
zusätzliche Tests sichern Nachbarfälle ab, die schon vorher funktionierten
(etwa, dass eine fremde Datei am Ziel weiterhin als Kollision gilt).

| | vorher | nachher |
|---|---|---|
| Tests | 672 | 736 |
| Ergebnis ohne GTK (Python 3.11) | 2 rot (Build-Skript), Rest grün | alle grün; übersprungen wird nur, wofür GTK, WebKitGTK oder ein gebautes Bündel fehlt |
| Ergebnis mit GTK 4, WebKitGTK und gebautem Bündel (Python 3.12) | – | alle 736 grün, nichts übersprungen |
| `pyflakes` | sauber | sauber |

Die Funktionalität ist unverändert; es wurden nur Fehler behoben und
Lücken geschlossen, an denen dieselbe Einstellung in verschiedenen
Oberflächen verschieden wirkte.

---

## 1. Audio-Layer

### 1.1 EC-3: Dauer und Bitrate langer Dateien falsch *(schwer)*
`releaser/audio/eac3.py` – `analyse_stream()` hörte nach der
Strukturanalyse (`max_frames × 8` Frames) auf zu **zählen**, obwohl die
Dokumentation „aus allen Frames hochgerechnet“ versprach. Jede Datei über
etwa 4–9 Minuten wurde zu kurz gemeldet, die Bitrate entsprechend zu hoch.

Nachgestellt mit einer 10-Minuten-Datei: **557 s / 482 kbps** statt
**600 s / 448 kbps**. Betroffen waren `#Tpti`, `#Ptit`, `#Cpti`, `#Br`
und die M3U-Laufzeiten jeder längeren Dolby-Digital-Plus-/Atmos-Datei.

Korrektur: Nach der Strukturanalyse werden die restlichen Frames über einen
schlanken Kopf-Leser (`_frame_header`) weitergezählt – ohne die aufwendige
BSI-Traversierung. Ergebnis jetzt 600,0 s / 448 kbps (ffprobe: 600,2 s /
448 kbps), Laufzeit 0,3 s für 10 Minuten.

### 1.2 EC-3: Center-Mischpegel bei 3/0 und 3/1 nicht übersprungen
`_parse_bsi_tail()` prüfte `acmod > 5` statt `acmod > 2` (ETSI TS 102 366,
FFmpeg `eac3_parser`). Bei den Kanalbelegungen 3/0 und 3/1 wurde der BSI ab
dem Mischpegel um 6 Bit verschoben gelesen – die JOC-/Atmos-Erkennung und die
Objektanzahl konnten falsch oder „unbekannt“ werden.

### 1.3 Eine beschädigte Datei brach den ganzen Scan ab
`releaser/audio/base.py` – die Reader fingen nur die „kein Header“-Fehler
ihres Formats. Eine abgeschnittene FLAC-Datei meldet mutagen aber als
allgemeines `mutagen.flac.error`, eine Datei ohne Leserecht als
`PermissionError`. Beides beendete `scan`, `build`, `wizard` und das Einlesen
in den Oberflächen mit einem Traceback. Jetzt wird die Datei übersprungen und
als Hinweis gemeldet (bzw. mit `--strict` sauber abgebrochen).

### 1.4 MP3 mit ABR galt als konstante Bitrate
`releaser/audio/mp3.py` – nur `VBR` wurde als variabel erkannt, `ABR` nicht.
Bei ABR hat jede Datei eine leicht andere mittlere Bitrate; der Scanner
meldete deshalb bei jedem ABR-Release fälschlich „unterschiedliche
Bitraten“, und `#Br` zeigte eine einzelne kbps-Zahl.

### 1.5 CUE-Übernahme ohne Herkunftstabelle stürzte ab
`releaser/audio/scan.py` – `_apply_cue_sheets()` erlaubt `origins=None`,
griff aber ungeprüft darauf zu (`AttributeError`).

## 2. CUE-Sheets (`releaser/cue.py`)

### 2.1 UTF-8-BOM verschluckte die erste Zeile
Beim Dekodieren als `utf-8` bleibt ein BOM als Zeichen U+FEFF stehen; die
erste Zeile – typischerweise `PERFORMER` oder `REM GENRE` – wurde nicht
erkannt und ging stillschweigend verloren. Der BOM wird jetzt entfernt.

### 2.2 `FILE` ohne Anführungszeichen: falscher Dateityp
Aus `FILE mix.mp3 MP3` wurde der Typ `mix.mp3 MP3`. Jetzt wird mit und ohne
Anführungszeichen korrekt getrennt.

## 3. Tags schreiben (`releaser/tagwriter.py`)

### 3.1 „Vorhandene Tags entfernen“ stürzte bei MP3 ohne Tag ab
`strip_existing` rief `delete()` auf einem leeren `ID3()`-Objekt auf, das
keinen Dateinamen kennt → `TypeError`. Gelöscht wird jetzt über die Datei.
Außerdem entfernt die Option – wie beschrieben „restlos“ – nun auch APEv2 und
Lyrics3v2, nicht nur ID3.

## 4. NFO-Erzeugung

### 4.1 Umbrochener Text wurde in der Fortsetzungszeile abgeschnitten
`releaser/skl.py`, `releaser/text.py` – Tracktitel, Notizen und
Gruppennachrichten wurden komplett mit der Breite der **Hauptzeile**
umbrochen. Ist das Feld der Fortsetzungszeile schmaler (z. B. eingerückt),
wurde der Rest jeder Zeile stillschweigend abgeschnitten – Text fehlte in der
.nfo. `wrap_value()` kennt jetzt eine eigene Breite für die erste Zeile; die
Folgezeilen werden mit der Breite der Fortsetzungszeile umbrochen.

### 4.2 `space_before_kbps` setzte das Leerzeichen an die falsche Stelle
`releaser/tags.py` – statt `320 kbps` entstand ` 320kbps`, was das Feld um
eine Spalte verschob.

### 4.3 `#Size` zeigte nach dem Taggen die alte Größe
`releaser/service.py` (`refresh_sizes`), `uistate.py`, `wizard.py` – Tags
ändern die Dateigröße (neuer ID3v2-Block, ID3v1, APEv2). Das Modell behielt
die Größen vom Einlesen, und die anschließend erzeugte .nfo stimmte nicht mit
den Dateien überein. Nach jedem Tag-Lauf (CLI `build --tag`, Wizard, Desktop,
Web) werden die Größen jetzt neu gelesen; CUE-Tracks, die sich eine Datei
teilen, im alten Verhältnis.

## 5. SFV (`releaser/sfv.py`)

### 5.1 SFV-Kommentar nur im ersten CD-Verzeichnis
Wurde der Kommentar als Generator übergeben, war er nach dem ersten SFV
erschöpft; die SFVs der übrigen CDs blieben ohne Kommentar.

## 6. Benennen (`releaser/naming.py`)

### 6.1 Falschmeldungen „kein bekannter Tag“
`unknown_tags()` fügte alle Textteile eines Musters zusammen, bevor es
suchte. Aus `x##Albumfoo` wurden so `x#` + `foo` = „`#foo`“ – ein Tag, den
niemand geschrieben hatte. Jetzt wird jeder Textteil einzeln geprüft.

### 6.2 Reine Schreibweisenänderung galt als Kollision
Auf Dateisystemen ohne Unterscheidung von Groß-/Kleinschreibung (FAT/exFAT,
SMB) „existiert“ `track.mp3` bereits, wenn `Track.mp3` umbenannt werden soll.
Der Plan meldete „Ziel existiert bereits“ und verweigerte die Umbenennung,
obwohl `apply_plan` genau diesen Fall über Zwischennamen beherrscht. Jetzt
wird geprüft, ob Ziel und Quelle dieselbe Datei sind.

## 7. Genres und Dupe-Prüfung

### 7.1 Genre-Alias „Alternative Rock“ lief ins Leere
`releaser/genres.py` – der Alias zeigte auf „Alternative Rock“, die
ID3v1-Liste führt Nummer 40 aber als „Alt. Rock“. Das Genre überlebte dadurch
nur in ID3v2. Ein neuer Test prüft, dass jeder Alias auflösbar ist.

### 7.2 Alle Alben eines Artists galten als „identisch“
`releaser/dupecheck.py` – `split_group()` hielt bei `Artist-Album` das Album
für das Gruppenkürzel und schnitt es ab. Jedes Album eines Artists wurde so
zum exakten Dupe-Treffer. Ein Gruppenkürzel wird jetzt erst ab drei
Bestandteilen abgetrennt.

## 8. Konfiguration (`releaser/config.py`, `releaser/service.py`)

### 8.1 Schlüssel, die stillschweigend nichts bewirkten
Die Datei akzeptierte Schlüssel ohne Warnung, die in manchen oder allen
Oberflächen ignoriert wurden – genau das, was die Konfiguration laut eigener
Doku verhindern soll:

| Schlüssel | vorher ignoriert in | jetzt |
|---|---|---|
| `[naming] companion_pattern` | überall | überall wirksam |
| `[naming] case`, `pipeline` | Desktop | überall wirksam |
| `[tags]` (komplett) | Desktop | überall wirksam |
| `[tags] write_disc_for_single` | Kommandozeile, Web | überall wirksam |
| `[build]` (komplett) | Desktop, Web | überall wirksam |
| `[build] sfv_comment` | Kommandozeile | überall wirksam |

Dafür gibt es jetzt in der Dienstschicht `tags_from_config()` und
`build_options_from_config()` neben `naming_from_config()` – eine Stelle für
alle Oberflächen.

### 8.2 Weitere Konfigurationsfehler
* **Einzelwert statt Liste:** `sfv_include = "log"` ergab die Endungen
  `l`, `o`, `g`; ebenso bei `pipeline`. Ein einzelner Wert ist jetzt ein
  Eintrag.
* **Ungültige Werte** (`case = "gross"`, `id3v2 = 2`) werden beim Laden als
  Konfigurationsfehler gemeldet statt erst mitten im Schreiben.
* **Speicherort:** Ein gesetztes, aber leeres `$XDG_CONFIG_HOME` führte zu
  einem relativen Pfad im aktuellen Verzeichnis – dort sucht der nächste
  Start nicht. Leer zählt jetzt wie nicht gesetzt (XDG-Spezifikation).
* **Speichern:** Zeilenumbrüche, Tabulatoren und andere Steuerzeichen in
  Werten wurden nicht maskiert; die gespeicherte Datei war danach für
  `tomllib` unlesbar.
* **Laden:** Eine Datei mit ungültigem UTF-8 endete in einem Traceback statt
  in einer Meldung.
* **Beispielkonfiguration** (`config --example`): Die Regelkette ließ `alnum`
  weg und wich damit von der eingebauten Voreinstellung ab.

## 9. Kommandozeile (`releaser/frontends/cli.py`)

* **`--no-prefix` wurde überstimmt**, wenn die Konfigurationsdatei
  `companion_prefix` setzte – entgegen der dokumentierten Rangfolge
  „Schalter schlägt Datei“.
* **Hilfetext zu `--pipeline`** nannte einen veralteten Standard (ohne
  `alnum`); er wird jetzt aus der tatsächlichen Voreinstellung erzeugt.
* **`render`:** Ein Tippfehler in einem Track, einer CD oder den
  Einstellungen der JSON-Datei endete in einem Traceback; jetzt kommt – wie
  schon bei Releasefeldern – eine Meldung mit dem unbekannten Feld.
* **`web`:** Die im Dockerfile gesetzte Variable `RELEASER_TEMPLATES` wurde
  nie ausgewertet. Sie dient jetzt als Rückfall für `--templates`, und die
  `[build]`-Einstellungen gelangen in die Weboberfläche.

## 10. Oberflächen-Logik (`releaser/uistate.py`)

* **Umbenennen meldete Erfolg, ohne etwas zu tun.** Änderte sich zwischen
  Vorschau und Ausführung etwas (Ziel inzwischen belegt), legte
  `perform_rename` den Plan still beiseite – die Oberfläche meldete trotzdem
  „N Umbenennung(en) ausgeführt“ und zeigte auf einen Ordner, der nicht
  existierte. Jetzt: Fehlermeldung mit den Kollisionen, nichts wird
  vorgetäuscht.
* **Fehler bei schreibenden Aktionen** (Tags schreiben, Umbenennen, Dateien
  erzeugen, Zurücknehmen) – etwa fehlendes Schreibrecht – kamen in der
  Weboberfläche als nackter „Internal Server Error“ an. Sie erscheinen jetzt
  als Meldung; nach einem teilweise fehlgeschlagenen Tag-Lauf werden
  Protokoll und Größen trotzdem nachgezogen.
* **Namensvorschau:** meldete bei Mehr-CD-Releases Kollisionen zwischen
  `CD1/01-intro.mp3` und `CD2/01-intro.mp3`, obwohl sie in verschiedenen
  Ordnern liegen (der eigentliche Plan wusste das), und listete CUE-Tracks
  einer Datei mehrfach.

## 11. Weboberfläche (`releaser/frontends/web/`)

* **„Ausführen“ verschwand dauerhaft:** Der Prüfen-Dialog blendete den Knopf
  aus, der Plan-Dialog blendete ihn nie wieder ein. Nach einem Klick auf
  „Prüfen“ ließ sich bis zum Neuladen der Seite kein Tag- oder
  Umbenennungsplan mehr ausführen.
* **JavaScript-Fehler** bei einer fehlgeschlagenen Anfrage im Plan- und im
  Erzeugen-Dialog (`payload` war `null`).
* **Zurücknehmen-Dialog** sprach immer von „Umbenennungen“, auch bei einem
  Tag-Lauf; die API liefert jetzt Art und Beschriftung des Eintrags.
* **Sitzungsverwaltung nicht threadsicher:** FastAPI führt die Endpunkte in
  einem Thread-Pool aus; gleichzeitige Anfragen konnten das
  Sitzungsverzeichnis während des Aufräumens verändern. Jetzt mit Sperre.
* **Geteilte Erzeugungsoptionen:** Jede Sitzung bekommt eine eigene Kopie –
  das Laden einer Vorlage verändert die Optionen, geteilt hätte eine Sitzung
  der anderen die Vorlage untergeschoben.
* **Vorlagenname mit NUL-Byte** führte zu einem Serverfehler 500 statt zu
  einer Ablehnung (400).

## 12. Desktop-Anwendung (`releaser/frontends/gtkui.py`)

* **„Als Standard speichern“ vernichtete Einstellungen:** Die
  Konfigurationsdatei wurde jedes Mal komplett neu geschrieben – ein von Hand
  gepflegter Abschnitt `[tags]` oder Schlüssel wie `audio_crc` und
  `sfv_include` waren danach weg. Jetzt wird die vorhandene Datei ergänzt
  (neue Funktion `save_defaults`, ohne GTK testbar); eine unlesbare Datei
  wird nicht überschrieben, sondern gemeldet.
* **`[tags]` und `[build]`** aus der Konfiguration gelten jetzt auch hier
  (siehe 8.1).
* Der Zurücknehmen-Dialog zeigte das interne Pseudofeld `#containers` als
  Tagnamen; der Tooltip nennt jetzt auch Tag-Läufe.

## 13. Prüfungen, Rückgängig, Dateiauswahl

* **Vorlagenprüfung** (`releaser/checks.py`): `#Grp`, `#Cd`, `#Cd2`, `#Ext`
  und `#Fmt` gibt es nur in Namensmustern. In einer .skl landen sie wörtlich
  in der NFO – die Prüfung meldete das nicht, weil sie das Vokabular der
  Namensmuster benutzte. Sie prüft jetzt gegen die SKL-Tags.
* **Rückgängig-Protokoll** (`releaser/undo.py`): Ein einzelner beschädigter
  Eintrag machte das ganze Protokoll unlesbar – auch alles andere darin ließ
  sich nicht mehr zurücknehmen. Beschädigte Einträge werden jetzt übergangen.
* **Dateiauswahl** (`releaser/browse.py`): Andere Ein-/Ausgabefehler als
  „keine Berechtigung“ (etwa auf Netzlaufwerken) kamen als unbehandelter
  Systemfehler statt als Meldung.

## 14. Build-Skript (`packaging/build.sh`)

Die Vorabprüfung importierte zuerst PyInstaller und suchte erst danach das
veraltete PyPI-Paket `pathlib`. PyInstaller scheitert aber gerade an diesem
Paket, und fehlt PyInstaller ganz, kam der eigentliche Hinweis nie zum Zug.
Die Reihenfolge ist umgedreht. Damit laufen auch die beiden zuvor roten Tests
in `tests/test_packaging.py`; der Test für eine „saubere Umgebung“ wird ohne
installiertes PyInstaller übersprungen statt fehlzuschlagen.

## 15. Dokumentation

* README: Kommentar zu `companion_prefix` widersprach dem Verhalten (das
  Präfix gilt standardmäßig auch für .sfv/.m3u; `prefix_all = false` schaltet
  das ab); „drei“ Namens-Tags waren tatsächlich fünf (`#Fmt` fehlte);
  Testzahl aktualisiert; Verweis auf diese Datei.
* Veraltete Kommentare in `naming.py` (Präfixregel) und
  `frontends/__init__.py` („geplant: Desktop und Web“ – beides existiert).
* Version auf **0.22.1** (`pyproject.toml`, `releaser/__init__.py`).

## 16. Nachkontrolle, AppImage und englische README

Beim zweiten Durchgang und beim Bau des AppImage kamen noch diese Punkte
hinzu:

* **Die Oberfläche im AppImage stürzte beim Start ab** (*schwer*).
  PyInstaller bündelte PyGObjects GTK-Overrides (`gi.overrides.Gtk`,
  `gi.overrides.Gdk`) nur, wenn sein GTK-3-Hook griff. Auf einem Rechner mit
  ausschließlich GTK 4 fehlten sie; die Oberfläche brach mit
  „`Gtk.TextBuffer.set_text() takes exactly 3 arguments`“ ab. Sie stehen jetzt
  ausdrücklich in `packaging/pyinstaller.spec`.
* **Grafikbibliotheken des Wirts im Bündel.** Über die Gdk-/cairo-Typelibs
  kamen X11, xcb, cairo, fontconfig, freetype und Verwandte ins Bündel – und
  wären neben dem GTK des Wirts in einer zweiten Fassung geladen worden. Sie
  bleiben jetzt draußen (dieselben Namen stehen auf der Ausschlussliste der
  AppImage-Gemeinschaft); das Bündel wurde dadurch 3 MB kleiner.
* **`build.sh`:** warnt, wenn der bauende Interpreter GTK 4 nicht importieren
  kann (sonst entstand still ein AppImage ohne Oberfläche); der Interpreter
  ist über `PYTHON=` wählbar; `appimagetool` läuft ohne FUSE, also auch in
  Containern und CI; der Download-Hinweis nennt die aktuelle Adresse
  (`AppImage/appimagetool` statt des eingestellten `AppImageKit`).
* **Unsichtbares Zeichen im Quelltext:** Die BOM-Korrektur aus 2.1 stand als
  wörtliches U+FEFF in `cue.py` (und im Test) – funktionsfähig, aber
  unsichtbar und von manchem Editor stillschweigend entfernt. Jetzt als
  Escape-Sequenz `"\ufeff"`.
* **Dokumentation:** Die README beschrieb die M3U noch mit
  Rückwärts-Schrägstrichen als Voreinstellung und nannte
  `$XDG_CONFIG_HOME` nicht als Suchort; `EINRICHTUNG.md` nannte eine veraltete
  Testzahl; eine Zeile der Tabelle in 8.1 war ungenau (die Weboberfläche las
  `case` und `pipeline` schon vorher über die Kommandozeile).
* **Englische README** (`README.en.md`): vollständige Übersetzung, beide
  Fassungen verweisen aufeinander. `tests/test_readme.py` prüft jetzt beide
  gleichermaßen (Kommandos, Modulbaum, Testzahl) und dazu die Testzahl in
  `EINRICHTUNG.md`.
* **AppImage veröffentlicht** – zunächst als Datei unter `releases/`, seit
  dem Release-Workflow (Abschnitt 17) als GitHub-Release mit `SHA256SUMS`.
  Download-Hinweise in beiden README-Fassungen.

Das AppImage wurde selbst geprüft: ohne Python und ohne `PATH`
(`env -i`) läuft der komplette Ablauf durch (taggen, umbenennen, NFO, SFV,
M3U; `verify` meldet „3 ok“), und die Oberfläche startet unter Xvfb ohne
Fehler. Es braucht glibc 2.38 oder neuer (Ubuntu 24.04, Linux Mint 22,
Debian 13, Fedora 39 und neuer) und für die Oberfläche GTK 4 des Systems.

## 17. Release-Workflow

`.github/workflows/release.yml` baut das AppImage bei jedem Versions-Tag
(`v*`) auf GitHub Actions und veröffentlicht es als Release – statt es als
Datei ins Repository zu legen, wo jede Version die Historie um gut 20 MB
vergrößert.

Ablauf: Systempakete (GTK 4, WebKitGTK, xvfb, ffmpeg) → Python-Umgebung mit
PyGObject aus dem System → Abgleich von Tag, `__version__` und
`pyproject.toml` → pyflakes und komplette Testsuite → `appimagetool` 1.9.1
mit geprüfter SHA-256 → Bau → Bündeltests einschließlich Start der
Oberfläche → AppImage ohne Python und ohne `PATH` gestartet → Umbenennen,
Prüfsumme → Release mit AppImage und `SHA256SUMS` und zweisprachigen
Hinweisen. Veröffentlicht wird nur, wenn alle Schritte davor bestanden haben;
nur dieser letzte Schritt hat Schreibrecht. Ein erneuter Lauf für dasselbe
Tag ersetzt die Dateien, statt zu scheitern.

Geprüft mit `actionlint` (samt `shellcheck`) und durch einen vollständigen
Nachbau des Build-Jobs in einer frischen Kopie des Repositorys. Ein Test in
`tests/test_packaging.py` hält die wesentlichen Eigenschaften fest.

Der erste Lauf auf GitHub zeigte eine Lücke, die lokal nicht auffallen
konnte: Auf dem Runner (normaler Benutzer, Ubuntu 24.04) darf WebKits Sandbox
keine Namespaces anlegen, und der Webprozess stürzte ab. Der Workflow setzt
dafür `WEBKIT_DISABLE_SANDBOX_THIS_IS_DANGEROUS` – der Browser-Test startete
seinen Prüfstand aber mit einer leeren Umgebung, die Variable kam nie an. Er
reicht sie jetzt durch, wenn sie gesetzt ist.

Seit das erste Release steht, liegt das AppImage nicht mehr im Repository
(`releases/` entfernt); die Download-Hinweise zeigen auf die Release-Seite.
Jede Version im Repository hätte die Historie um gut 20 MB vergrößert – die
bereits eingecheckte Datei bleibt in der Historie, weil ein Umschreiben der
Historie jeden vorhandenen Klon ungültig machen würde.

Außerdem: `upload-artifact`/`download-artifact` auf die ersten Fassungen mit
Node 24 (v6/v7), und ein Test prüft am *gebauten* Bündel, dass keine der
ausgeschlossenen Grafikbibliotheken darin steckt – welche Bibliotheken
PyInstaller hereinzieht, hängt vom Rechner ab, auf dem gebaut wird.

## Neue Tests

64 Tests, verteilt auf die jeweils zuständige Testdatei und dort
unter der Überschrift „Korrekturen (Fehlerdurchsicht)“ bzw. „Oberfläche im
Bündel“ zu finden:
`test_audio.py`, `test_extras.py`, `test_skl.py`, `test_tagwriter.py`,
`test_sfv_m3u.py`, `test_naming.py`, `test_checks.py`, `test_undo.py`,
`test_service.py`, `test_api.py`, `test_uistate.py`, `test_web.py`,
`test_gtkui.py`, `test_packaging.py`, dazu die auf beide Sprachfassungen
erweiterten Prüfungen in `test_readme.py`.
