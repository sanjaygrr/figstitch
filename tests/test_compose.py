import plotly.express as px
import plotly.graph_objects as go
import pytest

from figstitch import col, compose, row

iris = px.data.iris()
tips = px.data.tips()
world = px.data.gapminder().query("year == 2007")

FIGURES = {
    "scatter": lambda: px.scatter(iris, x="sepal_width", y="sepal_length", color="species"),
    "coloraxis": lambda: px.scatter(iris, x="sepal_width", y="sepal_length", color="petal_length"),
    "heatmap": lambda: px.density_heatmap(tips, x="total_bill", y="tip"),
    "histogram": lambda: px.histogram(tips, x="total_bill", color="sex"),
    "bars": lambda: px.bar(tips, x="day", y="tip", color="sex", barmode="group"),
    "facets": lambda: px.scatter(tips, x="total_bill", y="tip", facet_col="sex", facet_row="time"),
    "log": lambda: px.scatter(world, x="gdpPercap", y="lifeExp", log_x=True),
    "pie": lambda: px.pie(tips, names="day", values="tip"),
    "geo": lambda: px.choropleth(world, locations="iso_alpha", color="lifeExp"),
    "scene": lambda: px.scatter_3d(iris, x="sepal_width", y="sepal_length", z="petal_width"),
    "polar": lambda: px.line_polar(px.data.wind(), r="frequency", theta="direction"),
    "ternary": lambda: px.scatter_ternary(px.data.election(), a="Joly", b="Coderre", c="Bergeron"),
    "map": lambda: px.scatter_map(px.data.carshare(), lat="centroid_lat", lon="centroid_lon"),
    "image": lambda: px.imshow([[1, 2], [3, 4]]),
    "sunburst": lambda: px.sunburst(tips, path=["day", "sex"], values="tip"),
    "marginal": lambda: px.scatter(iris, x="sepal_width", y="sepal_length", marginal_y="violin"),
    "graph_objects": lambda: go.Figure(go.Heatmap(z=[[1, 2], [3, 4]])),
    "empty": lambda: go.Figure(),
}


@pytest.mark.parametrize("name", FIGURES)
def test_every_kind_of_figure(name):
    first, second = FIGURES["scatter"](), FIGURES[name]()
    before = second.to_json()
    fig = compose([first, second])
    assert len(fig.data) == len(first.data) + len(second.data)
    assert second.to_json() == before


def test_axes_are_kept_and_moved():
    fig = compose([FIGURES["log"](), FIGURES["log"]()])
    assert fig.layout.xaxis2.type == "log"
    assert fig.layout.xaxis2.title.text == "gdpPercap"
    assert fig.layout.xaxis.domain[1] < fig.layout.xaxis2.domain[0]
    assert fig.data[1].xaxis == "x2" and fig.data[1].yaxis == "y2"


def test_facets_keep_their_links():
    fig = compose([FIGURES["scatter"](), FIGURES["facets"]()])
    assert {t.xaxis for t in fig.data[3:]} == {"x2", "x3", "x4", "x5"}
    assert fig.layout.xaxis3.matches == "x2"
    assert len(fig.layout.annotations) == 4


def test_each_figure_keeps_its_color_scale():
    a = px.imshow([[1, 2]], color_continuous_scale="Reds")
    b = px.imshow([[1, 2]], color_continuous_scale="Blues")
    fig = compose([a, b])
    assert fig.data[1].coloraxis == "coloraxis2"
    assert fig.layout.coloraxis.colorscale == a.layout.coloraxis.colorscale
    assert fig.layout.coloraxis2.colorscale == b.layout.coloraxis.colorscale


def test_histograms_do_not_share_bins():
    fig = compose([px.histogram(tips, x="tip"), px.histogram(tips, x="total_bill")])
    assert fig.data[0].bingroup != fig.data[1].bingroup


