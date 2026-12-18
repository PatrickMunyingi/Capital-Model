"""Interactive Plotly charts for the app."""
import plotly.graph_objects as go

INK, BLUE, RED, GREEN, GREY = "#101418", "#2b4a6f", "#e5533d", "#1f7a5a", "#8a9bb0"
PALETTE = ["#2b4a6f", "#e5533d", "#1f7a5a", "#d9a900", "#7a4f9a", "#3d8fb8"]


def _layout(fig, height, ytitle=None, ypct=False, xtitle=None, legend=True):
    fig.update_layout(
        height=height, margin=dict(l=10, r=10, t=30, b=10), hovermode="x unified" if ypct else "closest",
        showlegend=legend, legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
        plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
    )
    fig.update_yaxes(title_text=ytitle, tickformat=".0%" if ypct else ",", gridcolor="rgba(128,128,128,0.2)", zeroline=False)
    fig.update_xaxes(title_text=xtitle, gridcolor="rgba(128,128,128,0.2)")
    return fig


def fan_chart(years, lo, hi, q25, q75, expected, minc):
    """PCT cover: simulated bands, expected path and the minimum."""
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=years, y=hi, mode="lines", line=dict(width=0), showlegend=False, hoverinfo="skip"))
    fig.add_trace(go.Scatter(x=years, y=lo, mode="lines", line=dict(width=0), fill="tonexty",
                             fillcolor="rgba(43,74,111,0.15)", name="1-in-200 bad to 1-in-20 good",
                             customdata=list(zip(lo, hi)),
                             hovertemplate="1-in-200: %{customdata[0]:.0%}<br>1-in-20 good: %{customdata[1]:.0%}<extra></extra>"))
    fig.add_trace(go.Scatter(x=years, y=q75, mode="lines", line=dict(width=0), showlegend=False, hoverinfo="skip"))
    fig.add_trace(go.Scatter(x=years, y=q25, mode="lines", line=dict(width=0), fill="tonexty",
                             fillcolor="rgba(43,74,111,0.38)", name="Middle half",
                             customdata=list(zip(q25, q75)),
                             hovertemplate="Middle half: %{customdata[0]:.0%} to %{customdata[1]:.0%}<extra></extra>"))
    fig.add_trace(go.Scatter(x=years, y=expected, mode="lines+markers", line=dict(color=INK, width=2.5),
                             name="Expected path", hovertemplate="Expected: %{y:.0%}<extra></extra>"))
    fig.add_hline(y=minc, line_color=RED, line_width=1.5, annotation_text=f"{minc:.0%} minimum",
                  annotation_position="bottom right", annotation_font_color=RED)
    return _layout(fig, 340, "PCT cover", ypct=True)


def structures_chart(names, values, best_name, unit):
    """Capital needed at 1-in-200 for each reinsurance structure."""
    colours = [GREEN if n == best_name else GREY for n in names]
    fig = go.Figure(go.Bar(x=values, y=names, orientation="h", marker=dict(color=colours),
                           text=[f"{v:,.0f}" for v in values], textposition="auto",
                           hovertemplate="%{y}<br>Capital: %{x:,.0f} " + unit + "<extra></extra>"))
    fig.update_yaxes(autorange="reversed")
    return _layout(fig, 300, None, xtitle=f"Capital to hold the minimum at 1-in-200, {unit}", legend=False)


def tornado_chart(rows, base, conv, unit, metric="scr"):
    """Swing in the SCR (or capital) when each assumption is set low or high."""
    labels = [r["label"] for r in rows][::-1]
    lo = [conv(r[f"{metric}_low"]) for r in rows][::-1]
    hi = [conv(r[f"{metric}_high"]) for r in rows][::-1]
    b = conv(base)
    lo_txt = [f"{r['label']}: low value {r['low_value']:,.3g}" for r in rows][::-1]
    hi_txt = [f"{r['label']}: high value {r['high_value']:,.3g}" for r in rows][::-1]
    fig = go.Figure()
    fig.add_trace(go.Bar(y=labels, x=[v - b for v in lo], base=b, orientation="h", name="Assumption set low",
                         marker=dict(color=BLUE), customdata=list(zip(lo, lo_txt)),
                         hovertemplate="%{customdata[1]}<br>Result %{customdata[0]:,.0f} " + unit + "<extra></extra>"))
    fig.add_trace(go.Bar(y=labels, x=[v - b for v in hi], base=b, orientation="h", name="Assumption set high",
                         marker=dict(color=RED), customdata=list(zip(hi, hi_txt)),
                         hovertemplate="%{customdata[1]}<br>Result %{customdata[0]:,.0f} " + unit + "<extra></extra>"))
    fig.add_vline(x=b, line_color=INK, line_width=1.5)
    fig.update_layout(barmode="overlay")
    name = "SCR" if metric == "scr" else "Capital need"
    return _layout(fig, 60 + 38 * len(rows), None, xtitle=f"{name}, {unit} (line = current assumptions)")


def compare_chart(years, cases, minc):
    """Expected PCT cover by year for several saved cases."""
    fig = go.Figure()
    for i, (name, covers) in enumerate(cases.items()):
        fig.add_trace(go.Scatter(x=years, y=covers, mode="lines+markers", name=name,
                                 line=dict(color=PALETTE[i % len(PALETTE)], width=2.5),
                                 hovertemplate=name + ": %{y:.0%}<extra></extra>"))
    fig.add_hline(y=minc, line_color=RED, line_width=1.5, line_dash="dot")
    return _layout(fig, 320, "Expected PCT cover", ypct=True)


def tradeoff_chart(rows, conv, unit):
    """Net cost of reinsurance against capital needed: lower left is better."""
    fig = go.Figure()
    for i, r in enumerate(rows):
        if r["capital_1in200"] is None:
            continue
        fig.add_trace(go.Scatter(
            x=[r["net_cost"]], y=[conv(r["capital_1in200"])], mode="markers+text", name=r["structure"],
            marker=dict(size=10 + 4 * r["passed"], color=PALETTE[i % len(PALETTE)]),
            text=[r["structure"].split(",")[0].replace("Atlantic Re quote", "Option 1")], textposition="top center",
            hovertemplate=(r["structure"] + "<br>Net cost US$%{x:,.0f}<br>Capital at 1-in-200 %{y:,.0f} " + unit
                           + f"<br>Tests passed {r['passed']} of 5<extra></extra>")))
    return _layout(fig, 380, f"Capital to hold the minimum at 1-in-200, {unit}",
                   xtitle="Expected net cost of reinsurance, US$ a year (bigger marker = more appetite tests passed)", legend=False)
