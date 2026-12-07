---
title: Trigonometrie für Schwingungen
theme: din
---

# Trigonometrie für Schwingungen

*Beispieldokument für napkin: die Abbildungen eines Lehrbuchkapitels
(Analysis 1 und Signaltheorie) als Blöcke. Im Viewer sind Punkte, Kurven und
markierte Formelteile anklickbar, und die Schieberegler verändern die
Schwingung. Als PDF zeigt jede Abbildung den aktuellen Stand.*

## Einheitskreis

Dreht man den Punkt $(1, 0)$ um den Winkel $x$ (im Bogenmaß) gegen den
Uhrzeigersinn um den Ursprung, landet er bei $P_x = (\cos x, \sin x)$. Die
Spiegelpunkte zeigen die Symmetrien: $P_{\pi - x}$ an der $y$-Achse, $P_{-x}$
an der $x$-Achse. Aus dem rechtwinkligen Dreieck folgt
$\sin^2 x + \cos^2 x = 1$.

```tikz
id: einheitskreis
tikz: |
  \draw[->] (-3,0) -- (3.2,0);
  \draw[->] (0,-2.9) -- (0,3.1);
  \draw[napkinhelper] (0,0) circle (2.4);
  \draw[napkinhelper, dashed] (120:2.4) -- (60:2.4) -- (-60:2.4);
  \draw[napkinaccent, very thick] (2.4,0) arc[start angle=0, end angle=60, radius=2.4];
  \node[napkinaccent] at (32:2.68) {$x$};
  \draw (0,0) -- node[pos=0.6, above left=-1pt] {$1$} (60:2.4);
  \begin{scope}[napkin id=cos]
    \draw[very thick] (0,0) -- node[below] {$\cos x$} (60:2.4 |- 0,0);
  \end{scope}
  \begin{scope}[napkin id=sin]
    \draw[very thick] (60:2.4 |- 0,0) -- node[pos=0.4, right] {$\sin x$} (60:2.4);
  \end{scope}
  \begin{scope}[napkin id=P]
    \fill (60:2.4) circle (1.6pt) node[above right] {$P_x$};
  \end{scope}
  \begin{scope}[napkin id=Q]
    \fill[napkinhelper] (120:2.4) circle (1.6pt) node[above left] {$P_{\pi-x}$};
  \end{scope}
  \begin{scope}[napkin id=R]
    \fill[napkinhelper] (-60:2.4) circle (1.6pt) node[below right] {$P_{-x}$};
  \end{scope}
  \node[below left] at (0,0) {$O$};
  \node[below right] at (2.4,0) {$1$};
  \node[below left] at (-2.4,0) {$-1$};
  \node[above left] at (0,2.4) {$1$};
labels:
  P: Punkt zum Winkel x, Koordinaten (cos x, sin x)
  Q: Spiegelung an der y-Achse, sin(pi - x) = sin x, cos(pi - x) = -cos x
  R: Spiegelung an der x-Achse, sin(-x) = -sin x, cos(-x) = cos x
  cos: cos x, die waagrechte Kathete
  sin: sin x, die senkrechte Kathete
```

Die Werte an den Standardwinkeln lassen sich in Sekunden herleiten: bei
$\frac{\pi}{4}$ ist das Dreieck gleichschenklig, bei $\frac{\pi}{3}$ halbiert
der Fußpunkt ein gleichseitiges Dreieck.

```math
id: werte
tex: |
  \begin{array}{c|ccccc}
  x & 0 & \frac{\pi}{6} & \frac{\pi}{4} & \frac{\pi}{3} & \frac{\pi}{2} \\ \hline
  \htmlId{sin}{\sin x} & 0 & \frac{1}{2} & \frac{\sqrt{2}}{2} & \frac{\sqrt{3}}{2} & 1 \\
  \htmlId{cos}{\cos x} & 1 & \frac{\sqrt{3}}{2} & \frac{\sqrt{2}}{2} & \frac{1}{2} & 0
  \end{array}
labels:
  sin: der Sinus läuft √0/2, √1/2, √2/2, √3/2, √4/2
  cos: der Kosinus läuft dieselbe Folge rückwärts
```

## Graphen

Der Kosinus ist der um $\frac{\pi}{2}$ nach links verschobene Sinus; beide
haben die Periode $2\pi$. Der Tangens hat die Periode $\pi$ und Polstellen bei
$\frac{\pi}{2} + k\pi$.

```plot
id: sincos
x: {var: x, min: -1, max: 6.6, ticks: [pi/2, pi, 3*pi/2, 2*pi]}
y: {min: -1.3, max: 1.3, ticks: [-1, 1]}
f:
  sin: {expr: sin(x), label: \sin x, at: 1.25}
  cos: {expr: cos(x), label: \cos x, at: 5.7}
```

