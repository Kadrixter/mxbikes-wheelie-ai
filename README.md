# shhh: asystent wheelie do MX Bikes

Nakładka w grze i AI, które trzyma gaz i tylny hamulec przy jeździe na tylnym kole. Ty kierujesz i balansujesz, AI dozuje gaz i hamulec według wiedzy, której bot nauczył się sam w grze. W tym repo jest plugin, skrypt asystenta i cała ta wiedza.

## Zawartość

| Folder | Co jest w środku |
|---|---|
| `plugin/` | `shhh.dlo` (nakładka rysowana w grze), `shhh.ini` (wygląd), `shhh_data/` (czcionka), `claude_telemetry.dlo` (telemetria), `claude_pad.dli` (wirtualny pad, przez który AI daje gaz i hamulec) |
| `asysta/` | `asysta.py` (asystent, menu ustawień, update wiedzy), `mxb.py` (telemetria i pad od strony Pythona), `instalator.py` (źródło instalatora) |
| `wiedza/` | `<motor>/wheelie_state.json`: najlepsze parametry jazdy dla motoru (albo motoru i biegu `_bieg4`, albo trybu „sam gaz” `_gaz`); `wspolne.json`: znaki osi gry |
| `index.json` | lista motorów z rekordem i liczbą prób, data aktualizacji |
| `setupy/` | setup „claude wheelie” do KTM 450 SX-F SM i wynik jego porównania z setupem wyjściowym |
| `zrodla/rust/` | kod źródłowy pluginów (Rust) |

Nazwa folderu w `wiedza/` to `bike_id` z telemetrii gry. Rekord to wynik bota: mniej więcej sekundy na kole plus 1 punkt za każde 100 m.

## Najprościej: instalator

1. Pobierz `shhh_instalator.exe` (ok. 12 MB) z zakładki [Releases](https://github.com/Kadrixter/mxbikes-wheelie-ai/releases/latest). Nie trzeba instalować Pythona. Instalator pobiera aktualne pluginy i program z tego repo, więc potrzebny jest internet.
2. Zamknij grę i uruchom instalator. Sam znajdzie MX Bikes ze Steama (albo wskażesz folder `plugins`), skopiuje pluginy, zainstaluje program w `%LOCALAPPDATA%\Programs\shhh`, zrobi skrót na pulpicie i w menu Start i pobierze wiedzę z tego repo.
3. Instalator sam przypisuje w grze Throttle i Rear brake do **Claude Pad** we wszystkich profilach (wpis w `controls.txt`, kopia jako `controls.txt.przed_shhh`). Gra musi być wtedy zamknięta.
4. Od teraz uruchamiasz skrót **shhh**, a potem grę. Twój gaz (R2/RT) i hamulec tylny (L2/LT) z pada idą do gry przez shhh, więc **bez włączonego shhh gaz nie działa**. Spusty, z których shhh je czyta, zmienisz w menu pod T.

Dlaczego tak: AI może dawać gaz tylko przez Claude Pad. Jeśli w grze gaz jest przypisany bezpośrednio do twojego pada, AI nie ma nad nim kontroli. W Controls przy Throttle i Rear brake powinno być „C1 Axis 2” i „C1 Axis 4” (Claude Pad; numer może się różnić), a nie oś twojego pada.

Wiedzę i ustawienia program trzyma w `%APPDATA%\shhh`. W instalatorze jest też przycisk „Odinstaluj”.

## Instalacja ręczna (Python)

1. Skopiuj zawartość `plugin/` do `MX Bikes\plugins\` i uruchom grę od nowa (gra wczytuje pluginy tylko przy starcie).
2. Skopiuj `asysta/` w dowolne miejsce. Potrzebny jest Python 3 i `pygame-ce` (`pip install pygame-ce`, do padów innych niż Xbox, np. DualSense).
3. Pobierz wiedzę: `python asysta.py --update` (tworzy folder `motory/` obok skryptu).
4. W grze, w Controls, przypisz gaz i hamulec tylny do Claude Pad: `python asysta.py --bind gaz`, potem `--bind tyl`, i w ciągu 15 s kliknij odpowiednią akcję. Resztę (kierownica, jeździec, przedni hamulec, biegi) zostaw na swoim padzie.
5. Uruchom `python asysta.py` i wyjedź na tor.

## Obsługa

- **T** otwiera ustawienia. Strzałki albo krzyżak wybierają, Enter albo krzyżyk zatwierdza, T, Esc albo kółko zamyka. W ustawieniach przypiszesz gaz, hamulec tylny, włączanie AI i ukrywanie nakładki (klawisz, przycisk pada, spust albo gałkę) i zrobisz **Update wiedzy** z tego repo.
- Domyślnie **R** włącza i wyłącza AI, a **Q** pokazuje i ukrywa nakładkę. Przypisania zapisują się w `asysta.json`.
- Klawisze działają tylko wtedy, gdy na wierzchu jest okno MX Bikes. Przyciski pada działają zawsze.
- Przy wyłączonym AI asystent przepisuje twój gaz i hamulec na Claude Pad, więc jeździsz normalnie.
- Hamulec wciśnięty ponad połowę oddaje ci sterowanie. Gleba albo pauza wyłącza AI. Przy przekręceniu do tyłu AI zdejmuje gaz i hamuje.
- Wygląd nakładki ustawiasz w `MX Bikes\plugins\shhh.ini`: pozycja, rozmiar, kolory, przezroczystość tła, paski. Zmiany działają od razu.

## Update wiedzy

Asystent pobiera `index.json` i podmienia lokalną wiedzę tylko wtedy, gdy rekord w repo jest wyższy niż lokalny. Stara wiedza zostaje w kopii `wheelie_state.przed_update_<data>.json`. Repo i gałąź ustawia się w `asysta.json` (`github`, `galaz`).

## Licencje

Czcionka `shhh_data/RobotoMono-Regular.fnt` to Roboto Mono (Google), licencja Apache 2.0, przekonwertowana do formatu `.fnt` gry.