def test_grouped_and_stacked_bars_together():
    stacked = px.bar(tips, x="day", y="tip", color="sex")
    fig = compose([FIGURES["bars"](), stacked])
    assert fig.layout.barmode == "relative"
    assert fig.data[0].offsetgroup != fig.data[1].offsetgroup
    assert fig.data[2].offsetgroup == fig.data[3].offsetgroup


def test_shapes_and_annotations():
    a = go.Figure(go.Scatter(x=[0, 1], y=[0, 1]))
    b = go.Figure(a).add_hline(y=0.5).add_annotation(x=0, y=0, text="here")
    fig = compose([a, b])
    assert (fig.layout.shapes[0].xref, fig.layout.shapes[0].yref) == ("x2 domain", "y2")
    assert (fig.layout.annotations[0].xref, fig.layout.annotations[0].yref) == ("x2", "y2")


def test_scatter_matrix_gets_its_own_axes():
    matrix = px.scatter_matrix(tips[["tip", "total_bill", "size"]])
    fig = compose([FIGURES["scatter"](), matrix])
    assert fig.data[3].xaxes == ("x2", "x3", "x4")
    assert fig.data[3].yaxes == ("y2", "y3", "y4")
    assert fig.layout.xaxis.domain[1] < fig.layout.xaxis2.domain[0]
    assert fig.layout.yaxis2.domain[0] > fig.layout.yaxis3.domain[1]


def test_candlestick_range_slider():
    candles = go.Figure(go.Candlestick(open=[1, 2], high=[3, 4], low=[0, 1], close=[2, 3]))
    with pytest.warns(UserWarning, match="range sliders"):
        fig = compose([FIGURES["scatter"](), candles])
    assert fig.layout.xaxis2.rangeslider.visible is False


def test_different_templates_warn():
    dark = px.scatter(iris, x="sepal_width", y="sepal_length", template="plotly_dark")
    with pytest.warns(UserWarning, match="template"):
        compose([FIGURES["scatter"](), dark])


def test_animations_warn():
    moving = px.scatter(px.data.gapminder(), x="gdpPercap", y="lifeExp", animation_frame="year")
    with pytest.warns(UserWarning, match="frames"):
        compose([moving])


def test_legends_do_not_mix():
    line = go.Figure(go.Scatter(y=[1, 2]))
    pair = go.Figure([go.Scatter(y=[1, 2]), go.Scatter(y=[2, 1])])
    fig = compose([FIGURES["scatter"](), line, pair])
    assert [t.showlegend for t in fig.data] == [True, True, True, False, True, True]
    assert {t.legend for t in fig.data[4:]} == {"legend2"}
    assert [t.name for t in fig.data[4:]] == ["trace 0", "trace 1"]


def test_nested_sizes():
    a = go.Figure(go.Scatter(y=[1]))
    fig = compose(col(row(a, a, widths=[3, 1]), a), width=1000, height=800)
    wide, narrow, bottom = (fig.layout[k].domain for k in ("xaxis", "xaxis2", "xaxis3"))
    assert wide[1] - wide[0] > 3 * (narrow[1] - narrow[0])
    assert bottom[1] - bottom[0] > wide[1] - wide[0]
    assert fig.layout.yaxis3.domain[1] < fig.layout.yaxis.domain[0]


def test_bad_input():
    with pytest.raises(ValueError):
        row()
    with pytest.raises(ValueError):
        row(go.Figure(), widths=[1, 2])
    with pytest.raises(TypeError):
        row("figure")
    with pytest.raises(ValueError, match="space"):
        compose([FIGURES["scatter"]()] * 5, width=300)


