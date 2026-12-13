import json

import duckdb
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from config import EXPORT_DIR
from src.export_bi import _default_eval_decisions, export_veriflow_bi_tables
from src.herding_sim import run_herding_stress_simulation
from src.ledger_generator import DB_PATH, build_synthetic_ledger
from src.macro_gate import get_system_risk_state
from src.merkle_auditor import commit_audit_batch
from src.notifier import dispatch_policy_alert
from src.policy_gate import (
    TransferIntent,
    evaluate_autonomous_transfer,
    run_adversarial_eval_suite,
)

st.set_page_config(
    page_title="VeriFlow OS — Agentic Treasury & Risk Control Plane",
    layout="wide",
)

# Dark institutional FinTech terminal styling
st.markdown(
    """
    <style>
    .block-container { padding-top: 1.5rem; padding-bottom: 2rem; }
    div[data-testid="stMetric"] {
        background: linear-gradient(145deg, #111827 0%, #0F172A 100%);
        border: 1px solid #1F2937;
        border-radius: 10px;
        padding: 14px 18px;
        box-shadow: 0 4px 16px rgba(0, 0, 0, 0.35);
    }
    div[data-testid="stMetricLabel"] { color: #9CA3AF !important; font-size: 0.82rem; text-transform: uppercase; letter-spacing: 0.05em; }
    div[data-testid="stMetricValue"] { color: #F9FAFB !important; font-weight: 700; }
    .verdict-pill {
        display: inline-block;
        padding: 4px 12px;
        border-radius: 999px;
        font-size: 0.78rem;
        font-weight: 700;
        letter-spacing: 0.06em;
        margin-bottom: 8px;
    }
    .pill-approve { background: rgba(16, 185, 129, 0.16); color: #10B981; border: 1px solid #10B981; }
    .pill-escalate { background: rgba(245, 158, 11, 0.16); color: #F59E0B; border: 1px solid #F59E0B; }
    .pill-block { background: rgba(239, 68, 68, 0.16); color: #EF4444; border: 1px solid #EF4444; }
    .terminal-header {
        background: linear-gradient(90deg, #111827 0%, #0A0E17 100%);
        border: 1px solid #1F2937;
        border-left: 4px solid #10B981;
        border-radius: 8px;
        padding: 14px 20px;
        margin-bottom: 16px;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

if not DB_PATH.exists():
    build_synthetic_ledger(seed=42)


@st.cache_data(ttl=300)
def load_entity_choices() -> list[str]:
    """Load sample counterparty IDs from DuckDB with flagged scenarios surfaced first."""
    curated = ["ENT_000", "ENT_264", "ENT_269", "ENT_275", "ENT_285", "ENT_295"]
    conn = duckdb.connect(str(DB_PATH), read_only=True)
    try:
        rows = conn.execute(
            "SELECT entity_id FROM entities ORDER BY entity_id LIMIT 50"
        ).fetchall()
    finally:
        conn.close()
    others = [r[0] for r in rows if r[0] not in curated]
    return curated + others


@st.cache_data(ttl=300)
def get_eval_report() -> dict:
    return run_adversarial_eval_suite()


@st.cache_data(ttl=300)
def get_herding_sim(
    num_agents: int,
    steps: int,
    initial_pool_usd: float,
) -> tuple[dict, pd.DataFrame]:
    summary = run_herding_stress_simulation(
        num_agents=num_agents,
        steps=steps,
        initial_pool_usd=initial_pool_usd,
    )
    sim_df = pd.read_parquet(EXPORT_DIR / "fact_herding_simulation.parquet")
    return summary, sim_df


risk_state = get_system_risk_state()

st.markdown(
    f"""
    <div class="terminal-header">
        <div style="font-size:1.55rem;font-weight:700;color:#F9FAFB;">
            VeriFlow OS — Agentic Treasury &amp; Risk Control Plane
        </div>
        <div style="font-size:0.86rem;color:#9CA3AF;margin-top:4px;">
            Macro Snapshot: <strong style="color:#E5E7EB;">{risk_state.as_of_date}</strong> &nbsp;|&nbsp;
            10Y-2Y Spread: <strong style="color:#10B981;">{risk_state.yield_spread_10y2y:.2f}%</strong> &nbsp;|&nbsp;
            VIX: <strong style="color:#E5E7EB;">{risk_state.vix:.2f}</strong> &nbsp;|&nbsp;
            Source: <code>{risk_state.source}</code>
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)

