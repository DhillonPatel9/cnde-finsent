
import os

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from connection import get_connection
from queries import (
    DAILY_COMPANY_QUERY,
    DATA_QUALITY_QUERY,
    HEADLINE_QUERY,
)
from snowflake.connector.errors import Error as SnowflakeError
from styles import (
    BLUE,
    COVERAGE_COLORS,
    GRAY,
    GREEN,
    NAVY,
    RED,
    SENTIMENT_COLORS,
    apply_styles,
    financial_color,
    render_header,
    render_kpi,
    style_chart,
)

# ============================================================
# 1. DASHBOARD CONFIGURATION
# ============================================================

st.set_page_config(
    page_title="FinSent Analytics",
    page_icon="📈",
    layout="wide",
)

apply_styles()
render_header()


# ============================================================
# 2. SNOWFLAKE CONNECTION
# ============================================================

# Deployed (public) mode: the server supplies SNOWFLAKE_PASSWORD
# (Cloud Run + Secret Manager), so visitors never need a password.
# Local mode: ask for the password in the sidebar.
SERVER_PASSWORD = os.getenv("SNOWFLAKE_PASSWORD")

if SERVER_PASSWORD:
    password = SERVER_PASSWORD
else:
    st.sidebar.header("Data Connection")
    password = st.sidebar.text_input(
        "Snowflake password",
        type="password",
    )


def clear_session_data():
    """Clear cached data when credentials or data change."""

    for key in [
        "daily_df",
        "headline_df",
        "headline_filters",
        "dq_df",
    ]:
        st.session_state.pop(key, None)


def show_snowflake_error(message, error):
    """Show a friendly message plus Snowflake's reason.

    Snowflake error messages never contain the password.
    """

    st.error(message)
    reason = getattr(error, "msg", None) or str(error)
    st.caption(f"Snowflake says: {reason}")


if st.session_state.get("active_password") != password:
    clear_session_data()
    st.session_state.active_password = password

if not password:
    st.info("Enter your Snowflake password to access the dashboard.")
    st.stop()


def run_query(query, params=None):
    """Execute a Snowflake query and return a pandas DataFrame."""

    with get_connection(password) as conn, conn.cursor() as cursor:
        if params is None:
            cursor.execute(query)
        else:
            cursor.execute(query, params)

        return cursor.fetch_pandas_all()


if st.sidebar.button("Refresh data", width="stretch"):
    clear_session_data()

# Retrieve market data once per session
if "daily_df" not in st.session_state:
    try:
        with st.spinner("Loading market data..."):
            st.session_state.daily_df = run_query(
                DAILY_COMPANY_QUERY
            )

    except SnowflakeError as error:
        show_snowflake_error(
            "Unable to retrieve data from Snowflake.", error
        )
        st.stop()

st.sidebar.success("Market data loaded")


# ============================================================
# 3. DATA PREPARATION
# ============================================================

df = st.session_state.daily_df.copy()

df["TRADING_DATE"] = pd.to_datetime(df["TRADING_DATE"])

numeric_columns = [
    "ADJ_CLOSE",
    "DAILY_RETURN",
    "NEXT_DAY_RETURN",
    "ARTICLE_COUNT",
    "POSITIVE_COUNT",
    "NEGATIVE_COUNT",
    "NEUTRAL_COUNT",
    "SENTIMENT_SUM",
    "AVG_SENTIMENT",
    "ROLLING_7D_SENTIMENT",
]

# Convert numerical values returned by Snowflake
for column in numeric_columns:
    df[column] = pd.to_numeric(
        df[column],
        errors="coerce",
    )

df = df.sort_values(["TICKER", "TRADING_DATE"])

# Convert decimal returns to percentages
df["DAILY_RETURN_PCT"] = df["DAILY_RETURN"] * 100
df["NEXT_DAY_RETURN_PCT"] = df["NEXT_DAY_RETURN"] * 100


# ============================================================
# 4. INTERACTIVE FILTERS
# ============================================================

st.sidebar.divider()
st.sidebar.header("Market Filters")

selected_ticker = st.sidebar.selectbox(
    "Company",
    sorted(df["TICKER"].unique()),
)

