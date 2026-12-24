from __future__ import annotations

import copy
import re
import warnings
from dataclasses import dataclass

import plotly.graph_objects as go

# Layout objects that plotly numbers (xaxis, xaxis2, ...).
SUBPLOTS = ("scene", "polar", "ternary", "smith", "geo", "mapbox", "map")
NUMBERED = ("xaxis", "yaxis", "coloraxis", "legend", *SUBPLOTS)
KEY = re.compile(rf"^({'|'.join(NUMBERED)})(\d*)$")

# Trace attributes whose value is shared between traces with the same name.
GROUPS = (
    "alignmentgroup", "bingroup", "legendgroup", "offsetgroup", "scalegroup", "stackgroup",
)
# Traces that plotly leaves out of the legend by default.
NO_LEGEND = (
    "choropleth", "choroplethmap", "choroplethmapbox", "cone", "densitymap", "densitymapbox",
    "heatmap", "heatmapgl", "histogram2d", "isosurface", "mesh3d", "streamtube", "surface", "volume",
)
BARS = ("bar", "histogram", "waterfall", "funnel")

# Layout settings that plotly applies to the whole figure.
SHARED = (
    "bargap", "bargroupgap", "barnorm", "boxmode", "boxgap", "violinmode", "violingap",
    "hovermode", "dragmode", "plot_bgcolor", "paper_bgcolor", "font", "colorway",
)

# Space around each figure, in pixels.
LEFT, RIGHT, TOP, TITLE, BOTTOM = 64, 16, 20, 30, 52
COLORBAR = 84


@dataclass
class _Node:
    items: list
    sizes: list
    horizontal: bool


def row(*figures, widths=None):
    """Place figures side by side. Items can be figures, rows or columns."""
    return _node(figures, widths, True)


def col(*figures, heights=None):
    """Place figures on top of each other. Items can be figures, rows or columns."""
    return _node(figures, heights, False)


def _node(items, sizes, horizontal):
    if not items:
        raise ValueError("at least one figure is needed")
    for item in items:
        if not isinstance(item, (_Node, go.Figure)):
            raise TypeError(f"expected a plotly Figure, row or col, got {type(item).__name__}")
    sizes = [1] * len(items) if sizes is None else list(sizes)
    if len(sizes) != len(items) or min(sizes) <= 0:
        raise ValueError("give one positive size per figure")
    return _Node(list(items), sizes, horizontal)


def compose(figures, *, orientation="h", width=None, height=None):
    """Return one ``go.Figure`` with all the figures. The originals are not changed.

    ``figures`` is a ``row``, a ``col`` or a list, which is placed according to
    ``orientation`` ("h" or "v").
    """
    if orientation not in ("h", "v"):
        raise ValueError("orientation must be 'h' or 'v'")
    if not isinstance(figures, _Node):
        figures = _node(tuple(figures), None, orientation == "h")
    columns, rows = _count(figures)
    width = width or max(700, 480 * columns)
    height = height or max(420, 360 * rows)

    cells = list(_cells(figures, 0, 0, width, height))
    out = _Merger(width, height, [fig for fig, _ in cells])
    for fig, box in cells:
        out.add(fig, box)
    return go.Figure({"data": out.data, "layout": out.layout})


def _count(node):
    if not isinstance(node, _Node):
        return 1, 1
    counts = [_count(item) for item in node.items]
    columns, rows = zip(*counts)
    return (sum(columns), max(rows)) if node.horizontal else (max(columns), sum(rows))


def _cells(node, x, y, w, h):
    """Yield (figure, box in pixels from the top left)."""
    if not isinstance(node, _Node):
        yield node, (x, y, w, h)
        return
    for item, size in zip(node.items, node.sizes):
        part = size / sum(node.sizes)
        if node.horizontal:
            yield from _cells(item, x, y, w * part, h)
            x += w * part
        else:
            yield from _cells(item, x, y, w, h * part)
            y += h * part