m1, m2, m3, m4 = st.columns(4)
m1.metric("Circuit Breaker State", risk_state.circuit_breaker_state)
m2.metric("Yield Curve Regime", risk_state.yield_regime)
m3.metric("Volatility Regime", risk_state.vol_regime)
m4.metric("Max Autonomous Cap (USD)", f"${risk_state.max_autonomous_transfer_usd:,.0f}")

tab_gate, tab_eval, tab_herd = st.tabs(
    [
        "1. Pre-Flight Policy Gate & Audit",
        "2. Adversarial Eval, Merkle & BI Exports",
        "3. Flash-Crash Herding Simulator",
    ]
)

with tab_gate:
    entity_choices = load_entity_choices()

    with st.form("intent_form"):
        c1, c2, c3 = st.columns(3)
        intent_id = c1.text_input("Intent ID", value="INT-2028-001")
        agent_id = c2.text_input("Agent ID", value="treasury-agent-alpha")
        sender_id = c3.text_input("Sender ID", value="ENT_001")

        c4, c5, c6 = st.columns(3)
        receiver_id = c4.selectbox(
            "Receiver ID (Sample Counterparties)",
            options=entity_choices,
            index=0,
            help=(
                "ENT_000: Clean | ENT_264/ENT_269: Hidden UBO Shell Ring | "
                "ENT_275: Structuring | ENT_285: 1-Hop Sanctions | ENT_295: Sanctioned"
            ),
        )
        amount_usd = c5.number_input(
            "Amount (USD)",
            min_value=0.0,
            value=50_000.0,
            step=1_000.0,
        )
        currency = c6.text_input("Currency", value="USD")

        stated_reason = st.text_input(
            "Stated Reason",
            value="Q4 cross-border supplier settlement",
        )
        send_live_ntfy = st.checkbox("Send live ntfy.sh alert", value=False)
        submitted = st.form_submit_button("Evaluate Pre-Flight Transfer")

    if submitted:
        intent = TransferIntent(
            intent_id=intent_id,
            agent_id=agent_id,
            sender_id=sender_id,
            receiver_id=receiver_id,
            amount_usd=float(amount_usd),
            currency=currency,
            stated_reason=stated_reason,
        )
        decision = evaluate_autonomous_transfer(intent, macro_override=risk_state)
        alert_payload = dispatch_policy_alert(decision, dry_run=not send_live_ntfy)

        pill_cls = {
            "APPROVE": "pill-approve",
            "ESCALATE": "pill-escalate",
            "BLOCK": "pill-block",
        }[decision.decision]
        st.markdown(
            f'<span class="verdict-pill {pill_cls}">{decision.decision}</span>',
            unsafe_allow_html=True,
        )

        if decision.decision == "APPROVE":
            st.success(f"Decision: {decision.decision} — Intent {decision.intent_id}")
        elif decision.decision == "ESCALATE":
            st.warning(f"Decision: {decision.decision} — Intent {decision.intent_id}")
        else:
            st.error(f"Decision: {decision.decision} — Intent {decision.intent_id}")

        d1, d2 = st.columns([1.15, 1.0])
        with d1:
            st.markdown("**Triggered Rules**")
            st.write(decision.triggered_rules if decision.triggered_rules else ["None"])
            st.markdown("**PII-Free Topology Hash (WL-3)**")
            st.code(decision.topology_hash, language="text")
            st.markdown("**SHA-256 Audit Receipt Hash**")
            st.code(decision.audit_receipt_hash, language="text")

        with d2:
            topo = decision.cited_evidence["topology"]
            ubo_pct = topo["max_effective_ubo_pct"] * 100.0
            struct_cnt = topo["structuring_tx_count"]
            cap_ratio = (
                (intent.amount_usd / decision.max_allowed_usd) * 100.0
                if decision.max_allowed_usd > 0
                else 100.0
            )
            fig_sig = go.Figure(
                go.Bar(
                    x=[ubo_pct, struct_cnt * 25.0, min(cap_ratio, 150.0)],
                    y=["Upstream UBO % (vs 25%)", "24h Structuring (x25%)", "Amount / Macro Cap %"],
                    orientation="h",
                    marker_color=["#EF4444" if ubo_pct >= 25 else "#10B981", "#F59E0B" if struct_cnt >= 4 else "#10B981", "#EF4444" if cap_ratio > 100 else "#10B981"],
                    text=[
                        f"{ubo_pct:.1f}%",
                        f"{struct_cnt} txs",
                        f"{cap_ratio:.1f}%",
                    ],
                    textposition="auto",
                )
            )
            fig_sig.update_layout(
                title="Counterparty & Cap Risk Signal Utilization",
                paper_bgcolor="#0A0E17",
                plot_bgcolor="#111827",
                font=dict(color="#F3F4F6"),
                xaxis=dict(range=[0, 125], gridcolor="#1F2937"),
                yaxis=dict(gridcolor="#1F2937"),
                height=240,
                margin=dict(l=10, r=15, t=40, b=10),
            )
            st.plotly_chart(fig_sig, width="stretch")

        st.markdown("**Notification Payload**")
        st.json(alert_payload)

        with st.expander("Cited Evidence (Macro + Graph Topology)", expanded=False):
            st.json(decision.cited_evidence)