company_df = df[
    df["TICKER"] == selected_ticker
].copy()

start_date = company_df["TRADING_DATE"].min().date()
end_date = company_df["TRADING_DATE"].max().date()

date_range = st.sidebar.date_input(
    "Analysis period",
    value=(start_date, end_date),
    min_value=start_date,
    max_value=end_date,
    key=f"date_range_{selected_ticker}",
)

if len(date_range) != 2:
    st.stop()

filtered_df = company_df[
    (company_df["TRADING_DATE"].dt.date >= date_range[0])
    & (company_df["TRADING_DATE"].dt.date <= date_range[1])
].copy()

if filtered_df.empty:
    st.warning("No trading data available for this period.")
    st.stop()

# Retrieve selected company information
company_name = filtered_df["COMPANY_NAME"].iloc[-1]
sector_name = filtered_df["SECTOR_NAME"].iloc[-1]
exchange = filtered_df["EXCHANGE_CODE"].iloc[-1]

st.sidebar.divider()
st.sidebar.caption("DATA PLATFORM")
st.sidebar.markdown("**Snowflake · CNDE.MART**")

st.sidebar.caption(
    f"Latest market date: "
    f"{df['TRADING_DATE'].max():%b %d, %Y}"
)

st.sidebar.caption("Model: FinBERT")
st.sidebar.caption("News sources: FNSPID and Finnhub")

# Compact company information header
left, right = st.columns([3, 1])

with left:
    st.subheader(f"{selected_ticker} · {company_name}")
    st.caption(f"{sector_name} | {exchange}")

with right:
    st.caption("SELECTED PERIOD")
    st.markdown(
        f"**{date_range[0]:%b %d, %Y} — "
        f"{date_range[1]:%b %d, %Y}**"
    )

# Exclude missing sentiment and historical coverage gaps
news_df = filtered_df[
    (filtered_df["ARTICLE_COUNT"] > 0)
    & (filtered_df["AVG_SENTIMENT"].notna())
    & (filtered_df["NEWS_COVERAGE"].str.lower() != "gap")
].copy()


# ============================================================
# 5. REUSABLE ANALYTICAL FUNCTIONS
# ============================================================

def weighted_sentiment(data):
    """Calculate article-weighted average sentiment."""

    articles = data["ARTICLE_COUNT"].sum()

    if articles > 0:
        return data["SENTIMENT_SUM"].sum() / articles

    return float("nan")


def sentiment_gauge(score):
    """Create a gauge showing sentiment on a -1 to +1 scale."""

    # Round before plotting so the gauge never shows a long raw float,
    # even if the front end ignores the valueformat setting.
    score = round(float(score), 3)

    fig = go.Figure(
        go.Indicator(
            mode="gauge+number",
            value=score,
            number={
                "valueformat": "+.3f",
                "font": {
                    "size": 34,
                    "color": financial_color(score),
                },
            },
            gauge={
                "shape": "angular",
                "axis": {
                    "range": [-1, 1],
                    "tickvals": [-1, -0.5, 0, 0.5, 1],
                    "tickfont": {
                        "size": 11,
                        "color": GRAY,
                    },
                },
                "bar": {
                    "color": NAVY,
                    "thickness": 0.22,
                },
                "bgcolor": "white",
                "borderwidth": 0,
                "steps": [
                    {
                        "range": [-1, 0],
                        "color": "#DC2626",
                    },
                    {
                        "range": [0, 1],
                        "color": "#15803D",
                    },
                ],
                "threshold": {
                    "line": {
                        "color": NAVY,
                        "width": 4,
                    },
                    "thickness": 0.85,
                    "value": score,
                },
            },
        )
    )

    fig.update_layout(
        height=290,
        paper_bgcolor="white",
        font={"color": NAVY},
        margin={
            "l": 30,
            "r": 30,
            "t": 45,
            "b": 15,
        },
    )

    return fig


