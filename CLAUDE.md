# Farma Blender: instrukcja dla Claude'a

Master rozdaje klatki komputerom slave. Matthew chce, żeby zadaniami sterował głównie Claude.

## Sterowanie

Wszystko robi `farma/ster.py` (pełna lista poleceń: `python3 farma/ster.py -h`). Rozmawia z masterem przez pliki w `dane/`, więc wystarczy dostęp do folderu na głównym komputerze, w którym leży uruchomiona farma. Kopia z GitHuba albo z chmury niczym nie steruje.

- `ster.py stan` pokazuje komputery (temperatura, obciążenie) i zadania.
- `ster.py dodaj film11_stal --klatki 1-5` dodaje zadanie i zwraca jego id.
- `ster.py czekaj ID` czeka do 150 s i mówi, ile zostało. Przy dłuższych renderach sprawdzaj rzadko.
- `ster.py bledy` pokazuje pełne błędy.

„Master nie działa” znaczy, że na głównym komputerze trzeba uruchomić `master.bat`. Przez sam folder nie da się tego zrobić.

## Zasady

- Najpierw kilka klatek na próbę, obejrzyj wynik, potem całość.
- Gotowe klatki są pomijane. Przy zmianie sceny albo rozdzielczości stare pliki trzeba przenieść, inaczej film będzie mieszany.
- `lokalny tak` obciąża kartę głównego komputera. Sprawdź najpierw w `stan`, czy nikt na niej nie renderuje.
- Karta od 85°C w górę: wyłącz ten komputer (`slave NAZWA --wylacz`) i powiedz o tym.
- Nie pokazuj publicznie linku dla slave ani folderu `dane/`: klucz z linku działa jak hasło.
- Przez internet slave łączy się z VPS, a stamtąd tunelem SSH z masterem (`publiczny` i `tunel` w `ustawienia.json`). Stan tunelu pokazuje `stan`.

## Nowe zadanie z własnym skryptem

Dodaj plik w `zadania/`, wzoruj się na istniejących. Pola:

- `folder`: względem folderu projektu, reszta ścieżek jest względem niego.
- `blend`, `skrypt`, `argumenty`, `env`: jak przy `blender -b blend -P skrypt -- argumenty`.
- `pliki`: czego skrypt potrzebuje (wzory z `*`). Slave ma tylko to, plik `.blend` i nic więcej.
- `pliki_klatki`: pliki potrzebne konkretnej klatce. `!` na początku: klatka czeka, aż plik powstanie.
- `wyniki`: jeden lub więcej plików na klatkę, zawsze z numerem klatki.
- Wzory: `{f}` klatka, `{f:4}` z zerami, `{f-240}` z przesunięciem, `{a}` `{b}` `{s}` początek, koniec i krok paczki, `{W}` `{H}` rozmiar.
- Skrypt, który przyjmuje jedną klatkę, wymaga `"paczka": 1`.