class _Merger:
    def __init__(self, width, height, figures):
        self.width, self.height = width, height
        self.data = []
        self.used = dict.fromkeys(NUMBERED, 0)
        self.barmodes = {
            f.layout.barmode or "group" for f in figures if any(t.type in BARS for t in f.data)
        }
        self.layout = {
            "width": width,
            "height": height,
            "margin": dict(l=0, r=0, t=0, b=0),
            "annotations": [], "shapes": [], "images": [],
        }
        if len(self.barmodes) == 1:
            self.layout["barmode"] = next(iter(self.barmodes))
        elif self.barmodes:
            self.layout["barmode"] = "relative"
        self.count = 0

    def add(self, fig, box):
        # to_plotly_json shares nested objects with the figure.
        fig = copy.deepcopy(fig.to_plotly_json())
        if fig.get("frames"):
            warnings.warn("animation frames are not kept", stacklevel=3)
        traces, layout = fig["data"], fig.get("layout", {})
        self.count += 1
        prefix = f"f{self.count}-"
        for trace in traces:
            if trace.get("type") == "splom":
                _splom_axes(trace, layout)
        for i, shape in enumerate(layout.get("shapes") or ()):
            # Plotly numbers unnamed shapes, and merging changes their position.
            if shape.get("showlegend") and not (shape.get("name") or _label(shape)):
                shape["name"] = f"shape {i}"

        names = self._names(traces, layout)
        rect = self._rect(traces, layout, box)

        for key, new in names.items():
            value = layout.get(key, {})
            kind = KEY.match(key).group(1)
            if kind in ("xaxis", "yaxis"):
                self._axis(key, value, names, traces, rect)
            elif kind in SUBPLOTS:
                value["domain"] = rect.domain(value.get("domain"))
            elif kind == "coloraxis":
                value["colorbar"] = rect.colorbar(value.get("colorbar"))
            elif kind == "legend":
                rect.legend(value)
            self.layout[new] = value

        for i, trace in enumerate(traces):
            if "legend" in names and "name" not in trace and trace.get("type") != "pie":
                trace["name"] = f"trace {i}"
            self._trace(trace, names, rect, prefix, layout)
            self.data.append(trace)

        for kind in ("annotations", "shapes", "images"):
            for item in layout.get(kind) or ():
                if kind == "shapes":
                    self._shape(item, names, prefix)
                self.layout[kind].append(rect.item(kind, item, names))
        self._title(layout, rect)
        self._shared(layout)

    def _names(self, traces, layout):
        """Map each numbered layout object of the figure to a free name."""
        # Express often writes layout.legend even if the only scale is the color
        # bar. Treating that key as a real legend draws a square beside the bar.
        keys = [k for k in layout if KEY.match(k) and not k.startswith("legend")]
        for t in traces:
            if t.get("type", "scatter") in _cartesian():
                keys += [_long(t.get("xaxis", "x")), _long(t.get("yaxis", "y"))]
            elif t.get("type") == "splom":
                keys += [_long(a) for a in (*t["xaxes"], *t["yaxes"])]
            if _subplot(t):
                keys.append(_subplot(t)[1])
            if "legend" in t:
                keys.append(t["legend"])
            keys += [c["coloraxis"] for c in _dicts(t) if "coloraxis" in c]
        keys += [
            s["legend"] for s in layout.get("shapes") or ()
            if s.get("showlegend") and "legend" in s
        ]
        if _has_legend(traces, layout):
            keys.append("legend")
        names = {}
        for key in dict.fromkeys(keys):
            kind = KEY.match(key).group(1)
            self.used[kind] += 1
            names[key] = kind + (str(self.used[kind]) if self.used[kind] > 1 else "")
        return names

    def _rect(self, traces, layout, box):
        x, y, w, h = box
        title = (layout.get("title") or {}).get("text")
        right = RIGHT
        if _has_legend(traces, layout):
            shown = [str(t.get("name", "")) for t in traces if _in_legend(t)]
            if any(t.get("type") in ("pie", "sunburst") for t in traces):
                shown += [str(v) for t in traces for v in _labels(t)]
            shown += [str(s.get("name") or _label(s)) for s in _legend_shapes(layout)]
            legend = layout.get("legend") or {}
            heading = str((legend.get("title") or {}).get("text") or "")
            right += min(200, 48 + 7 * max(map(len, [*shown, heading]), default=0))
        self_bars = COLORBAR if _has_colorbar(traces, layout) else 0
        # Facet labels on the right side stick out of the plotting area.
        side = [a for a in layout.get("annotations") or () if _is_outside_right(a)]
        right += 18 if side else 0
        inner = (
            x + LEFT,
            y + TOP + (TITLE if title else 0) + (12 if layout.get("annotations") else 0),
            x + w - right - self_bars,
            y + h - BOTTOM,
        )
        if inner[2] - inner[0] < 40 or inner[3] - inner[1] < 40:
            raise ValueError("not enough space for the figures; use a larger width or height")
        return _Rect(self, inner, (x, y, w, h), self_bars)

    def _axis(self, key, axis, names, traces, rect):
        axis["domain"] = rect.span(key[0], axis.get("domain"))
        if "position" in axis:
            axis["position"] = rect.scale("y" if key[0] == "x" else "x", axis["position"])
        slider = axis.get("rangeslider") or {}
        # Candlesticks show a range slider unless it is turned off.
        candles = key[0] == "x" and any(
            t.get("type") in ("candlestick", "ohlc") and _long(t.get("xaxis", "x")) == key
            for t in traces
        )
        if slider.get("visible", bool(slider) or candles):
            warnings.warn("range sliders are not kept", stacklevel=4)
            axis["rangeslider"] = {"visible": False}
        other = "yaxis" if key[0] == "x" else "xaxis"
        if "anchor" not in axis:
            for t in traces:
                if _long(t.get(key[:5], key[0])) == key:
                    axis["anchor"] = _short(_long(t.get(other, other[0])))
                    break
            else:
                # Without traces, plotly would place the axis on the first panel.
                cross = [n for n in names if n.startswith(other)]
                if cross:
                    axis["anchor"] = _short(cross[0])
        for attr in ("anchor", "matches", "overlaying", "scaleanchor"):
            if _long(axis.get(attr)) in names:
                axis[attr] = _short(names[_long(axis[attr])])

    def _trace(self, trace, names, rect, prefix, layout):
        kind = trace.get("type", "scatter")
        if kind in _cartesian():
            for axis in ("xaxis", "yaxis"):
                trace[axis] = _short(names[_long(trace.get(axis, axis[0]))])
        elif kind == "splom":
            for axes in ("xaxes", "yaxes"):
                trace[axes] = [_short(names[_long(axis)]) for axis in trace[axes]]
        if _subplot(trace):
            attr, name = _subplot(trace)
            trace[attr] = names[name]
        if "domain" in _valid(kind):
            trace["domain"] = rect.domain(trace.get("domain"))
        if "legend" in names and "legend" in _valid(kind):
            trace["legend"] = names[trace.get("legend", "legend")]
        if "showlegend" in _valid(kind):
            # The merged figure has more traces, so plotly would show other legends.
            trace["showlegend"] = "legend" in names and _in_legend(trace)
        for part in _dicts(trace):
            if "coloraxis" in part:
                part["coloraxis"] = names[part["coloraxis"]]
            elif "colorbar" in part or part.get("showscale"):
                part["colorbar"] = rect.colorbar(part.get("colorbar"))
        for attr in GROUPS:
            if trace.get(attr):
                trace[attr] = prefix + str(trace[attr])
        if kind in BARS and len(self.barmodes) > 1:
            self._bar(trace, prefix, layout)

    def _shape(self, shape, names, prefix):
        if shape.get("legendgroup"):
            shape["legendgroup"] = prefix + str(shape["legendgroup"])
        if shape.get("showlegend"):
            shape["showlegend"] = "legend" in names
            if shape["showlegend"]:
                shape["legend"] = names[shape.get("legend", "legend")]

    def _bar(self, trace, prefix, layout):
        # barmode is global. In "relative" mode, traces are only stacked when they
        # share offsetgroup, so different groups give the same result as "group".
        mode = layout.get("barmode") or "group"
        if mode == "group":
            trace["offsetgroup"] = trace.get("offsetgroup") or f"{prefix}{len(self.data)}"
            trace["alignmentgroup"] = trace.get("alignmentgroup") or prefix
        elif mode == "overlay":
            warnings.warn(
                "barmode 'overlay' cannot be mixed with other bar modes", stacklevel=5
            )
        else:
            trace["offsetgroup"] = f"{prefix}stack"

    def _title(self, layout, rect):
        title = layout.get("title") or {}
        if title.get("text"):
            x, y, *_ = rect.box
            self.layout["annotations"].append(dict(
                text=title["text"], showarrow=False, xref="paper", yref="paper",
                x=(x + 12) / self.width, y=1 - (y + 8) / self.height,
                xanchor="left", yanchor="top", font={"size": 17, **(title.get("font") or {})},
            ))

    def _shared(self, layout):
        if self.count == 1:
            self.template = layout.get("template")
            if self.template is not None:
                self.layout["template"] = self.template
        elif layout.get("template") != self.template:
            warnings.warn(
                "the template applies to the whole figure; the first one is used", stacklevel=4
            )
        for key in SHARED:
            if key in layout:
                if self.layout.setdefault(key, layout[key]) != layout[key]:
                    warnings.warn(
                        f"layout.{key} applies to the whole figure; the first value is used",
                        stacklevel=4,
                    )
        for key in ("updatemenus", "sliders"):
            if layout.get(key):
                warnings.warn(f"layout.{key} is not kept", stacklevel=4)