def correlation_chart(data, return_column, return_label, color):
    """Create a sentiment-versus-return scatterplot."""

    fig = px.scatter(
        data,
        x="AVG_SENTIMENT",
        y=return_column,
        hover_data=[
            "TRADING_DATE",
            "ARTICLE_COUNT",
        ],
        labels={
            "AVG_SENTIMENT": "Average Sentiment",
            return_column: return_label,
        },
        opacity=0.45,
        color_discrete_sequence=[color],
    )

    fig.add_hline(
        y=0,
        line_dash="dash",
        line_color=GRAY,
    )

    fig.add_vline(
        x=0,
        line_dash="dash",
        line_color=GRAY,
    )

    fig.update_xaxes(range=[-1, 1])
    fig.update_yaxes(ticksuffix="%")

    return style_chart(fig, height=390)


# ============================================================
# 6. DASHBOARD NAVIGATION
# ============================================================

tab1, tab2, tab3, tab4, tab5 = st.tabs([
    "Overview",
    "Sentiment",
    "Correlations",
    "News Explorer",
    "Data Health",
])


# ============================================================
# TAB 1: MARKET OVERVIEW
# ============================================================

with tab1:

    # Calculate selected-period financial indicators
    first_price = filtered_df["ADJ_CLOSE"].iloc[0]
    last_price = filtered_df["ADJ_CLOSE"].iloc[-1]

    period_return = (last_price / first_price - 1) * 100

    total_articles = filtered_df["ARTICLE_COUNT"].sum()

    avg_sentiment = weighted_sentiment(filtered_df)

    sentiment_display = (
        f"{avg_sentiment:+.3f}"
        if pd.notna(avg_sentiment)
        else "N/A"
    )

    # Display financial KPI cards
    col1, col2, col3, col4 = st.columns(4)

    with col1:
        render_kpi(
            "Adjusted Close",
            f"${last_price:,.2f}",
            "Last selected trading day · USD",
        )

    with col2:
        render_kpi(
            "Period Return",
            f"{period_return:+,.2f}%",
            "Selected investment period",
            financial_color(period_return),
        )

    with col3:
        render_kpi(
            "News Volume",
            f"{total_articles:,.0f}",
            "Total financial news articles",
        )

    with col4:
        render_kpi(
            "Weighted Sentiment",
            sentiment_display,
            "Article-weighted FinBERT score",
            financial_color(avg_sentiment)
            if pd.notna(avg_sentiment)
            else GRAY,
        )

    # Place historical price and sentiment side by side
    left, right = st.columns([2, 1])

    with left, st.container(border=True):

        st.subheader("Historical Price Performance")
        st.caption("Adjusted closing price · USD")

        price_chart = px.area(
            filtered_df,
            x="TRADING_DATE",
            y="ADJ_CLOSE",
            labels={
                "TRADING_DATE": "Date",
                "ADJ_CLOSE": "Adjusted Close",
            },
        )

        price_chart.update_traces(
            line={
                "color": BLUE,
                "width": 2,
            },
            fillcolor="rgba(37, 99, 235, 0.12)",
        )

        price_chart.update_yaxes(
            tickprefix="$",
            rangemode="tozero",
        )

        st.plotly_chart(
            style_chart(price_chart, height=350),
            width="stretch",
        )

    with right, st.container(border=True):

        st.subheader("Sentiment Profile")
        st.caption("Weighted FinBERT score")

        if pd.notna(avg_sentiment):

            st.plotly_chart(
                sentiment_gauge(avg_sentiment),
                width="stretch",
            )

            st.caption(
                "Negative: -1 | Neutral: 0 | Positive: +1"
            )

        else:
            st.info(
                "No scored news available "
                "for the selected period."
            )

    # Display daily stock returns
    with st.container(border=True):

        st.subheader("Daily Stock Returns")

        return_df = filtered_df.dropna(
            subset=["DAILY_RETURN_PCT"]
        ).copy()

        return_df["Direction"] = return_df[
            "DAILY_RETURN_PCT"
        ].apply(
            lambda value: "Positive"
            if value >= 0
            else "Negative"
        )

        return_chart = px.bar(
            return_df,
            x="TRADING_DATE",
            y="DAILY_RETURN_PCT",
            color="Direction",
            color_discrete_map={
                "Positive": GREEN,
                "Negative": RED,
            },
            labels={
                "TRADING_DATE": "Date",
                "DAILY_RETURN_PCT": "Daily Return (%)",
            },
        )

        return_chart.update_yaxes(ticksuffix="%")

        st.plotly_chart(
            style_chart(return_chart, height=300),
            width="stretch",
        )

    with st.expander("View underlying market data"):

        st.dataframe(
            filtered_df,
            hide_index=True,
            width="stretch",
        )


