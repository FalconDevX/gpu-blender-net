# Farma Blender

Jeden komputer (master) rozdaje klatki. Reszta (slave) tylko się włącza i renderuje na swojej karcie.

## Główny komputer

1. Pobierz to repo (**Code > Download ZIP**) i rozpakuj. Potrzebny jest zainstalowany Blender.
2. W `ustawienia.json` wpisz folder projektu i folder Blendera.
3. Kliknij dwa razy `master.bat`. Zgódź się na pytanie Windows o sieć.
4. Otworzy się panel z linkiem dla innych komputerów.

## Każdy inny komputer

1. Wpisz link z panelu w przeglądarce.
2. Pobierz `slave.bat` i kliknij go dwa razy.

Gotowe. Blender i pliki pobiorą się same z mastera. Następnym razem wystarczy kliknąć `slave.bat`.

**Potrzebne:** Windows 10 lub 11, aktualny sterownik karty, ta sama sieć (najlepiej kabel).

## Panel

- **Dodaj zadanie:** wybierz gotowe z listy albo własny plik `.blend`.
- **Komputery:** włączasz, wyłączasz, wybierasz zadanie i tryb karty.
- Gotowe klatki są pomijane. Żeby policzyć klatkę od nowa, usuń jej plik.
- Gdy komputer padnie, jego klatki przejmie inny.

## Coś nie działa?

- **Link się nie otwiera:** sprawdź, czy to ta sama sieć (nie sieć „dla gości”) i czy okno mastera jest otwarte.
- **„Brak karty”:** zaktualizuj sterownik.
- **Inny folder projektu lub wersja Blendera:** popraw `ustawienia.json`.
- **Usunięcie ze slave:** skasuj folder `%LOCALAPPDATA%\FarmaBlender`.

Link działa jak hasło: slave uruchamia to, co każe master. Podłączaj tylko swoje komputery i tylko w domowej sieci.

Własne gotowe zadania to pliki `.json` w folderze `zadania`.
