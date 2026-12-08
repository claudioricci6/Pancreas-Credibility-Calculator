import pandas as pd
import streamlit as st
from scipy.stats import beta


st.set_page_config(
    page_title="Pancreatic Resection Mortality Credibility Calculator",
    page_icon="🧮",
    layout="centered"
)

st.title("Pancreatic Resection Mortality Credibility Calculator")
st.caption("Credibility-based benchmarking framework for pancreatic surgery outcomes")

st.markdown(
    """
This tool estimates whether a hospital’s postoperative mortality after pancreatic resection is
**credibly below**, **indeterminate**, or **credibly above** a fixed benchmark
using a Bayesian beta-binomial framework. It was developed on Italian data (PNE 2022–2024)
and externally validated in the Netherlands, California, Switzerland, Belgium, and Germany.
"""
)

# ============================================================
# METHODOLOGICAL WARNING (IMPORTANT)
# ============================================================

st.warning(
    """
⚠️ Enter **multi-year cumulative** volume and deaths (2–5 years, as in the development and validation studies)
rather than annual or partial-period data. Shorter observation periods lead to unstable credibility estimates.

When national mortality is **below** the underperformance threshold (benchmark + margin), use the
**conservative prior** (default): otherwise centers with very few procedures and no deaths may be labeled
"better than benchmark" on the strength of the prior alone.
"""
)

# ============================================================
# SIDEBAR - MODEL SETTINGS
# ============================================================

st.sidebar.header("Model settings")

endpoint = st.sidebar.selectbox(
    "Mortality endpoint reported by the data source",
    ["90-day", "30-day", "In-hospital"],
    index=0,
    help="Used for labels only. The 5% benchmark was defined for 90-day mortality; with shorter endpoints the benchmark is less demanding."
)

years = st.sidebar.number_input(
    "Observation period (years)",
    min_value=1,
    max_value=10,
    value=3,
    step=1
)

benchmark = st.sidebar.number_input(
    f"Benchmark {endpoint.lower()} mortality (%)",
    min_value=0.1,
    max_value=50.0,
    value=5.0,
    step=0.1,
    format="%.1f"
) / 100

delta = st.sidebar.number_input(
    "Underperformance margin (%)",
    min_value=0.1,
    max_value=20.0,
    value=1.0,
    step=0.1,
    format="%.1f"
) / 100

national_mortality = st.sidebar.number_input(
    f"Reference national {endpoint.lower()} mortality (%)",
    min_value=0.1,
    max_value=50.0,
    value=8.16,
    step=0.01,
    format="%.2f"
) / 100

st.sidebar.caption(
    "Default: 8.16%, the observed Italian national 90-day mortality in PNE 2022–2024. Enter the national mortality of your own system for the same period and endpoint."
)

prior_mode = st.sidebar.radio(
    "Prior centering",
    ["Conservative: max(national mortality, benchmark + margin) (recommended)",
     "National mortality (original Italian specification)"],
    index=0
)
prior_mean = max(national_mortality, benchmark + delta) if prior_mode.startswith("Conservative") else national_mortality
st.sidebar.caption(
    f"Prior mean used: **{prior_mean*100:.2f}%**. The two options coincide when national mortality is at or above "
    f"the underperformance threshold ({(benchmark+delta)*100:.1f}%), as in Italy."
)

m_prior = st.sidebar.number_input(
    "Prior effective sample size (weight of national reference data, procedures)",
    min_value=1.0,
    max_value=500.0,
    value=25.0,
    step=0.1,
    format="%.1f"
)

st.sidebar.caption(
    "Default: 25 procedures. The weight of the center's own data is n/(n + 25): 50% at 25, 80% at 100 and 90% at 225 procedures. Values of 10 and 50 were explored in the sensitivity analysis of the paper."
)

threshold = st.sidebar.number_input(
    "Posterior probability threshold for classification",
    min_value=0.50,
    max_value=0.99,
    value=0.80,
    step=0.01,
    format="%.2f"
)

# ============================================================
# INPUT SECTION
# ============================================================

st.header("Center input (multi-year cumulative data)")

volume_period = int(st.number_input(
    f"Number of procedures over {years} years",
    min_value=1,
    value=50,
    step=1
))

input_mode = st.radio(
    "Mortality input",
    [f"Crude {endpoint.lower()} mortality (%), as reported by the data source", f"Number of {endpoint.lower()} deaths"],
    horizontal=False
)

if input_mode.startswith("Crude"):
    crude_mortality_percent = st.number_input(
        f"Observed crude {endpoint.lower()} mortality (%) over {years} years",
        min_value=0.0,
        max_value=100.0,
        value=4.0,
        step=0.01,
        format="%.2f"
    )
    deaths_input = None
else:
    deaths_input = int(st.number_input(
        f"Number of {endpoint.lower()} deaths over {years} years",
        min_value=0,
        max_value=volume_period,
        value=min(2, volume_period),
        step=1
    ))
    crude_mortality_percent = 100 * deaths_input / volume_period