class _Rect:
    """Converts the paper coordinates of one figure to those of the final one."""

    def __init__(self, out, inner, box, bars):
        self.out, self.box, self.bars = out, box, bars
        x0, y0, x1, y1 = inner
        self.x = (x0 / out.width, x1 / out.width)
        self.y = (1 - y1 / out.height, 1 - y0 / out.height)

    def scale(self, axis, value):
        low, high = getattr(self, axis)
        return low + value * (high - low)

    def span(self, axis, domain):
        return [min(1, max(0, self.scale(axis, v))) for v in (domain or (0, 1))]

    def domain(self, domain):
        domain = domain or {}
        return {
            **{k: v for k, v in domain.items() if k not in "xy"},
            "x": self.span("x", domain.get("x")),
            "y": self.span("y", domain.get("y")),
        }

    def colorbar(self, bar):
        bar = dict(bar or {})
        bar.update(
            x=self.x[1] + 8 / self.out.width, xanchor="left", xref="paper",
            y=sum(self.y) / 2, yanchor="middle", yref="paper",
            len=self.y[1] - self.y[0], lenmode="fraction", thickness=14,
        )
        return bar

    def legend(self, legend):
        legend.update(
            x=self.x[1] + (8 + self.bars) / self.out.width, xanchor="left", xref="paper",
            y=self.y[1], yanchor="top", yref="paper", orientation="v",
        )

    def item(self, kind, item, names):
        """Move one annotation, shape or image."""
        for axis in "xy":
            # Without a reference plotly uses the first axis, except for images.
            first = axis if f"{axis}axis" in names and kind != "images" else "paper"
            ref = item.get(f"{axis}ref") or first
            size = f"size{axis}"
            if ref == "paper":
                if item.get("type") == "path":
                    warnings.warn("path shapes in paper coordinates are not moved", stacklevel=6)
                for attr in (axis, f"{axis}0", f"{axis}1"):
                    if attr in item and item.get(f"{axis}sizemode") != "pixel":
                        item[attr] = self.scale(axis, item[attr])
                if f"{axis}anchor" in item and item.get(f"{axis}sizemode") == "pixel":
                    item[f"{axis}anchor"] = self.scale(axis, item[f"{axis}anchor"])
                if kind == "images" and size in item:
                    low, high = getattr(self, axis)
                    item[size] *= high - low
            else:
                item[f"{axis}ref"] = _ref(ref, names)
            if str(item.get(f"a{axis}ref", "pixel")) != "pixel":
                item[f"a{axis}ref"] = _ref(item[f"a{axis}ref"], names)
        return item