# ============================================================
# TAB 2: SENTIMENT ANALYSIS
# ============================================================

with tab2:

    st.subheader("Financial News Sentiment")

    st.caption(
        "Historical sentiment, article classifications "
        "and financial news volume."
    )

    if news_df.empty:

        st.warning(
            "No scored news articles are available "
            "for the selected period."
        )

    else:

        positive = news_df["POSITIVE_COUNT"].sum()
        negative = news_df["NEGATIVE_COUNT"].sum()
        neutral = news_df["NEUTRAL_COUNT"].sum()

        col1, col2, col3 = st.columns(3)

        with col1:
            render_kpi(
                "Positive Articles",
                f"{positive:,.0f}",
                "Positive classification",
                GREEN,
            )

        with col2:
            render_kpi(
                "Negative Articles",
                f"{negative:,.0f}",
                "Negative classification",
                RED,
            )

        with col3:
            render_kpi(
                "Neutral Articles",
                f"{neutral:,.0f}",
                "Neutral classification",
                GRAY,
            )

        # Display historical sentiment trends
        with st.container(border=True):

            st.subheader("Historical Sentiment Trends")

            sentiment_df = filtered_df.copy()

            gap_mask = (
                sentiment_df["NEWS_COVERAGE"]
                .str.lower() == "gap"
            )

            # Preserve missing historical coverage
            sentiment_df.loc[
                gap_mask,
                ["AVG_SENTIMENT", "ROLLING_7D_SENTIMENT"],
            ] = float("nan")

            sentiment_df = sentiment_df.rename(
                columns={
                    "AVG_SENTIMENT": "Daily Sentiment",
                    "ROLLING_7D_SENTIMENT": "7-Day Rolling Sentiment",
                }
            )

            sentiment_chart = px.line(
                sentiment_df,
                x="TRADING_DATE",
                y=[
                    "Daily Sentiment",
                    "7-Day Rolling Sentiment",
                ],
                color_discrete_sequence=[
                    "#94A3B8",
                    BLUE,
                ],
                labels={
                    "TRADING_DATE": "Date",
                    "value": "Sentiment Score",
                    "variable": "Metric",
                },
            )

            sentiment_chart.update_traces(
                connectgaps=False
            )

            sentiment_chart.update_traces(
                line={"width": 2.5},
                selector={
                    "name": "7-Day Rolling Sentiment"
                },
            )

            sentiment_chart.add_hline(
                y=0,
                line_dash="dash",
                line_color=GRAY,
            )

            sentiment_chart.update_yaxes(
                range=[-1, 1]
            )

            st.plotly_chart(
                style_chart(sentiment_chart, height=350),
                width="stretch",
            )

            st.caption(
                "Rolling sentiment is calculated upstream. "
                "Missing coverage is not neutral sentiment."
            )

    # Show sentiment distribution and article volume
    left, right = st.columns([1, 2])

    with left, st.container(border=True):

        st.subheader("Sentiment Mix")

        if not news_df.empty:

            distribution = pd.DataFrame({
                "Sentiment": [
                    "Positive",
                    "Negative",
                    "Neutral",
                ],
                "Articles": [
                    positive,
                    negative,
                    neutral,
                ],
            })

            distribution_chart = px.pie(
                distribution,
                names="Sentiment",
                values="Articles",
                hole=0.65,
                color="Sentiment",
                color_discrete_map=SENTIMENT_COLORS,
            )

            distribution_chart.update_traces(
                textinfo="percent"
            )

            st.plotly_chart(
                style_chart(
                    distribution_chart,
                    height=320,
                ),
                width="stretch",
            )

        else:
            st.info("No sentiment classifications available.")

    with right, st.container(border=True):

        st.subheader("Daily News Volume")

        volume_chart = px.bar(
            filtered_df,
            x="TRADING_DATE",
            y="ARTICLE_COUNT",
            color_discrete_sequence=[BLUE],
            labels={
                "TRADING_DATE": "Date",
                "ARTICLE_COUNT": "Articles",
            },
        )

        st.plotly_chart(
            style_chart(volume_chart, height=320),
            width="stretch",
        )

    st.caption(
        "Article volume provides context for sentiment scores. "
        "Days with fewer articles may be less representative."
    )