def reconstruct_deaths(n, perc, tol=0.01):
    """Integer death counts compatible with a percentage reported to two decimals.

    Every integer d in 0..n is retained if |100*d/n - perc| <= tol (the reporting
    precision), irrespective of the rounding convention used by the source.
    This is the rule used in the paper (Online Resource 1, Section 3).
    """
    return [d for d in range(n + 1) if abs(100 * d / n - perc) <= tol + 1e-9]

calculate = st.button("Calculate", type="primary")

# ============================================================
# CALCULATION
# ============================================================

if calculate:

    if deaths_input is not None:
        compatible = [deaths_input]
    else:
        compatible = reconstruct_deaths(volume_period, crude_mortality_percent)
        if not compatible:
            nearest = round(volume_period * crude_mortality_percent / 100)
            st.error(
                f"No integer number of deaths out of {volume_period} procedures gives "
                f"{crude_mortality_percent:.2f}% (the closest is {nearest} deaths = "
                f"{100 * nearest / volume_period:.2f}%). Please check the input, or enter the number of deaths."
            )
            st.stop()
    # with two-decimal percentages and realistic volumes the count is unique;
    # if several counts were compatible, metrics would be averaged (midpoint) as in the paper
    estimated_deaths = compatible[0] if len(compatible) == 1 else (compatible[0] + compatible[-1]) / 2

    a = m_prior * prior_mean
    b = m_prior * (1 - prior_mean)

    alpha_post = a + estimated_deaths
    beta_post = b + volume_period - estimated_deaths

    bayesian_smoothed_mortality = alpha_post / (alpha_post + beta_post)
    cri_low, cri_high = beta.ppf([0.025, 0.975], alpha_post, beta_post)

    ccs = beta.cdf(benchmark, alpha_post, beta_post)

    ppm = 1 - beta.cdf(benchmark + delta, alpha_post, beta_post)

    db = benchmark - bayesian_smoothed_mortality

    cas = ccs * max(0, db)
    cas_percent = cas * 100

    # ============================================================
    # CLASSIFICATION
    # ============================================================

    if ccs >= threshold:
        classification = "Credibly better than benchmark"
        tag = "success"
    elif ppm >= threshold:
        classification = "Credibly worse than benchmark"
        tag = "error"
    else:
        classification = "Indeterminate"
        tag = "warning"

    # ============================================================
    # OUTPUT
    # ============================================================

    st.info(
        f"Number of deaths used: **{estimated_deaths}** of {volume_period} procedures "
        f"({volume_period/years:.1f} per year); prior mean {prior_mean*100:.2f}%"
    )
    if volume_period < m_prior:
        st.warning(
            f"The center contributes fewer procedures ({volume_period}) than the prior ({m_prior:.0f}): "
            "the estimate is driven mainly by the prior. Interpret any classification with caution."
        )
    if prior_mean < benchmark + delta:
        st.warning(
            "The prior mean is below the underperformance threshold. Low-volume centers may be labeled "
            "better than benchmark on the strength of the prior alone; the conservative prior is recommended."
        )

    st.header("Classification")

    if tag == "success":
        st.success(classification)
    elif tag == "error":
        st.error(classification)
    else:
        st.warning(classification)

    st.header("Results")

    col1, col2 = st.columns(2)

    with col1:
        st.metric(f"Bayesian-smoothed {endpoint.lower()} mortality", f"{bayesian_smoothed_mortality * 100:.1f}%",
                  help=f"95% credible interval {cri_low * 100:.1f}–{cri_high * 100:.1f}%. Not adjusted for case mix.")
        st.metric("CCS", f"{ccs:.3f}")
        st.metric("PPM", f"{ppm:.3f}")

    with col2:
        st.metric("DB (pp)", f"{db * 100:.1f}")
        st.metric("CAS", f"{cas_percent:.2f}")
        st.metric("Benchmark", f"{benchmark * 100:.1f}%")

    st.caption(
        f"Bayesian-smoothed mortality 95% credible interval: {cri_low * 100:.1f}–{cri_high * 100:.1f}%. "
        "Bayesian-smoothed mortality accounts for the instability due to small denominators; "
        "it is NOT adjusted for case mix and should not be confused with risk-adjusted mortality."
    )

    st.subheader("Interpretation")

    st.markdown(
        f"""
- **CCS** (Center Credibility Score) = probability that true {endpoint.lower()} mortality is below {benchmark*100:.1f}%
- **PPM** (Posterior Probability of Mortality) = probability that true {endpoint.lower()} mortality exceeds {(benchmark+delta)*100:.1f}%
- **DB** = difference from benchmark ({benchmark*100:.1f}% − Bayesian-smoothed mortality), in percentage points
- **CAS** = credibility-weighted favorable signal
- Classification uses only CCS and PPM; DB and CAS are descriptive

**CAS interpretation:**
- 0 → no credible advantage  
- <1 → weak or marginal signal (possible dilution zone)  
- ≥1 → substantial credible favorable signal
"""
    )

    st.divider()

    st.caption(
        "Developed on 3-year aggregated PNE data (Italy, 2022–2024) and externally validated on aggregated data "
        "from the Netherlands, California, Switzerland, Belgium, and Germany. Shorter observation periods reduce the "
        "statistical validity of CCS estimates."
    )

    st.caption(
        "All rights reserved © Prof. Claudio Ricci, University of Bologna."
    )
