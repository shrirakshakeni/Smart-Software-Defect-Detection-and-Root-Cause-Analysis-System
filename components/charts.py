# components/charts.py - Reusable Plotly chart builders with neon theme

import plotly.graph_objects as go

CHART_BG    = "rgba(0,0,0,0)"
PAPER_BG    = "rgba(0,0,0,0)"
FONT_COLOR  = "#AAB4D0"
GRID_COLOR  = "rgba(255,255,255,0.05)"
PURPLE      = "#8B2CFF"
CYAN        = "#00D9FF"
GREEN       = "#00E5A0"
AMBER       = "#FFB000"
MAGENTA     = "#FF36C9"

LANG_COLORS = {
    "Python":     "#00D9FF",
    "Java":       "#FF8C00",
    "JavaScript": "#FFB000",
    "C":          "#8B2CFF",
}

BUG_COLORS = [PURPLE, CYAN, GREEN, AMBER, MAGENTA, "#FF4444", "#00C6FF", "#7C3AED"]


def _base_layout(**kwargs):
    return dict(
        paper_bgcolor=PAPER_BG,
        plot_bgcolor=CHART_BG,
        font=dict(color=FONT_COLOR, family="Inter, Segoe UI, sans-serif"),
        margin=dict(l=20, r=20, t=30, b=20),
        height=320,
        **kwargs,
    )


def donut_chart(lang_dist: dict, title: str = "") -> go.Figure:
    if not lang_dist:
        fig = go.Figure()
        fig.update_layout(
            **_base_layout(title=dict(text=title, font=dict(color="#F5F7FF", size=14))),
            annotations=[dict(text="No data", x=0.5, y=0.5, font_size=14, showarrow=False)],
        )
        return fig

    labels = list(lang_dist.keys())
    values = [lang_dist[l] for l in labels]
    colors = [LANG_COLORS.get(l, PURPLE) for l in labels]

    fig = go.Figure(go.Pie(
        labels=labels,
        values=values,
        hole=0.6,
        marker=dict(colors=colors, line=dict(color="#070B1D", width=2)),
        textinfo="percent",
        textposition="inside",
        texttemplate="%{percent:.0%}",
        textfont=dict(color="#F5F7FF", size=11),
        hovertemplate="%{label}: %{value} bugs (%{percent})<extra></extra>",
    ))
    total = sum(values)
    fig.update_layout(
        **_base_layout(
            title=dict(text=title, font=dict(color="#F5F7FF", size=14), x=0),
            showlegend=True,
            legend=dict(font=dict(color=FONT_COLOR), bgcolor="rgba(0,0,0,0)"),
            annotations=[dict(text=f"<b>{total}</b><br><span style='font-size:10px'>Total</span>",
                              x=0.5, y=0.5, font=dict(size=16, color="#F5F7FF"),
                              showarrow=False)],
        )
    )
    return fig


def bar_chart(data: dict, title: str = "",
              color: str = PURPLE) -> go.Figure:
    if not data:
        fig = go.Figure()
        fig.update_layout(**_base_layout(
            title=dict(text=title, font=dict(color="#F5F7FF", size=14))))
        return fig

    labels = list(data.keys())
    values = list(data.values())
    colors = [BUG_COLORS[i % len(BUG_COLORS)] for i in range(len(labels))]

    fig = go.Figure(go.Bar(
        x=labels,
        y=values,
        marker=dict(
            color=colors,
            line=dict(color="rgba(0,0,0,0)", width=0),
        ),
        text=values,
        textposition="outside",
        textfont=dict(color="#F5F7FF", size=11),
        hovertemplate="%{x}: %{y}<extra></extra>",
    ))
    fig.update_layout(
        **_base_layout(
            title=dict(text=title, font=dict(color="#F5F7FF", size=14), x=0),
            xaxis=dict(color=FONT_COLOR, gridcolor=GRID_COLOR, showgrid=False),
            yaxis=dict(color=FONT_COLOR, gridcolor=GRID_COLOR),
        )
    )
    return fig


def line_chart(trend: list[dict], title: str = "") -> go.Figure:
    if not trend:
        fig = go.Figure()
        fig.update_layout(**_base_layout(
            title=dict(text=title, font=dict(color="#F5F7FF", size=14))))
        return fig

    dates  = [t["date"] for t in trend]
    counts = [t["count"] for t in trend]

    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=dates, y=counts,
        mode="lines+markers",
        line=dict(color=CYAN, width=2.5),
        marker=dict(color=CYAN, size=6),
        fill="tozeroy",
        fillcolor="rgba(0,217,255,0.08)",
        hovertemplate="%{x}<br>Analyses: %{y}<extra></extra>",
    ))
    fig.update_layout(
        **_base_layout(
            title=dict(text=title, font=dict(color="#F5F7FF", size=14), x=0),
            xaxis=dict(color=FONT_COLOR, gridcolor=GRID_COLOR, showgrid=True, type="category"),
            yaxis=dict(color=FONT_COLOR, gridcolor=GRID_COLOR, showgrid=True, rangemode="tozero"),
        )
    )
    return fig


def feature_importance_bar(importances: list[dict]) -> go.Figure:
    if not importances:
        return go.Figure()
    labels = [d["feature"] for d in importances]
    values = [d["importance"] for d in importances]
    fig = go.Figure(go.Bar(
        x=values, y=labels,
        orientation="h",
        marker=dict(
            color=values,
            colorscale=[[0, "#1A1050"], [0.5, PURPLE], [1, CYAN]],
            showscale=False,
        ),
        hovertemplate="%{y}: %{x:.4f}<extra></extra>",
    ))
    fig.update_layout(
        **_base_layout(
            title=dict(text="Feature Importances", font=dict(color="#F5F7FF", size=13), x=0),
            xaxis=dict(color=FONT_COLOR, gridcolor=GRID_COLOR),
            yaxis=dict(color=FONT_COLOR, autorange="reversed"),
        )
    )
    return fig


def rca_probability_bar(top3: list[dict]) -> go.Figure:
    if not top3:
        return go.Figure()
    cats  = [d["category"] for d in top3]
    probs = [d["probability"] * 100 for d in top3]
    fig = go.Figure(go.Bar(
        x=probs, y=cats,
        orientation="h",
        marker=dict(color=[GREEN, CYAN, AMBER][:len(cats)]),
        text=[f"{p:.1f}%" for p in probs],
        textposition="outside",
        textfont=dict(color="#F5F7FF"),
        hovertemplate="%{y}: %{x:.1f}%<extra></extra>",
    ))
    fig.update_layout(
        **_base_layout(
            title=dict(text="Root Cause Candidates (%)", font=dict(color="#F5F7FF", size=13), x=0),
            xaxis=dict(color=FONT_COLOR, gridcolor=GRID_COLOR, range=[0, 118]),
            yaxis=dict(color=FONT_COLOR, autorange="reversed"),
        )
    )
    return fig
