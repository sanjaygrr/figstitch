# figstitch

Combine finished Plotly figures into one figure.

Plotly Express returns complete figures, but `make_subplots` only takes traces. Copying the traces loses log scales, color scales, shapes, annotations and facets, and fails with pies, maps, polar and 3D plots. figstitch moves the whole figure.

![Three Plotly figures in one](docs/example.png)

```bash
pip install git+https://github.com/sanjaygrr/figstitch
```

```python
import plotly.express as px
from figstitch import col, compose, row

fig = compose(col(row(bars, scatter, widths=[2, 1]), world_map))
fig.show()  # a normal go.Figure
```

`compose([a, b])` places figures side by side, and `orientation="v"` on top of each other.

This is an early version. Please open an issue with any figure that comes out wrong.

## Limits

- The result has a fixed size (`width` and `height`), because the space for titles, legends and color bars is calculated in pixels.
- Animations, sliders, range sliders and `updatemenus` are not kept; you get a warning.
- Plotly applies some settings, such as the template and the background color, to the whole figure. If the figures disagree, the first one is used and you get a warning.
- Grouped and stacked bars can be mixed, but not with `barmode="overlay"`.