# ============================================================
# TAB 3: SENTIMENT VS. RETURNS
# ============================================================

with tab3:

    st.subheader("Sentiment and Market Relationships")

    st.caption(
        "Historical associations between financial news "
        "sentiment and stock returns."
    )

    # Retain observations with valid sentiment and returns
    same_day_df = news_df.dropna(
        subset=["AVG_SENTIMENT", "DAILY_RETURN_PCT"]
    )

    next_day_df = news_df.dropna(
        subset=["AVG_SENTIMENT", "NEXT_DAY_RETURN_PCT"]
    )

    # Calculate Pearson correlation coefficients
    same_day_corr = (
        same_day_df["AVG_SENTIMENT"].corr(
            same_day_df["DAILY_RETURN_PCT"]
        )
        if len(same_day_df) >= 2
        else float("nan")
    )

    next_day_corr = (
        next_day_df["AVG_SENTIMENT"].corr(
            next_day_df["NEXT_DAY_RETURN_PCT"]
        )
        if len(next_day_df) >= 2
        else float("nan")
    )

    col1, col2 = st.columns(2)

    with col1:
        render_kpi(
            "Same-Day Correlation",
            f"{same_day_corr:+.3f}"
            if pd.notna(same_day_corr)
            else "N/A",
            f"{len(same_day_df):,} observations",
        )

    with col2:
        render_kpi(
            "Next-Day Correlation",
            f"{next_day_corr:+.3f}"
            if pd.notna(next_day_corr)
            else "N/A",
            f"{len(next_day_df):,} observations",
        )

    left, right = st.columns(2)

    with left, st.container(border=True):

        st.subheader("Same-Day Returns")

        if not same_day_df.empty:

            st.plotly_chart(
                correlation_chart(
                    same_day_df,
                    "DAILY_RETURN_PCT",
                    "Daily Return (%)",
                    BLUE,
                ),
                width="stretch",
            )

        else:
            st.info("Insufficient observations.")

    with right, st.container(border=True):

        st.subheader("Next-Day Returns")

        if not next_day_df.empty:

            st.plotly_chart(
                correlation_chart(
                    next_day_df,
                    "NEXT_DAY_RETURN_PCT",
                    "Next-Day Return (%)",
                    "#0F766E",
                ),
                width="stretch",
            )

        else:
            st.info("Insufficient observations.")

    st.info(
        "Pearson correlation measures linear association. "
        "Correlation does not imply causation or establish "
        "predictive performance."
    )

    st.caption(
        "Days without scored news and historical coverage gaps "
        "are excluded. Next-day returns refer to the following "
        "trading session, which may fall outside the selected "
        "period. Historical date-only headlines limit precise "
        "publication-time analysis."
    )


# ============================================================
# TAB 4: NEWS EXPLORER
# ============================================================