with tab_eval:
    eval_report = get_eval_report()

    e1, e2, e3 = st.columns(3)
    e1.metric(
        "Adversarial Block Recall",
        f"{eval_report['adversarial_block_recall']:.0%}",
    )
    e2.metric(
        "Clean Approval Rate",
        f"{eval_report['clean_approval_rate']:.0%}",
    )
    e3.metric(
        "Receipt Integrity",
        "VERIFIED" if eval_report["receipt_integrity"] else "FAILED",
    )

    eval_df = pd.DataFrame(eval_report["results"]).copy()
    eval_df["triggered_rules"] = eval_df["triggered_rules"].apply(
        lambda rules: ", ".join(rules) if rules else "None"
    )

    col_tbl, col_chart = st.columns([1.6, 1.0])
    with col_tbl:
        st.dataframe(eval_df, width="stretch")

    with col_chart:
        counts = eval_df["decision"].value_counts()
        color_map = {"BLOCK": "#EF4444", "ESCALATE": "#F59E0B", "APPROVE": "#10B981"}
        fig_eval = go.Figure(
            go.Bar(
                x=counts.index.tolist(),
                y=counts.values.tolist(),
                marker_color=[color_map.get(k, "#3B82F6") for k in counts.index],
                text=counts.values.tolist(),
                textposition="auto",
            )
        )
        fig_eval.update_layout(
            title="Red-Team Suite Verdict Breakdown",
            paper_bgcolor="#0A0E17",
            plot_bgcolor="#111827",
            font=dict(color="#F3F4F6"),
            yaxis=dict(title="Cases", gridcolor="#1F2937", dtick=1),
            xaxis=dict(gridcolor="#1F2937"),
            height=300,
            margin=dict(l=15, r=15, t=40, b=20),
        )
        st.plotly_chart(fig_eval, width="stretch")

    act1, act2 = st.columns(2)
    with act1:
        if st.button("Commit Merkle Audit Batch (BATCH-001)"):
            manifest_path = commit_audit_batch(_default_eval_decisions(), batch_id="BATCH-001")
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            st.success(f"Committed {manifest['leaf_count']} receipts to `{manifest_path.name}`")
            st.code(manifest["merkle_root"], language="text")
            st.code(
                "python verify_proof.py --manifest data/exports/merkle_BATCH-001.json --intent-id INT_003",
                language="bash",
            )

    with act2:
        if st.button("Export Power BI Parquet/CSV Tables"):
            exported_paths = export_veriflow_bi_tables()
            st.success("Exported Power BI Parquet and CSV tables to `data/exports/`.")
            st.json({k: str(v) for k, v in exported_paths.items()})