def _ref(ref, names):
    name, *rest = ref.split(" ")
    return " ".join([_short(names.get(_long(name), _long(name))), *rest])


def _long(ref):
    """'x2' to 'xaxis2'."""
    return re.sub(r"^([xy])(\d*)$", r"\1axis\2", ref) if isinstance(ref, str) else ref


def _short(name):
    return name.replace("axis", "")


def _valid(kind):
    return go.Figure().add_trace({"type": kind}).data[0]._valid_props


def _splom_axes(trace, layout):
    """Write out the axes and domains that plotly gives to a scatter matrix."""
    count = len(trace.get("dimensions") or ())
    for letter in "xy":
        axes = trace.get(f"{letter}axes") or [
            f"{letter}{i + 1 if i else ''}" for i in range(count)
        ]
        trace[f"{letter}axes"] = list(axes)
    # A cell and its gap take 1 / (count - gap) of the space.
    gap = 0.1
    size = 1 / max(count - gap, 1)
    for letter, other in ("xy", "yx"):
        cross = trace[f"{other}axes"]
        for i, name in enumerate(trace[f"{letter}axes"]):
            axis = layout.setdefault(_long(name), {})
            place = i if letter == "x" else count - 1 - i
            axis.setdefault("domain", [place * size, min(1, (place + 1 - gap) * size)])
            axis.setdefault("anchor", cross[-1] if letter == "x" else cross[0])