with tab4:

    st.subheader("Financial News Explorer")

    st.caption(
        "Inspect individual financial headlines and "
        "their FinBERT classifications."
    )

    # Retrieve headlines for the selected ticker and trading dates
    if st.button("Load headlines", type="primary"):

        try:
            with st.spinner("Retrieving headlines..."):

                st.session_state.headline_df = run_query(
                    HEADLINE_QUERY,
                    (
                        selected_ticker,
                        date_range[0],
                        date_range[1],
                    ),
                )

                st.session_state.headline_filters = (
                    selected_ticker,
                    date_range[0],
                    date_range[1],
                )

        except SnowflakeError as error:
            st.session_state.pop("headline_df", None)
            show_snowflake_error("Unable to retrieve headlines.", error)

    current_filters = (
        selected_ticker,
        date_range[0],
        date_range[1],
    )

    # Ensure displayed records match the current filters
    if (
        "headline_df" in st.session_state
        and st.session_state.get("headline_filters")
        == current_filters
    ):

        headline_df = st.session_state.headline_df.copy()

        if headline_df.empty:

            st.info("No headlines found for this period.")

        else:

            headline_df["SENTIMENT_SCORE"] = pd.to_numeric(
                headline_df["SENTIMENT_SCORE"],
                errors="coerce",
            )

            left, right = st.columns(2)

            with left:
                selected_labels = st.multiselect(
                    "Sentiment classification",
                    sorted(
                        headline_df["SENTIMENT_LABEL"]
                        .dropna()
                        .unique()
                    ),
                )

            with right:
                keyword = st.text_input(
                    "Search headlines",
                    placeholder="Enter a keyword...",
                )

            if selected_labels:

                headline_df = headline_df[
                    headline_df["SENTIMENT_LABEL"].isin(
                        selected_labels
                    )
                ]

            if keyword:

                headline_df = headline_df[
                    headline_df["HEADLINE"].str.contains(
                        keyword,
                        case=False,
                        na=False,
                        regex=False,
                    )
                ]

            st.markdown(
                f"**{len(headline_df):,} matching headlines**"
            )

            st.caption(
                "Search and sentiment filters apply to the "
                "1,000 most recent retrieved records."
            )

            def highlight_sentiment(value):
                """Apply financial colors to sentiment labels."""

                colors = {
                    "positive": GREEN,
                    "negative": RED,
                    "neutral": GRAY,
                }

                color = colors.get(
                    str(value).lower(),
                    NAVY,
                )

                return f"color: {color}; font-weight: bold;"

            display_df = headline_df[
                [
                    "HEADLINE",
                    "SENTIMENT_LABEL",
                    "SENTIMENT_SCORE",
                    "SOURCE_SYSTEM",
                    "PUBLISHED_AT_UTC",
                    "TRADING_DATE_KEY",
                    "URL",
                ]
            ].copy()

            styled_headlines = display_df.style.map(
                highlight_sentiment,
                subset=["SENTIMENT_LABEL"],
            )

            st.dataframe(
                styled_headlines,
                column_config={
                    "HEADLINE": st.column_config.TextColumn(
                        "Headline",
                        width="large",
                    ),
                    "SENTIMENT_LABEL": "Sentiment",
                    "SENTIMENT_SCORE":
                        st.column_config.NumberColumn(
                            "Score",
                            format="%.3f",
                        ),
                    "SOURCE_SYSTEM": "Source",
                    "PUBLISHED_AT_UTC": "Published (UTC)",
                    "TRADING_DATE_KEY": "Trading Date Key",
                    "URL": st.column_config.LinkColumn(
                        "Article",
                        display_text="Read article",
                    ),
                },
                height=520,
                hide_index=True,
                width="stretch",
            )

            st.caption(
                "Headlines are filtered by assigned trading date. "
                "Some historical articles contain date-only "
                "publication information."
            )

    else:
        st.info(
            "Load headlines to explore news for the "
            "selected company and date range."
        )


# ============================================================
# TAB 5: DATA HEALTH
# ============================================================