```plot
id: tan
x: {var: x, min: -4.5, max: 4.5, ticks: [-pi, -pi/2, pi/2, pi]}
y: {min: -4, max: 4, ticks: [1]}
f:
  tan: {expr: tan(x), label: \tan x, at: -4.1}
lines:
  pol1: {x: -pi/2}
  pol2: {x: pi/2}
```

## Additionstheoreme

Alle Identitäten folgen aus den beiden Additionstheoremen:

```math
id: additionstheoreme
tex: |
  \begin{aligned}
  \htmlId{cosadd}{\cos(x \pm y)} &= \cos x \cos y \mp \sin x \sin y \\
  \htmlId{sinadd}{\sin(x \pm y)} &= \sin x \cos y \pm \cos x \sin y
  \end{aligned}
labels:
  cosadd: mit y = x folgt cos(2x) = cos²x - sin²x
  sinadd: mit y = x folgt sin(2x) = 2 sin x cos x
```

## Harmonische Schwingung

Jede Überlagerung $A\cos\omega t + B\sin\omega t$ ist eine einzige Schwingung
$C\cos(\omega t - \varphi)$:

```math
id: amplitude-phase
tex: \htmlId{C}{C} = \sqrt{A^2 + B^2}, \qquad \htmlId{phi}{\varphi} = \arctan\frac{B}{A} + \begin{cases} 0, & A > 0 \\ \pi, & A < 0 \end{cases}
labels:
  C: Amplitude, der Betrag des Zeigers (A, B)
  phi: Nullphase; der Arkustangens allein liefert nur für A > 0 den richtigen Quadranten
```

Mit $f = 125\,\mathrm{Hz}$, also $T = 8\,\mathrm{ms}$, liegen die Maxima bei
$t = \tau + kT$ mit der Verzögerung $\tau = \frac{\varphi}{2\pi}\,T$. Für
$A = -1\,\mathrm{V}$, $B = 1\,\mathrm{V}$ ist $C = \sqrt{2}\,\mathrm{V}$ und
$\varphi = \frac{3\pi}{4}$, also $\tau = 3\,\mathrm{ms}$. Die Schieberegler
verändern $A$ und $B$; Amplitude, Periode und Verzögerung wandern mit.

```plot
id: schwingung
x: {var: t, min: -1ms, max: 13.5ms}
y: {label: x(t), unit: V, min: -3.2, max: 3.9}
params:
  A: [-1V, -2V, 2V]
  B: [1V, -2V, 2V]
  f0: 125Hz
  T: 1/f0
  C: hypot(A, B)
  phi: mod(atan2(B, A), 2*pi)
  tau: phi/(2*pi)*T
f:
  x: {expr: C*cos(2*pi*f0*t - phi), label: x(t), domain: [0, 13.5ms]}
lines:
  amplitude: {y: C}
  max1: {from: [tau, 0], to: [tau, C + 0.7]}
  max2: {from: [tau + T, 0], to: [tau + T, C + 0.7]}
  verzoegerung: {from: [0, C + 0.35], to: [tau, C + 0.35], style: dim, label: \tau}
  periode: {from: [tau, C + 0.7], to: [tau + T, C + 0.7], style: dim, label: T}
  amp: {from: [tau + T/2, 0], to: [tau + T/2, -C], style: dim, label: C}
points:
  start: {x: 0, y: A, label: A}
```

## Amplitudenmodulation

Ein Träger mit $f_T = 10\,\mathrm{kHz}$, dessen Amplitude
$x_0 + x_M(t) = 2\,\mathrm{V} + 1\,\mathrm{V}\cdot\cos(2\pi f_M t)$ mit
$f_M = 1\,\mathrm{kHz}$ schwankt. Die Hüllkurve wiederholt sich erst nach
$\frac{1}{f_M} = 1\,\mathrm{ms}$, nicht nach der Trägerperiode
$0{,}1\,\mathrm{ms}$. Mit dem Produktsatz zerfällt $y(t)$ in drei
Schwingungen bei $9$, $10$ und $11\,\mathrm{kHz}$.

```plot
id: am
axes: box
x: {var: t, min: 0, max: 2ms}
y: {label: y(t), unit: V, min: -3.5, max: 3.5}
params:
  x0: 2V
  xM: [1V, 0V, 2V]
  fM: 1kHz
  fT: 10kHz
f:
  y: {expr: (x0 + xM*cos(2*pi*fM*t))*cos(2*pi*fT*t), style: thin, label: y(t)}
  oben: {expr: x0 + xM*cos(2*pi*fM*t), style: dashed, color: accent, label: x_0 + x_M(t), at: 0.25ms}
  unten: {expr: -(x0 + xM*cos(2*pi*fM*t)), style: dashed, color: accent, label: ''}
legend: false
```
