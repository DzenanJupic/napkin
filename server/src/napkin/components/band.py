"""band: energy band diagrams of a doped semiconductor or an abrupt pn junction.

Computed, not drawn: the material's data (components/band/materials.yaml,
cited), the dopings, the temperature and the bias give the band edges in
the depletion approximation with Boltzmann statistics and full ionization.
The Fermi level of a neutral region sits at W_F − W_i = kT·arsinh(N/2n_i),
the built-in voltage is the sum of both sides', the depletion width
follows from Poisson's equation, and under bias the quasi-Fermi levels stay
flat through the depletion region and merge over a diffusion length
(low injection: W_Fn − W_Fp = kT·ln(n·p/n_i²)).

The diagram compiles to a `plot` whose params are these formulas, so the
browser recomputes everything as the bias or temperature slider moves, and
the static figure samples the same expressions.
"""

from __future__ import annotations

import math
import re
from functools import cache
from itertools import combinations, product
from typing import Any

import numpy as np
import yaml

from ..blocks import SpecError
from ..paths import components_dir
from ..theme import Theme
from .base import Component, Info, Rendered
from .plot import Plot, build_model, evaluate, params_env, unit_label

K = 8.617333262e-5  # eV/K: Boltzmann's constant over q
Q = 1.602176634e-19  # C
EPS0 = 8.8541878128e-14  # F/cm
PANELS = ("charge", "field", "potential")
LABEL_AT = 0.035  # curve labels this far in from the ends, as a share of the x range
LABEL_GAP = 0.12  # labels at one end this far apart (share of the energy range) are clear
L_SHARE = 16  # the default diffusion length: this share of the widest depletion region
BULK_WIDTH = 1.0  # the x range of a flat-band diagram (no unit: position does not matter)
BULK_SIZE = 0.8  # the bands' height, relative to a plot's: flat bands need little
BAND_SIZE = (1.0, 1.8)  # a junction's, alone and below panels


@cache
def materials() -> dict[str, dict[str, Any]]:
    return yaml.safe_load((components_dir() / "band" / "materials.yaml").read_text())


def _material(name: str) -> dict[str, Any]:
    known = materials()
    if name not in known:
        raise SpecError(f"unknown material `{name}` (known: {', '.join(known)})", "material")
    return known[name]


def _slider(raw: Any, path: str, unit: str = "") -> Any:
    """A value, or a slider as the plot takes it (from [value, min, max]); bare
    numbers get the unit."""
    if isinstance(raw, list):
        if len(raw) != 3:
            raise SpecError("a slider is [value, min, max]", path)
        raw = {"value": raw[0], "min": raw[1], "max": raw[2]}
    if isinstance(raw, dict):
        return {k: _slider(v, f"{path}.{k}", unit) for k, v in raw.items()}
    return f"{raw:g}{unit}" if unit and isinstance(raw, int | float) else raw


def _number(v: float) -> str:
    """`1e+05` -> `1e5`, `2.5e-07` -> `2.5e-7`."""
    return re.sub(r"e\+?(-?)0*(\d)", r"e\1\2", f"{v:.2g}")


def _conc(n: float) -> str:
    return f"{_number(n)} cm⁻³"