def test_continuous_color_does_not_grow_a_legend():
    line = px.line(x=[1, 2], y=[1, 2])
    countries = px.choropleth(locations=["CHL", "ARG"], color=[1, 2])
    fig = compose([line, countries])
    assert fig.data[-1].showlegend is False
    assert "legend2" not in fig.layout
    assert fig.layout.coloraxis.colorbar.x > fig.layout.geo.domain.x[1]

    mapped = px.choropleth_map(locations=["CHL", "ARG"], color=[1, 2])
    fig = compose([line, mapped])
    assert fig.data[-1].showlegend is False
    assert "legend2" not in fig.layout

    heat = px.density_heatmap(x=[1, 1, 2], y=[1, 2, 2])
    fig = compose([line, heat])
    assert fig.data[-1].showlegend is False

    discrete = px.choropleth(locations=["CHL", "ARG", "PER"], color=["a", "b", "a"])
    fig = compose([line, discrete])
    assert [t.showlegend for t in fig.data if t.type == "choropleth"] == [True, True]


def test_several_color_scales_do_not_grow_a_legend():
    tips = px.data.tips()
    facets = px.density_heatmap(tips, x="total_bill", y="tip", facet_col="sex")
    maps = go.Figure([go.Choropleth(locations=[c], z=[1]) for c in ("CHL", "ARG")])
    for figure in (facets, maps):
        fig = compose([figure])
        assert [t.showlegend for t in fig.data] == [False, False]
        assert "legend" not in fig.to_dict()["layout"]

    # A real legend beside it keeps its entries, and an explicit one is obeyed.
    mixed = go.Figure([go.Scatter(y=[1, 2], name="a"), go.Scatter(y=[2, 1], name="b"),
                       go.Heatmap(z=[[1, 2]])])
    assert [t.showlegend for t in compose([mixed]).data] == [True, True, False]
    maps.update_traces(showlegend=True)
    assert [t.showlegend for t in compose([maps]).data] == [True, True]


def _line(**kwargs):
    return dict(type="line", x0=0, x1=1, y0=0, y1=1, showlegend=True, **kwargs)


def test_shape_legend_is_kept():
    shapes = go.Figure().add_shape(**_line(name="Threshold"))
    shapes.update_layout(legend=dict(title_text="Limits", bgcolor="red"))
    fig = compose([shapes])
    assert fig.layout.legend.title.text == "Limits"
    assert fig.layout.legend.bgcolor == "red"
    assert fig.layout.shapes[0].showlegend is True


def test_shapes_in_a_second_legend():
    shapes = go.Figure().add_shape(**_line(name="a", legend="legend2", legendgroup="g"))
    shapes.update_layout(legend2=dict(title_text="Limits"))
    fig = compose([px.line(x=[1, 2], y=[1, 2]), shapes])
    shape = fig.layout.shapes[0]
    assert fig.layout[shape.legend].title.text == "Limits"
    assert fig.layout[shape.legend].x > shape.x1
    assert shape.legendgroup == "f2-g"


def test_unnamed_shapes_keep_their_names():
    other = go.Figure().add_shape(**_line())
    shapes = go.Figure().add_shape(**_line()).add_shape(**_line(label_text="Limit"))
    fig = compose([other, shapes])
    assert [s.name for s in fig.layout.shapes] == ["shape 0", "shape 0", None]
    assert [s.legend for s in fig.layout.shapes] == ["legend", "legend2", "legend2"]


def test_traces_and_shapes_share_a_legend():
    mixed = go.Figure(go.Scatter(y=[1, 2], name="a")).add_shape(**_line(name="b"))
    mixed.add_trace(go.Heatmap(z=[[1, 2]]))
    fig = compose([mixed])
    assert [t.showlegend for t in fig.data] == [True, False]
    assert fig.data[0].legend == fig.layout.shapes[0].legend == "legend"

    mixed.update_layout(showlegend=False)
    fig = compose([mixed, px.line(x=[1, 2], y=[1, 2], color=["a", "b"])])
    assert fig.layout.shapes[0].showlegend is False


def test_axes_without_traces_stay_in_their_panel():
    shapes = go.Figure().add_shape(**_line()).update_layout(xaxis_title="x", yaxis_title="y")
    fig = compose([px.line(x=[1, 2], y=[1, 2]), shapes])
    assert (fig.layout.xaxis2.anchor, fig.layout.yaxis2.anchor) == ("y2", "x2")
