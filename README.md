# MX Bikes: wiedza bota wheelie

Parametry, których bot nauczył się w MX Bikes przy jeździe na tylnym kole. Z tego repo pobiera je opcja „update wiedzy” w nakładce asystenta (`asysta.py`, klawisz T, potem „Update wiedzy”).

## Zawartość

- `index.json`: lista motorów z rekordem i liczbą prób, data aktualizacji.
- `wiedza/<motor>/wheelie_state.json`: najlepsze parametry jazdy dla motoru (albo motoru i biegu, np. `_bieg4`, albo trybu „sam gaz”, `_gaz`).
- `wiedza/wspolne.json`: znaki osi wspólne dla gry.

Nazwa folderu to `bike_id` z telemetrii gry. Rekord to wynik bota: mniej więcej sekundy na kole plus 1 punkt za każde 100 m.

## Jak działa update

Asystent pobiera `index.json` i podmienia lokalną wiedzę tylko wtedy, gdy rekord w repo jest wyższy niż lokalny. Stara wiedza zostaje w kopii `wheelie_state.przed_update_<data>.json`.

Wiedzę wysyła tu skrypt `publikuj_wiedze.py`.
