import plotly.graph_objects as go


def racha_chart(fechas: list, valores: list, nombre: str = "Rendimiento"):
    """
    Gráfico de línea limpio (sin gridlines saturados) para mostrar
    tendencia/racha de un equipo o jugador.
    """
    fig = go.Figure()

    fig.add_trace(go.Scatter(
        x=fechas,
        y=valores,
        mode="lines+markers",
        name=nombre,
        line=dict(color="#00D9A3", width=3),
        marker=dict(size=7, color="#00D9A3"),
        fill="tozeroy",
        fillcolor="rgba(0, 217, 163, 0.08)",
    ))

    fig.update_layout(
        template="plotly_dark",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        margin=dict(l=20, r=20, t=30, b=20),
        height=280,
        xaxis=dict(showgrid=False, title=None),
        yaxis=dict(showgrid=True, gridcolor="rgba(255,255,255,0.05)", title=None),
        showlegend=False,
    )

    return fig
