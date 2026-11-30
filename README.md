# xTool USB Saver

Ein Programm, mit dem du xTool-Studio-Projekte direkt auf einem USB-Stick speichern kannst. Du bearbeitest ein Projekt in xTool Studio, und der Saver speichert den aktuellen Stand auf dem Stick.

## Warum?

Bei Projekten wie dem Tag der offenen Tür an der Schule ist es oft aufwendig, den Überblick zu behalten: Dateien müssen aus xTool Studio auf einen USB-Stick und später auf einen anderen Mac übertragen werden. Das kann schnell unübersichtlich werden. Dieses Tool richtet sich an die Schülerseite. Für die Lehrerseite gibt es den [xTool USB Opener](https://github.com/Amon0816/xTool-USB-Opener).

## Wie funktioniert es?

Der Saver steuert den Speichervorgang in xTool Studio und speichert das aktuell aktive Projekt als `.xs`-Datei auf dem ausgewählten USB-Stick. Er fügt keine anderen Projekte hinzu; xTool Studio speichert den aktuellen Stand.

Alle Arbeitsflächen innerhalb eines Projekts bleiben gemeinsam in einer Projektdatei. Wenn mehrere Projekttabs in xTool Studio geöffnet sind, wird der aktive Tab gespeichert.

Nach dem ersten Speichern läuft der Job weiter und sichert Änderungen alle zehn Sekunden, solange xTool Studio im Vordergrund ist. Wenn eine andere App aktiv ist, wartet der Saver, ohne den Fokus zu ändern. Wird der Stick ausgeworfen, pausiert der Job. Beim Anschließen eines Sticks wird dieser als Speicherziel verwendet und der Job setzt sich fort.

## Unterstützte Plattformen

Aktuell wird nur macOS unterstützt. Eine Windows-Version ist noch nicht enthalten.

## Bilder

![Screenshot der xTool-USB-Saver-Oberfläche](Media/Software_Gestoppt.png)

<a href="https://1drv.ms/v/c/507A5650E1EDFDC3/IQDEEfgDDh11RZUyZ3C-kFZjAYBk0jzxcDqD8aQ83UutjaU?e=TcaR6y" target="_blank" rel="noopener noreferrer">Demo-Video auf OneDrive ansehen</a>

## Installation

**Python:** [Download](https://www.python.org/downloads/)

**Das Tool selbst:** Gehe in den [macOS-Ordner dieses Repositorys](MacOS) und lade die `.py`-Datei aus dem Versionsordner herunter.

## Ausführung

**macOS:**

Öffne das Terminal und gib `python3` ein (mit einem Leerzeichen hinter der 3). Ziehe anschließend die heruntergeladene `.py`-Datei per Drag & Drop in das Terminal und drücke die Eingabetaste.

Beim ersten Start kann macOS unter **Systemeinstellungen → Datenschutz & Sicherheit → Bedienungshilfen** eine Freigabe für die App verlangen, mit der Python gestartet wird.

## Achtung

Dieses Projekt steht in keinem Zusammenhang mit der Firma xTool und wird weder von xTool entwickelt noch offiziell unterstützt.