with tab5:

    st.subheader("Data Quality & Pipeline Monitoring")

    st.caption(
        "Historical data coverage and Snowflake "
        "pipeline validation results."
    )

    # Calculate selected-period coverage indicators
    total_days = len(filtered_df)

    news_days = (
        filtered_df["ARTICLE_COUNT"] > 0
    ).sum()

    gap_days = (
        filtered_df["NEWS_COVERAGE"].str.lower() == "gap"
    ).sum()

    col1, col2, col3 = st.columns(3)

    with col1:
        render_kpi(
            "Trading Days",
            f"{total_days:,}",
            "Selected analysis period",
        )

    with col2:
        render_kpi(
            "Days With News",
            f"{news_days:,}",
            "Trading days with articles",
            GREEN,
        )

    with col3:
        render_kpi(
            "Coverage Gap Days",
            f"{gap_days:,}",
            "Known historical coverage gap",
            GRAY,
        )

    # Visualize full historical news coverage
    with st.container(border=True):

        st.subheader("Historical News Coverage")

        coverage_df = company_df.copy()
        coverage_df["Trading Day"] = 1

        coverage_chart = px.bar(
            coverage_df,
            x="TRADING_DATE",
            y="Trading Day",
            color="NEWS_COVERAGE",
            color_discrete_map=COVERAGE_COLORS,
            labels={
                "TRADING_DATE": "Date",
                "NEWS_COVERAGE": "Coverage Source",
            },
        )

        coverage_chart.update_yaxes(visible=False)
        coverage_chart.update_layout(bargap=0)

        st.plotly_chart(
            style_chart(coverage_chart, height=180),
            width="stretch",
        )

        st.caption(
            "Full company history, regardless of "
            "the selected date range."
        )

    st.warning(
        "Historical news coverage contains a gap between "
        "the FNSPID and Finnhub datasets. Stock prices may "
        "remain available during this period. Missing news "
        "must not be interpreted as neutral sentiment."
    )

    # Retrieve Snowflake pipeline quality checks
    with st.container(border=True):

        st.subheader("Pipeline Quality Checks")

        st.caption(
            "Validation results apply to the entire pipeline."
        )

        if st.button(
            "Load pipeline quality checks",
            type="primary",
        ):

            try:
                with st.spinner("Retrieving quality checks..."):

                    st.session_state.dq_df = run_query(
                        DATA_QUALITY_QUERY
                    )

            except SnowflakeError as error:
                st.session_state.pop("dq_df", None)
                show_snowflake_error(
                    "Unable to retrieve quality checks.", error
                )

        if "dq_df" in st.session_state:

            dq_df = st.session_state.dq_df.copy()

            if not dq_df.empty:

                dq_df["RUN_AT"] = pd.to_datetime(
                    dq_df["RUN_AT"]
                )

                # Identify the latest recorded pipeline run
                latest_run_id = dq_df.sort_values(
                    "RUN_AT",
                    ascending=False,
                )["RUN_ID"].iloc[0]

                latest_checks = dq_df[
                    dq_df["RUN_ID"] == latest_run_id
                ].copy()

                passed_checks = latest_checks[
                    "PASSED"
                ].eq(True).sum()

                total_checks = len(latest_checks)

                col1, col2 = st.columns(2)

                with col1:
                    render_kpi(
                        "Latest Recorded Run",
                        latest_checks["RUN_AT"].max().strftime(
                            "%b %d, %Y"
                        ),
                        latest_checks["RUN_AT"].max().strftime(
                            "%H:%M:%S"
                        ),
                    )

                with col2:
                    render_kpi(
                        "Quality Checks Passed",
                        f"{passed_checks}/{total_checks}",
                        "Latest pipeline validation",
                        GREEN
                        if passed_checks == total_checks
                        else RED,
                    )

                if passed_checks == total_checks:
                    st.success(
                        "All latest recorded quality checks passed."
                    )

                else:
                    st.warning(
                        "One or more quality checks did not pass."
                    )

                latest_checks["Status"] = latest_checks[
                    "PASSED"
                ].map({
                    True: "PASS",
                    False: "FAIL",
                }).fillna("UNKNOWN")

                st.dataframe(
                    latest_checks[
                        [
                            "CHECK_NAME",
                            "METRIC_VALUE",
                            "EXPECTED",
                            "Status",
                        ]
                    ],
                    column_config={
                        "CHECK_NAME": "Validation Check",
                        "METRIC_VALUE": "Observed Value",
                        "EXPECTED": "Expected Result",
                    },
                    hide_index=True,
                    width="stretch",
                )

                with st.expander("View quality check history"):

                    st.dataframe(
                        dq_df,
                        hide_index=True,
                        width="stretch",
                    )

            else:
                st.info("No quality check results available.")


# ============================================================
# 7. DASHBOARD FOOTER
# ============================================================

st.divider()

st.caption(
    "Financial News Sentiment & Price Platform | "
    "Cloud Native Data Engineering"
)

st.caption(
    "GCP → Databricks → Snowflake → Streamlit"
)

st.caption(
    "For educational and analytical purposes. "
    "Not investment advice."
)
