from __future__ import annotations
import numpy as np
import plotly.graph_objects as go
from analytics.terrain import TERRAINS, TERRAIN_COLORS, sections


MAX_POINTS = 2500


def section_polygons(p):
    """{terrain: (x_km, y)} with one closed polygon per section, separated by None. Each polygon runs down to the
    baseline and includes the first point of the next section so neighbouring colours touch."""
    base = float(np.nanmin(p["alt_s"])) - 10
    d, a = (p["dist_m"] / 1000).to_numpy(), p["alt_s"].to_numpy()
    k = max(1, len(p) // MAX_POINTS)                      # thin long rides: ~2,500 points are plenty for a screen
    out = {t: ([], []) for t in TERRAINS}
    for terrain, i0, i1 in sections(p):
        j = min(i1 + 1, len(d) - 1)
        idx = np.unique(np.r_[np.arange(i0, j + 1, k), j])
        xs, ys = d[idx], a[idx]
        x, y = out[terrain]
        x += [*xs, xs[-1], xs[0], xs[0], None]
        y += [*ys, base, base, ys[0], None]
    return out, base


def elevation_figure(p, climbs=None, selected_climb=None, overlay: str | None = "hr", selected_section: dict | None = None):
    fig = go.Figure()
    polys, base = section_polygons(p)
    for t in TERRAINS:
        x, y = polys[t]
        if x:
            fig.add_trace(go.Scatter(x=x, y=y, name=t, mode="lines", fill="toself", fillcolor=TERRAIN_COLORS[t],
                                     line=dict(color=TERRAIN_COLORS[t], width=0.5), hoverinfo="skip"))
    k = max(1, len(p) // MAX_POINTS)
    p = p.iloc[::k]
    cols = ["grade"] + [c for c in ("speed_kmh", "hr", "watts") if c in p]
    hover = "km %{x:.2f}<br>%{y:.0f} m<br>gradient %{customdata[0]:.1f}%<br>%{text}"
    fig.add_trace(go.Scatter(x=p["dist_m"] / 1000, y=p["alt_s"], mode="lines", name="Elevation", showlegend=False,
                             line=dict(color="rgba(0,0,0,0.55)", width=1), customdata=p[cols].to_numpy(), text=p["terrain"],
                             hovertemplate=hover + "<extra></extra>"))
    if overlay in cols and overlay in p:
        fig.add_trace(go.Scatter(x=p["dist_m"] / 1000, y=p[overlay], name={"hr": "Heart rate (bpm)", "speed_kmh": "Speed (km/h)",
                                 "watts": "Power (W, measured)"}[overlay], yaxis="y2", mode="lines",
                                 line=dict(color="#222", width=1.2), hoverinfo="skip"))
        fig.update_layout(yaxis2=dict(overlaying="y", side="right", showgrid=False))
    if selected_section:
        fig.add_vrect(x0=selected_section["start_km"], x1=selected_section["end_km"], fillcolor="gold", opacity=0.35, line_width=2,
                      annotation_text=f"Section {selected_section['id']}", annotation_position="top left")
    for c in climbs or []:
        if c["climb_id"] == selected_climb:
            fig.add_vrect(x0=c["start_km"], x1=c["end_km"], fillcolor="gold", opacity=0.35, line_width=2,
                          annotation_text=f"Climb {c['climb_id']}", annotation_position="top left")
        else:  # small number marker only, so many short climbs do not clutter the profile
            fig.add_annotation(x=(c["start_km"] + c["end_km"]) / 2, y=1.0, yref="paper", text=str(c["climb_id"]),
                               showarrow=False, font=dict(size=9, color="#555"), yanchor="bottom")
    fig.update_layout(xaxis_title="Distance (km)", yaxis_title="Elevation (m)", height=420, hovermode="x",
                      margin=dict(l=10, r=10, t=30, b=10), legend=dict(orientation="h", y=-0.2),
                      yaxis=dict(range=[base, float(np.nanmax(p["alt_s"])) + 30]))
    return fig