class Diagram:
    """The band diagram of a spec, as plot params and curves."""

    def __init__(self, spec: dict[str, Any], theme: Theme):
        self.spec, self.theme = spec, theme
        self.m = _material(spec.get("material", "Si"))
        self.na, self.nd = (self._doping(spec, k) for k in ("p", "n"))
        if not self.na and not self.nd:
            raise SpecError("give a doping: `n` (donors) and/or `p` (acceptors) in cm⁻³")
        self.junction = bool(self.na and self.nd)
        if not self.junction:
            for key in ("bias", "panels", "L"):
                if key in spec:
                    raise SpecError(f"`{key}` needs a pn junction: give both `p` and `n`", key)
        panels = spec.get("panels", [])
        for i, p in enumerate(panels):
            if p not in PANELS:
                raise SpecError(f"unknown panel `{p}` (panels: {', '.join(PANELS)})",
                                f"panels[{i}]")
        self.panels = panels
        self.energy = "W" if theme.symbols == "iec" else "E"  # DIN: W for energy
        self.field = "E" if theme.symbols == "iec" else "\\mathcal{E}"
        self.params = self._params()
        if self.junction:
            self._check_bias()  # before anything takes sqrt(V_bi − U)
            # µm, short enough to see the quasi-Fermi levels merge
            self.params["L"] = self.spec.get("L", round(self._widest() / L_SHARE, 4))
        self.env = params_env({"params": self.params})

    # -- physics --------------------------------------------------------------------

    def _doping(self, spec: dict[str, Any], key: str) -> float:
        if key not in spec:
            return 0.0
        value = evaluate(spec[key], key, {})  # YAML reads `1e16` as a string
        limit, band = (self.m["nv"], "N_V") if key == "p" else (self.m["nc"], "N_C")
        if not 0 < value < limit:
            raise SpecError(f"must lie between 0 and {band} = {_conc(limit)}: above it the "
                            "semiconductor is degenerate, which napkin does not model", key)
        return value

    def _params(self) -> dict[str, Any]:
        m = self.m
        _, b, c = m["varshni"]  # Varshni: only the shift from 300 K matters
        params: dict[str, Any] = {
            "T": _slider(self.spec.get("T", 300), "T", "K"),
            "UT": f"{K}*T",
            "Eg": f"{m['eg']} + {b}*(90000/{300 + c} - T^2/(T + {c}))",
            "ni": f"{m['ni']}*(T/300)^1.5*exp(({m['eg']}/300 - Eg/T)/(2*{K}))",
            "dEc": f"Eg/2 + UT/2*ln({m['nc'] / m['nv']:.6g})",  # W_C − W_i
        }
        if not self.junction:  # W_F = 0
            params["Fi"] = f"UT*asinh({self.nd - self.na:g}/(2*ni))"  # W_F − W_i
            return params
        eps = m["eps_r"] * EPS0
        params |= {
            "NA": self.na, "ND": self.nd,
            "U": _slider(self.spec.get("bias", 0), "bias", "V"),
            "Vbi": "UT*(asinh(NA/(2*ni)) + asinh(ND/(2*ni)))",
            "w": f"1e4*sqrt(2*{eps:.6g}*(Vbi - U)/{Q}*(1/NA + 1/ND))",  # µm
            "wp": "w*ND/(NA + ND)",
            "wn": "w*NA/(NA + ND)",
            "Eip": "UT*asinh(NA/(2*ni))",  # W_i − W_Fp in the p region; W_Fp = 0
        }
        return params

    def _env_at(self, until: str | None = None, **values: float) -> dict[str, float]:
        """The params evaluated with some of them set, up to and including `until`."""
        names = list(self.params)
        keep = names[:names.index(until) + 1] if until else names
        return params_env({"params": {k: values.get(k, self.params[k]) for k in keep}})

    def _range_of(self, name: str) -> tuple[float, float]:
        p = self.params[name]
        if isinstance(p, dict):
            return evaluate(p["min"], f"{name}.min", {}), evaluate(p["max"], f"{name}.max", {})
        v = evaluate(p, name, {})
        return v, v

    def _widest(self) -> float:
        """The depletion width (µm) at the most reverse bias and highest temperature."""
        return max(self._env_at(U=self._range_of("U")[0], T=t)["w"]
                   for t in self._range_of("T"))

    def _check_bias(self) -> None:
        top = self._range_of("U")[1]
        for t in self._range_of("T"):
            env = self._env_at("Vbi", U=top, T=t)
            if env["Vbi"] - top < 4 * env["UT"]:
                raise SpecError(f"a forward bias of {top:g} V reaches the built-in voltage "
                                f"({env['Vbi']:.2f} V at {t:g} K): keep it below "
                                f"{env['Vbi'] - 4 * env['UT']:.2f} V (high injection is not "
                                "modelled)", "bias")

    # -- the plot -------------------------------------------------------------------

    def plot(self) -> dict[str, Any]:
        e = self.energy
        if self.junction:
            lo, hi = self._x_range()
            x = {"var": "x", "min": lo, "max": hi,
                 "label": unit_label("x", "\\mu\\mathrm{m}", self.theme.units)}
        else:
            lo, hi = 0.0, BULK_WIDTH
            x = {"var": "x", "min": lo, "max": hi, "label": "x", "ticks": []}
        right, left = hi - LABEL_AT * (hi - lo), lo + LABEL_AT * (hi - lo)
        if self.junction:
            phi = ("(x < -wp ? 0 : (x < 0 ? (Vbi - U)*(x + wp)^2/(wp*w) : "
                   "(x < wn ? (Vbi - U)*(1 - (wn - x)^2/(wn*w)) : Vbi - U)))")
            ei = f"Eip - {phi}"
        else:
            phi, ei = "0", "-Fi"
        bands: dict[str, Any] = {
            "Ec": {"expr": f"{ei} + dEc", "label": f"{e}_\\mathrm{{C}}", "at": right, "color": 0},
            "Ei": {"expr": ei, "label": f"{e}_\\mathrm{{i}}", "at": right, "color": 0,
                   "style": "dotted"},
            "Ev": {"expr": f"{ei} + dEc - Eg", "label": f"{e}_\\mathrm{{V}}", "at": right,
                   "color": 0},
        }
        if self.junction and self._biased():
            # minority carriers relax over L: n/n0 = 1 + (e^(U/U_T) − 1)·e^(−d/L), written
            # so that it stays positive under strong reverse bias
            bands["EFn"] = {"expr": "x > -wp ? U : UT*ln(exp(U/UT + (x + wp)/L) + 1 - "
                                    "exp((x + wp)/L))",
                            "label": f"{e}_\\mathrm{{Fn}}", "at": right, "color": 1,
                            "style": "dashed"}
            bands["EFp"] = {"expr": "x < wn ? 0 : U - UT*ln(exp(U/UT - (x - wn)/L) + 1 - "
                                    "exp(-(x - wn)/L))",
                            "label": f"{e}_\\mathrm{{Fp}}", "at": left, "color": 2,
                            "style": "dashed"}
        else:
            bands["EF"] = {"expr": "U" if self.junction else "0", "label": f"{e}_\\mathrm{{F}}",
                           "at": right, "color": 1, "style": "dashed"}
        y: dict[str, Any] = {"label": unit_label(e, "\\mathrm{eV}", self.theme.units),
                             "ticks": [], "size": BAND_SIZE[bool(self.panels)]
                             if self.junction else BULK_SIZE}
        if self.junction:  # headroom for the edges' labels; the bottom fits itself
            low, high = self._energy_range()
            y["max"] = round(high + 0.2 * (high - low), 4)
        bottom: dict[str, Any] = {
            "y": y,
            "f": bands}
        if self.junction:
            # −x_p low (W_V is high there), x_n high (W_C is low there)
            bottom["lines"] = {"xp": {"x": "-wp", "label": "-x_\\mathrm{p}", "pos": 0.1},
                               "xn": {"x": "wn", "label": "x_\\mathrm{n}", "pos": 0.94}}
        panels = [self._panel(p, phi) for p in self.panels]
        plot: dict[str, Any] = {"x": x, "params": self.params, "panels": [*panels, bottom]}
        self._place_labels(plot, left, right)
        if "title" in self.spec:
            plot["title"] = self.spec["title"]
        return plot

    @staticmethod
    def _place_labels(plot: dict[str, Any], left: float, right: float) -> None:
        """Each band's label at the left or right end, whichever keeps the labels at
        one end furthest apart (at the current values); the right end on a tie."""
        model = build_model(plot)
        curves = [c for c in model.curves if c.id in plot["panels"][-1]["f"]]
        ends = np.array([left, right])
        ys = {c.id: model.sample(ends, c) for c in curves}
        span = max(float(np.ptp(np.concatenate(list(ys.values())))), 1e-9)

        def gap(sides: tuple[int, ...]) -> float:
            at = [ys[c.id][side] for c, side in zip(curves, sides)]
            same = [abs(a - b) for (a, sa), (b, sb) in combinations(zip(at, sides), 2)
                    if sa == sb]
            return min(min(same, default=span) / span, LABEL_GAP)

        best = max(product((1, 0), repeat=len(curves)), key=lambda s: (gap(s), sum(s)))
        for c, side in zip(curves, best):
            plot["panels"][-1]["f"][c.id]["at"] = right if side else left

    def _energy_range(self) -> tuple[float, float]:
        """The band edges' extremes at the current values: W_C peaks in p, W_V
        bottoms out in n (W_Fp = 0)."""
        env = self.env
        return env["Eip"] + env["dEc"] - env["Eg"] - (env["Vbi"] - env["U"]), \
            env["Eip"] + env["dEc"]

    def _biased(self) -> bool:
        return self._range_of("U") != (0, 0)

    def _x_range(self) -> tuple[float, float]:
        """The widest depletion region, and room on both sides for the quasi-Fermi
        levels to merge: under forward bias U they take about L·U/U_T."""
        env = self._env_at(U=self._range_of("U")[0], T=self._range_of("T")[1])
        forward = max(self._range_of("U")[1], 0) / self.env["UT"]
        margin = max(self.env["L"] * (3 + forward), env["w"] / 2)
        return round(-(env["wp"] + margin), 3), round(env["wn"] + margin, 3)

    def _panel(self, name: str, phi: str) -> dict[str, Any]:
        units = self.theme.units
        if name == "potential":
            return {"y": {"label": unit_label("\\varphi", "\\mathrm{V}", units)},
                    "f": {"phi": {"expr": phi, "label": "\\varphi", "color": 0}}}
        if name == "field":  # kV/cm: (V/µm)·10
            return {"y": {"label": unit_label(self.field, "\\mathrm{kV/cm}", units)},
                    "f": {"field": {"expr": "x < -wp ? 0 : (x < 0 ? -20*(Vbi - U)*(x + wp)/"
                                            "(wp*w) : (x < wn ? -20*(Vbi - U)*(wn - x)/(wn*w)"
                                            " : 0))", "label": self.field, "color": 0}}}
        decade = 10 ** math.floor(math.log10(max(self.na, self.nd)))
        scale = f"10^{{{round(math.log10(decade))}}}\\,\\mathrm{{cm}}^{{-3}}"
        return {"y": {"label": unit_label("\\rho/q", f"({scale})" if units != "in" else scale,
                                          units)},
                "f": {"rho": {"expr": f"x < -wp ? 0 : (x < 0 ? -NA/{decade:g} : "
                                      f"(x < wn ? ND/{decade:g} : 0))", "label": "\\rho/q",
                              "color": 0}}}

    # -- what a click says ----------------------------------------------------------

    def info(self) -> dict[str, Info]:
        env, e = self.env, self.energy
        t = f"{env['T']:.0f} K"
        out = {"Ei": Info("Ei", f"intrinsic level {e}_i: n_i = {_conc(env['ni'])}, "
                                f"{e}_g = {env['Eg']:.3f} eV at {t} ({self.m['name']})")}
        if not self.junction:
            fi = env["Fi"]
            n = env["ni"] * math.exp(fi / env["UT"])
            p = env["ni"] ** 2 / n
            out["Ec"] = Info("Ec", f"conduction band edge: {e}_C − {e}_F = "
                                   f"{env['dEc'] - fi:.3f} eV, n = {_conc(n)}")
            out["Ev"] = Info("Ev", f"valence band edge: {e}_F − {e}_V = "
                                   f"{env['Eg'] - env['dEc'] + fi:.3f} eV, p = {_conc(p)}")
            out["EF"] = Info("EF", f"Fermi level: {e}_F − {e}_i = {fi:+.3f} eV "
                                   f"(n·p = n_i²)")
            return out
        vd = env["Vbi"] - env["U"]
        fn_p = env["UT"] * math.asinh(self.nd / (2 * env["ni"]))
        out["Ec"] = Info("Ec", f"conduction band edge: drops by q(V_bi − U) = {vd:.3f} eV "
                               f"from p to n; {e}_C − {e}_F = {env['Eip'] + env['dEc']:.3f} eV "
                               f"(p), {env['dEc'] - fn_p:.3f} eV (n)")
        out["Ev"] = Info("Ev", f"valence band edge: {e}_F − {e}_V = "
                               f"{env['Eg'] - env['dEc'] - env['Eip']:.3f} eV (p), "
                               f"{env['Eg'] - env['dEc'] + fn_p:.3f} eV (n)")
        flat = f"{e}_i − {e}_F = {env['Eip']:.3f} eV (p), {e}_F − {e}_i = {fn_p:.3f} eV (n)"
        if "EF" in self.plot()["panels"][-1]["f"]:
            out["EF"] = Info("EF", f"Fermi level, flat in equilibrium: {flat}")
        else:
            np_ = env["ni"] ** 2 * math.exp(env["U"] / env["UT"])
            out["EFn"] = Info("EFn", f"electron quasi-Fermi level: {e}_Fn − {e}_Fp = qU = "
                                     f"{env['U']:.3f} eV across the depletion region, "
                                     f"n·p = n_i² e^(U/U_T) = {_number(np_)} cm⁻⁶; merges with "
                                     f"{e}_Fp over L = {env['L']:g} µm")
            out["EFp"] = Info("EFp", f"hole quasi-Fermi level: flat up to x_n, then merges "
                                     f"with {e}_Fn over L = {env['L']:g} µm")
        depletion = (f"w = {env['w']:.3g} µm (x_p = {env['wp']:.3g} µm, "
                     f"x_n = {env['wn']:.3g} µm), N_A·x_p = N_D·x_n")
        out["xp"] = Info("xp", f"edge of the depletion region in p: {depletion}")
        out["xn"] = Info("xn", f"edge of the depletion region in n: {depletion}")
        out["rho"] = Info("rho", f"space charge −qN_A over x_p, +qN_D over x_n: {depletion}")
        out["field"] = Info("field", f"field, peak |{self.field}| = 2(V_bi − U)/w = "
                                     f"{20 * vd / env['w']:.3g} kV/cm at the junction")
        out["phi"] = Info("phi", f"potential: V_bi = {env['Vbi']:.3f} V, V_bi − U = "
                                 f"{vd:.3f} V across {depletion}")
        return out