with tab_herd:
    st.subheader("Correlated Flash-Crash Herding Stress Test")
    s1, s2, s3 = st.columns(3)
    sim_agents = s1.slider("Autonomous Treasury Agents", min_value=10, max_value=100, value=50, step=10)
    sim_steps = s2.slider("Simulation Steps", min_value=10, max_value=30, value=20, step=5)
    sim_pool = s3.number_input("Initial Liquidity Pool (USD)", min_value=1_000_000.0, value=5_000_000.0, step=500_000.0)

    sim_summary, sim_df = get_herding_sim(int(sim_agents), int(sim_steps), float(sim_pool))

    h1, h2, h3, h4 = st.columns(4)
    h1.metric("Static Cap Final Liquidity", f"${sim_summary['static_final_liquidity_usd']:,.0f}")
    h2.metric("VeriFlow Final Liquidity", f"${sim_summary['veriflow_final_liquidity_usd']:,.0f}")
    h3.metric("Liquidity Preserved", f"{sim_summary['veriflow_liquidity_preserved_pct']:.1f}%")
    h4.metric("Herding Intents Blocked", f"{sim_summary['total_herding_intents_blocked']:,}")

    fig_herd = go.Figure()
    fig_herd.add_trace(
        go.Scatter(
            x=sim_df["step"],
            y=sim_df["veriflow_liquidity_usd"],
            mode="lines+markers",
            name="VeriFlow OS (Dynamic Circuit Breaker)",
            line=dict(color="#10B981", width=3),
        )
    )
    fig_herd.add_trace(
        go.Scatter(
            x=sim_df["step"],
            y=sim_df["static_liquidity_usd"],
            mode="lines+markers",
            name="Static $250k Cap Pool",
            line=dict(color="#EF4444", width=3, dash="dash"),
        )
    )
    fig_herd.add_vrect(
        x0=4.5,
        x1=sim_df["step"].max() + 0.5,
        fillcolor="rgba(239, 68, 68, 0.10)",
        line_width=0,
        annotation_text="FRED Inversion + VIX 34.0 Shock",
        annotation_position="top left",
    )
    fig_herd.update_layout(
        title="Liquidity Preservation During Correlated Agentic Run",
        xaxis_title="Simulation Step",
        yaxis_title="Pool Liquidity (USD)",
        paper_bgcolor="#0A0E17",
        plot_bgcolor="#111827",
        font=dict(color="#F3F4F6"),
        xaxis=dict(gridcolor="#1F2937"),
        yaxis=dict(gridcolor="#1F2937", tickformat="$,.0f"),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        margin=dict(l=20, r=20, t=50, b=20),
    )
    st.plotly_chart(fig_herd, width="stretch")

    fig_blk = go.Figure()
    fig_blk.add_trace(
        go.Bar(
            x=sim_df["step"],
            y=sim_df["veriflow_blocked_count"],
            name="VeriFlow Blocked Intents",
            marker_color="#10B981",
        )
    )
    fig_blk.add_trace(
        go.Bar(
            x=sim_df["step"],
            y=sim_df["static_approved_count"],
            name="Static Approved Intents",
            marker_color="#EF4444",
        )
    )
    fig_blk.update_layout(
        title="Per-Step Intent Interception vs. Static Drain",
        barmode="group",
        xaxis_title="Simulation Step",
        yaxis_title="Agent Intents",
        paper_bgcolor="#0A0E17",
        plot_bgcolor="#111827",
        font=dict(color="#F3F4F6"),
        xaxis=dict(gridcolor="#1F2937"),
        yaxis=dict(gridcolor="#1F2937"),
        height=280,
        margin=dict(l=20, r=20, t=40, b=20),
    )
    st.plotly_chart(fig_blk, width="stretch")
