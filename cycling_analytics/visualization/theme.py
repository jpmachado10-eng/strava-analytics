import plotly.graph_objects as go

KIND_COLOR = {"Indoor": "#2563eb", "Outdoor": "#16a34a", "Combined": "#f59e0b"}


def style(fig: go.Figure, title: str | None = None, height: int = 320, legend: bool = True) -> go.Figure:
    fig.update_layout(template="plotly_white", height=height, margin=dict(l=10, r=10, t=44 if title else 16, b=10),
                      font=dict(family="Inter, system-ui, sans-serif", size=12), paper_bgcolor="rgba(0,0,0,0)",
                      plot_bgcolor="rgba(0,0,0,0)", showlegend=legend, legend=dict(orientation="h", y=1.0, yanchor="bottom", x=1, xanchor="right"),
                      title=dict(text=title, x=0, font=dict(size=14)) if title else None)
    return fig
