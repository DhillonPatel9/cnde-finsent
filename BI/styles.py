
from html import escape

import streamlit as st

# ============================================================
# 1. DASHBOARD COLOR PALETTE
# ============================================================

NAVY = "#10233F"
BLUE = "#2563EB"
LIGHT_BLUE = "#DBEAFE"
GREEN = "#15803D"
RED = "#DC2626"
GRAY = "#64748B"
LIGHT_GRAY = "#E2E8F0"
WHITE = "#FFFFFF"
BACKGROUND = "#F8FAFC"

SENTIMENT_COLORS = {
    "Positive": GREEN,
    "Negative": RED,
    "Neutral": "#94A3B8",
}

COVERAGE_COLORS = {
    "fnspid": BLUE,
    "gap": "#CBD5E1",
    "finnhub": GREEN,
}


# ============================================================
# 2. GLOBAL DASHBOARD STYLING
# ============================================================

def apply_styles():
    """Apply a compact financial dashboard layout."""

    st.html("""
    <style>

    /* Main dashboard layout */
    .block-container {
        padding-top: 4rem;
        padding-bottom: 2rem;
        max-width: 1600px;
    }

    /* Sidebar */
    [data-testid="stSidebar"] {
        background-color: #EAF0F7;
        border-right: 1px solid #CBD5E1;
    }

    [data-testid="stSidebar"] hr {
        margin-top: 0.5rem;
        margin-bottom: 0.5rem;
    }

    [data-testid="stSidebar"] h2 {
        font-size: 1.1rem;
        font-weight: 650;
    }

    /* Compact branded header */
    .dashboard-header {
        background: linear-gradient(
            110deg, #10233F, #1E3A5F
        );
        display: flex;
        align-items: center;
        gap: 16px;
        padding: 20px 26px;
        border-radius: 10px;
        margin-bottom: 4px;
    }

    .dashboard-logo {
        display: none !important;
    }

    .dashboard-title {
        color: #FFFFFF;
        font-size: 27px;
        font-weight: 700;
        letter-spacing: -0.5px;
        line-height: 1.3;
    }

    .dashboard-subtitle {
        color: #CBD5E1;
        font-size: 13px;
        margin-top: 4px;
    }

    /* Financial KPI cards */
    .kpi-card {
        background-color: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 10px;
        padding: 18px 20px;
        min-height: 118px;
        box-shadow: 0 2px 4px rgba(15,23,42,0.04);
    }

    .kpi-label {
        color: #64748B;
        font-size: 12px;
        font-weight: 600;
        letter-spacing: 0.2px;
        margin-bottom: 9px;
    }

    .kpi-value {
        font-size: clamp(21px, 2vw, 32px);
        font-weight: 700;
        letter-spacing: -0.8px;
        font-variant-numeric: tabular-nums;
        line-height: 1.2;
        overflow-wrap: anywhere;
    }

    .kpi-description {
        color: #64748B;
        font-size: 11px;
        margin-top: 8px;
    }

    /* Navigation */
    [data-baseweb="tab-list"] {
        gap: 18px;
    }

    [data-baseweb="tab"] {
        font-size: 14px;
        font-weight: 600;
        padding: 12px 6px;
    }

    /* Chart containers */
    [data-testid="stVerticalBlockBorderWrapper"] {
        border-radius: 10px;
    }

    /* Section headings */
    h2 {
        color: #10233F;
        font-weight: 700;
        letter-spacing: -0.4px;
    }

    h3 {
        color: #1E3A5F;
        font-weight: 600;
        letter-spacing: -0.3px;
    }

    /* Buttons */
    .stButton > button {
        border-radius: 7px;
        font-weight: 600;
    }

    </style>
    """)


# ============================================================
# 3. DASHBOARD HEADER
# ============================================================

def render_header():
    """Render the compact dashboard header."""

    st.html("""
    <div class="dashboard-header">

        <div class="dashboard-logo">
            <svg width="28" height="28"
                 viewBox="0 0 28 28"
                 fill="none">

                <path d="M4 4 V24 H24"
                      stroke="#93C5FD"
                      stroke-width="1.5"
                      stroke-linecap="round"/>

                <path d="M7 19 L12 13 L16 16 L24 6"
                      stroke="#FFFFFF"
                      stroke-width="2.5"
                      stroke-linecap="round"
                      stroke-linejoin="round"/>

            </svg>
        </div>

        <div>
            <div class="dashboard-title">
                FinSent Analytics
            </div>

            <div class="dashboard-subtitle">
                Financial News Sentiment &amp; Price Platform
                &nbsp; | &nbsp; 10 Companies
                &nbsp; | &nbsp; 7 Sectors
            </div>
        </div>

    </div>
    """)


# ============================================================
# 4. REUSABLE KPI CARDS
# ============================================================

def render_kpi(label, value, description="", color=NAVY):
    """Display a financial metric in a styled card."""

    st.html(f"""
    <div class="kpi-card">

        <div class="kpi-label">
            {escape(str(label))}
        </div>

        <div class="kpi-value" style="color: {color};">
            {escape(str(value))}
        </div>

        <div class="kpi-description">
            {escape(str(description))}
        </div>

    </div>
    """)


# ============================================================
# 5. FINANCIAL INDICATOR COLORS
# ============================================================

def financial_color(value):
    """Assign colors based on positive or negative values."""

    if value > 0:
        return GREEN

    if value < 0:
        return RED

    return GRAY


# ============================================================
# 6. REUSABLE PLOTLY CHART FORMATTING
# ============================================================

def style_chart(fig, height=350):
    """Apply consistent financial chart formatting."""

    fig.update_layout(
        template="plotly_white",
        height=height,
        paper_bgcolor=WHITE,
        plot_bgcolor=WHITE,

        font={
            "family": "Arial, sans-serif",
            "size": 12,
            "color": NAVY,
        },

        margin={
            "l": 20,
            "r": 20,
            "t": 35,
            "b": 25,
        },

        legend={
            "orientation": "h",
            "yanchor": "bottom",
            "y": 1.02,
            "xanchor": "left",
            "x": 0,
            "title_text": "",
        },

        hoverlabel={
            "bgcolor": NAVY,
            "font_color": WHITE,
        },
    )

    fig.update_xaxes(
        showgrid=False,
        linecolor=LIGHT_GRAY,
        tickfont={"color": GRAY},
        automargin=True,
    )

    fig.update_yaxes(
        showgrid=True,
        gridcolor=LIGHT_GRAY,
        zerolinecolor=LIGHT_GRAY,
        tickfont={"color": GRAY},
        automargin=True,
    )

        # Improve bar chart visibility for dense historical data
    fig.update_traces(
        opacity=1,
        marker_line_width=0,
        selector={"type": "bar"},
    )

    # Reduce spacing between bars
    fig.update_layout(
        bargap=0,
        bargroupgap=0,
    )

    return fig