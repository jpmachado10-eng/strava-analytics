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


def grade_color(g: float) -> str:
    """Yellow for gentle slopes through red to dark red for the steepest, like a climb profile on a cycling-climbs site."""
    stops = [(0, (253, 224, 71)), (4, (251, 191, 36)), (6, (251, 146, 60)), (8, (249, 115, 22)), (9, (239, 68, 68)), (10, (220, 38, 38)), (12, (153, 27, 27))]
    g = min(max(float(g), stops[0][0]), stops[-1][0])
    for (g0, c0), (g1, c1) in zip(stops, stops[1:]):
        if g <= g1:
            f = (g - g0) / (g1 - g0)
            return "rgb({},{},{})".format(*[round(a + (b - a) * f) for a, b in zip(c0, c1)])
    return "rgb(153,27,27)"


def climb_km_figure(p, c, splits):
    """The climb's elevation profile cut per km: each km coloured by its average gradient, elevation at every km mark,
    and a strip of average gradients underneath."""
    d0 = float(p["dist_m"].iloc[c["start_idx"]])
    sl = p.iloc[c["start_idx"]:c["end_idx"] + 1]
    x, y = ((sl["dist_m"] - d0) / 1000).to_numpy(), sl["alt_s"].to_numpy()
    lo, hi = float(np.nanmin(y)), float(np.nanmax(y))
    span = max(hi - lo, 10.0)
    base, strip_top, strip_bottom = lo - 0.05 * span, lo - 0.14 * span, lo - 0.30 * span
    fig = go.Figure()
    for s in splits:
        m = (x >= s["start_km"]) & (x <= s["end_km"])
        xs = np.r_[s["start_km"], x[m], s["end_km"]]
        ys = np.r_[s["start_elev"], y[m], s["end_elev"]]
        fig.add_trace(go.Scatter(x=[*xs, xs[-1], xs[0]], y=[*ys, base, base], fill="toself", mode="none", fillcolor=grade_color(s["avg_grade"]), showlegend=False,
                                 hovertemplate=f"km {s['km']}: {s['avg_grade']:.1f}% average<extra></extra>"))
        fig.add_shape(type="rect", x0=s["start_km"], x1=s["end_km"], y0=strip_bottom, y1=strip_top, fillcolor="white", line=dict(color="#64748b", width=1))
        fig.add_annotation(x=(s["start_km"] + s["end_km"]) / 2, y=(strip_top + strip_bottom) / 2, text=f"{s['avg_grade']:.1f}", showarrow=False, font=dict(size=12))
        fig.add_shape(type="line", x0=s["start_km"], x1=s["start_km"], y0=base, y1=s["start_elev"], line=dict(color="rgba(0,0,0,0.6)", width=1))
    fig.add_trace(go.Scatter(x=x, y=y, mode="lines", line=dict(color="black", width=2), showlegend=False, hovertemplate="%{x:.2f} km · %{y:.0f} m<extra></extra>"))
    marks = [(s["start_km"], s["start_elev"]) for s in splits] + [(splits[-1]["end_km"], splits[-1]["end_elev"])]
    for xm, ym in marks:
        fig.add_annotation(x=xm, y=ym, text=f"{ym:.0f}", textangle=-90, showarrow=False, yanchor="bottom", yshift=6, font=dict(size=11))
    ticks = np.unique(np.round(np.linspace(lo, hi, 5), -1 if span > 60 else 0))
    fig.update_layout(height=430, margin=dict(l=10, r=10, t=20, b=10), plot_bgcolor="white", paper_bgcolor="rgba(0,0,0,0)",
                      xaxis=dict(title="Distance from the start of the climb (km)", range=[-0.05, splits[-1]["end_km"] + 0.05], showgrid=False, zeroline=False),
                      yaxis=dict(title="Elevation (m)", range=[strip_bottom - 0.02 * span, hi + 0.22 * span], tickmode="array", tickvals=ticks, showgrid=True, gridcolor="#e5e7eb",
                                 zeroline=False))
    return fig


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
        y2 = p[overlay].rolling(15, center=True, min_periods=1).mean() if overlay == "watts" else p[overlay]   # raw power is far too jumpy to read over distance
        fig.add_trace(go.Scatter(x=p["dist_m"] / 1000, y=y2, name={"hr": "Heart rate (bpm)", "speed_kmh": "Speed (km/h)",
                                 "watts": "Power (W, measured, smoothed)"}[overlay], yaxis="y2", mode="lines",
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