def _cartesian():
    if not _CARTESIAN:
        for name in dir(go):
            cls = getattr(go, name)
            is_trace = isinstance(cls, type) and getattr(cls, "_parent_path_str", None) == ""
            if is_trace and "xaxis" in getattr(cls, "_valid_props", ()):
                _CARTESIAN.add(cls._path_str)
    return _CARTESIAN


_CARTESIAN: set = set()


def _subplot(trace):
    """(attribute, name) of the subplot of a trace that does not use x and y axes."""
    kind = trace.get("type", "scatter")
    valid = _valid(kind)
    for attr in ("scene", "geo"):
        if attr in valid:
            return attr, trace.get(attr, attr)
    if "subplot" in valid:
        for name in ("polar", "ternary", "smith", "mapbox"):
            if name in kind:
                return "subplot", trace.get("subplot", name)
        return "subplot", trace.get("subplot", "map")
    return None


def _dicts(value):
    """All the nested dicts of a trace."""
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _dicts(child)


def _labels(trace):
    labels = trace.get("labels")
    return () if labels is None or isinstance(labels, dict) else labels


def _label(shape):
    return (shape.get("label") or {}).get("text")


def _legend_shapes(layout):
    shapes = layout.get("shapes") or ()
    return [s for s in shapes if s.get("showlegend") and s.get("visible") is not False]


def _in_legend(trace):
    """Traces drawn with a color scale stay out of the legend unless asked."""
    return bool(trace.get("showlegend", trace.get("type") not in NO_LEGEND))


def _has_legend(traces, layout):
    """Follow the rule of plotly: two traces, a pie, or an explicit showlegend."""
    if layout.get("showlegend") is False:
        return False
    if _legend_shapes(layout):
        return True
    shown = [
        t for t in traces
        if _in_legend(t)
        and t.get("visible") is not False
        and "showlegend" in _valid(t.get("type", "scatter"))
    ]
    return len(shown) > 1 or any(
        t.get("showlegend") or t.get("type") == "pie" or layout.get("showlegend") for t in shown
    )


def _has_colorbar(traces, layout):
    if any(KEY.match(k) and k.startswith("coloraxis") for k in layout):
        return True
    scaled = ("heatmap", "contour", "choropleth", "surface", "histogram2d")
    return any(
        (t.get("type") in scaled and t.get("showscale") is not False)
        or any(d.get("showscale") for d in _dicts(t))
        for t in traces
    )


def _is_outside_right(annotation):
    return annotation.get("textangle") == 90