class Band(Component):
    kind = "band"

    def normalize(self, spec: dict[str, Any]) -> dict[str, Any]:
        spec = dict(spec)
        for key in ("bias", "T"):  # sliders as mappings, so a patch can move one
            if isinstance(spec.get(key), list):
                spec[key] = _slider(spec[key], key)
        Diagram(spec, Theme())
        return spec

    def compile(self, spec: dict[str, Any], theme: Theme) -> dict[str, Any]:
        return Diagram(spec, theme).plot()

    async def render(self, spec: dict[str, Any], theme: Theme) -> Rendered:
        diagram = Diagram(spec, theme)
        rendered = await Plot(self.env).render(diagram.plot(), theme)
        info = diagram.info()
        rendered.info = {k: info.get(k, v) for k, v in rendered.info.items()
                         if k in info or k in ("U", "T")}
        return rendered

    def tex(self, spec: dict[str, Any], theme: Theme) -> str:
        return Plot(self.env).tex(self.compile(spec, theme), theme)

    def set_param(self, spec: dict[str, Any], name: str, value: float) -> dict[str, Any]:
        moved = Plot(self.env).set_param(self.compile(spec, Theme()), name, value)
        return {**spec, {"U": "bias"}.get(name, name): moved["params"][name]}

    def param_text(self, spec: dict[str, Any], name: str) -> str:
        return Plot(self.env).param_text(self.compile(spec, Theme()), name)

    def probe(self, spec: dict[str, Any], element: str, x: float) -> str:
        return Plot(self.env).probe(self.compile(spec, Theme()), element, x)
