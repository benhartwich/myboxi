# Myboxi-Hardware (Raspberry Pi 4 oder Zero 2 W)

Referenzaufbau für das Image aus `image/`. Andere Pins lassen sich über `/etc/myboxi-agent/myboxi-agent.env` einstellen (`MYBOXI_AGENT_PIN_*`).

## Einkaufsliste

| Teil | Hinweis |
|---|---|
| Raspberry Pi 4 (2 GB reichen) oder Raspberry Pi Zero 2 W | Zero 2 W: gleiche Pins, Stiftleiste anlöten; mit dem Image noch nicht auf echter Hardware getestet |
| Gehäuse | 3D-gedruckt, Vorlagen unter app.myboxi.eu/gestalten (`docs/gehaeuse.md`) |
| Netzteil USB-C 5,1 V / 3 A | Offizielles Pi-Netzteil oder Powerbank mit mindestens 3 A |
| microSD-Karte 32 GB, A1 | Markenware; der Stromausfall ist Normalbetrieb |
| NFC-Modul PN532 „V3“ | Per DIP-Schalter auf I2C gestellt |
| NFC-Tags NTAG213 oder NTAG215 | Aufkleber oder Münzen für die Figuren |
| I2S-Verstärker MAX98357A (Breakout) | Mono, 3 W |
| Lautsprecher 3 W, 4 Ω | 40–57 mm Durchmesser |
| 4 Taster | Arcade- oder Drucktaster, schließend |
| Dupont-Kabel (Buchse/Buchse) | Etwa 20 Stück |

## Verdrahtung

Pinnummern sind die physischen Pins der 40-poligen Leiste, dahinter die GPIO-Nummer (BCM).

| Bauteil | Anschluss | Pi-Pin |
|---|---|---|
| PN532 | VCC | 1 (3,3 V) |
| PN532 | GND | 6 (GND) |
| PN532 | SDA | 3 (GPIO2) |
| PN532 | SCL | 5 (GPIO3) |
| MAX98357A | VIN | 2 (5 V) |
| MAX98357A | GND | 9 (GND) |
| MAX98357A | BCLK | 12 (GPIO18) |
| MAX98357A | LRC | 35 (GPIO19) |
| MAX98357A | DIN | 40 (GPIO21) |
| Taster `play_pause` | ein Kontakt / anderer Kontakt | 11 (GPIO17) / 14 (GND) |
| Taster `volume_up` | | 13 (GPIO27) / GND |
| Taster `volume_down` | | 15 (GPIO22) / GND |
| Taster `next` | | 16 (GPIO23) / GND |

- Die Taster schalten gegen GND. Der Pi nutzt interne Pull-ups, Widerstände sind nicht nötig.
- **PN532:** DIP-Schalter auf I2C (bei den üblichen roten „V3“-Modulen: Schalter 1 = ON, 2 = OFF). Versorgung mit 3,3 V, nicht mit 5 V.
- **MAX98357A:** `SD` und `GAIN` offen lassen, das ergibt 9 dB Verstärkung und die Summe aus linkem und rechtem Kanal. Der Lautsprecher kommt an `+`/`−` des Moduls.
- Lautsprecher und NFC-Antenne nicht direkt übereinander, Metall schwächt das NFC-Feld.

## Stereo mit Mikrofon-Platine

Aufbau des Kuschelwürfels und des Stereo-Gehäuses (`docs/gehaeuse.md`): Die Mikrofon-Platine reSpeaker XVF3800 ist per USB die Soundkarte. Ihr Klinkenausgang führt zu einem analogen Stereo-Verstärker, der MAX98357A entfällt.

| Teil | Hinweis |
|---|---|
| reSpeaker XMOS XVF3800 (USB, Ø 100 mm) | Soundkarte, später auch Mikrofon (SPEC §9.8) |
| Verstärker PAM8403 (Platine HW-104) | Analog, 2 × 3 W, 5 V |
| 2 Lautsprecher Visaton FRS 5 X, 8 Ω | |
| Klinkenkabel 3,5 mm | Ein Ende abschneiden, die drei Adern an L, G, R des Verstärkers |
| Abgewinkeltes USB-C-Kabel | reSpeaker an einen USB-Anschluss des Pi |

| Bauteil | Anschluss | Pi-Pin |
|---|---|---|
| PN532 | VCC / GND / SDA / SCL | 1 / 6 / 3 / 5 |
| PAM8403 | 5 V / GND | 4 / 9 |
| Taster `play_pause` | | 11 (GPIO17) / 14 (GND) |
| Taster `volume_up` | | 13 (GPIO27) / 20 (GND) |
| Taster `volume_down` | | 15 (GPIO22) / 25 (GND) |
| Taster `next` | | 16 (GPIO23) / 30 (GND) |

- Lautsprecher an `L OUT` und `R OUT` (je `+` und `−`). Den Minuspol eines Lautsprechers nie mit GND verbinden: Der PAM8403 treibt beide Pole (Brückenschaltung), sonst geht er kaputt.
- Welcher Kontakt eines Tasters an GND kommt, ist egal. Alle GND-Pins sind gleichwertig; die Tabelle verteilt sie nur, damit kein Pin doppelt belegt ist.
- Das Image nimmt eine USB-Soundkarte automatisch als Ausgang, sobald sie steckt (siehe unten).

## Konfiguration im Image

Das Image trägt in `/boot/firmware/config.txt` ein:

```text
dtparam=i2c_arm=on        # PN532
dtparam=i2s=on
dtoverlay=max98357a       # Verstärker als einziges Audiogerät
dtparam=audio=off
dtoverlay=vc4-kms-v3d,noaudio
```

Steckt eine USB-Soundkarte (etwa der reSpeaker), nimmt PipeWire sie als Ausgang: Die Regel `/etc/wireplumber/wireplumber.conf.d/51-myboxi-usb-audio.conf` gibt ihr Vorrang vor dem MAX98357A. Ohne USB-Soundkarte bleibt alles wie oben.

Auf einer Box mit älterem Image legt man die Regel von Hand an (Datei aus `image/files/etc/wireplumber/wireplumber.conf.d/` kopieren, dann `sudo reboot`). Ist es danach zu leise, einmal als Benutzer `myboxi` die Lautstärke der Soundkarte auf 100 % setzen; PipeWire merkt sie sich, die Grenze für das Kind setzt weiter die App (SPEC §9.2):

```text
sudo -u myboxi XDG_RUNTIME_DIR=/run/user/$(id -u myboxi) wpctl set-volume @DEFAULT_AUDIO_SINK@ 1.0
```

## Prüfen

Mit SSH-Zugang (siehe `docs/box-inbetriebnahme.md`, „SSH und Kommandozeile“):

```text
sudo i2cdetect -y 1                       # PN532 erscheint als 24
myboxi doctor
```

`doctor` prüft NFC-Leser, Audio, Netzwerk, Agent und Server und nennt, was fehlt.
