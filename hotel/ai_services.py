from __future__ import annotations

import json
import logging
from datetime import timedelta
from typing import Any

from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)


def _coerce_json_payload(raw: str) -> str:
    text = raw.strip()
    if text.startswith("```"):
        without_fence = text.split("\n", 1)[1]
        if "```" in without_fence:
            without_fence = without_fence.rsplit("```", 1)[0]
        return without_fence.strip()
    return text


def _client():
    api_key = settings.ANTHROPIC_API_KEY
    if not api_key:
        return None
    from anthropic import Anthropic

    return Anthropic(api_key=api_key)


def analyze_guest_feedback(text: str) -> dict[str, Any]:
    """
    Returns sentiment ∈ {positive, negative, neutral} and topics like
    cleanliness, staff, dining, amenities, booking, noise, etc.
    """
    normalized = json.dumps({"comment": text.strip()})

    cli = _client()
    if not cli:
        return {"sentiment": "neutral", "topics": [], "notes": "ANTHROPIC_API_KEY unset"}

    try:
        message = cli.messages.create(
            model="claude-3-5-sonnet-latest",
            max_tokens=600,
            system=(
                "You classify hotel guest commentary. Respond ONLY valid JSON matching "
                '{"sentiment":"positive|negative|neutral","topics":["string",...],"rationale":"string"}. '
                "Topics MUST be lowercase single words where possible "
                "(e.g. cleanliness, staff, timing, amenities, billing, booking, noise, dining)."
            ),
            messages=[{"role": "user", "content": normalized}],
        )
        txt = "".join(part.text for part in message.content if hasattr(part, "text")).strip()
        data = json.loads(_coerce_json_payload(txt))
        topics = []
        raw_topics = data.get("topics") or []
        if isinstance(raw_topics, list):
            topics = [
                str(t).strip().lower()
                for t in raw_topics
                if isinstance(t, (str, int))
            ]
        sentiment = str(data.get("sentiment") or "").lower().strip()
        if sentiment not in {"positive", "negative", "neutral"}:
            sentiment = "neutral"
        return {"sentiment": sentiment, "topics": topics[:12]}
    except Exception as exc:
        logger.warning("analyze_guest_feedback failure: %s", exc)
        return {"sentiment": "neutral", "topics": [], "notes": "AI unavailable"}


def build_daily_analysis_context_bundle() -> dict[str, Any]:
    from django.contrib.auth import get_user_model
    from django.db.models import Count

    from accounts.models import LoginLog
    from inventory.models import Consumable, Equipment

    User = get_user_model()
    from hotel.models import GuestComment, ServiceRequest

    cutoff = timezone.now() - timedelta(hours=24)

    inventory_rows = []
    alerts = []
    for item in Consumable.objects.all():
        bucket = inventory_rows
        snapshot = {
            "name": item.name,
            "category": item.category.name if getattr(item, "category_id", None) else "",
            "quantity": item.quantity_on_hand,
            "threshold": item.low_stock_threshold,
        }
        bucket.append(snapshot)
        if item.quantity_on_hand <= item.low_stock_threshold:
            alerts.append(
                {
                    "item": item.name,
                    "category": item.category.name if getattr(item, "category_id", None) else "",
                    "severity": "critical_supply",
                    "detail": (
                        f"Below threshold ({item.quantity_on_hand} remaining "
                        f"vs threshold {item.low_stock_threshold})"
                    ),
                }
            )

    service_requests_recent = []
    for req in ServiceRequest.objects.filter(updated_at__gte=cutoff):
        service_requests_recent.append(
            {
                "status": req.status,
                "label": req.service_part.label if req.service_part_id else "?",
                "detail": req.detail[:180],
                "guest": getattr(req.guest, "username", ""),
            }
        )

    login_samples = []
    for log in LoginLog.objects.filter(login_timestamp__gte=cutoff):
        login_samples.append(
            {
                "user": getattr(log.user, "username", ""),
                "when": log.login_timestamp.isoformat(),
                "ip": log.ip_address,
            }
        )

    sentiment_rows = GuestComment.objects.values("ai_sentiment").annotate(total=Count("id"))

    sentiment_payload = []
    unknown = GuestComment.objects.filter(ai_sentiment="").count()
    for row in sentiment_rows:
        sentiment_payload.append(
            {
                "bucket": row.get("ai_sentiment") or "pending",
                "count": row.get("total", 0),
            }
        )

    breakdown = {"sentiments": sentiment_payload, "pending_analysis": unknown}

    equipment_flags = Equipment.objects.exclude(
        status=Equipment.STATUS_OPERATIONAL
    ).count()

    aggregate = {
        "generated_at_iso": timezone.now().isoformat(),
        "consumables_snapshot": inventory_rows,
        "low_supply_alerts": alerts,
        "service_requests_recent": service_requests_recent,
        "login_events_recent": login_samples[:250],
        "guest_comments_sentiment_mix": breakdown,
        "equipment_out_of_band": equipment_flags,
        "active_guest_accounts": User.objects.filter(role=User.ROLE_GUEST, is_active=True).count(),
    }
    aggregate["plain_text_digest"] = _render_aggregate_digest_lines(aggregate)
    return aggregate


def _render_aggregate_digest_lines(blob: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append("=== LOUNGE HOTEL daily digest ===")
    for alert in blob.get("low_supply_alerts", []):
        lines.append(f"SUPPLY_ALERT: {alert['item']} — {alert['detail']}")

    reqs = blob.get("service_requests_recent") or []
    lines.append(f"Service requests tracked (recent window): {len(reqs)}")

    logins = blob.get("login_events_recent") or []
    lines.append(f"Login events tracked (recent window): {len(logins)}")

    lines.append(f"Guests active in system: {blob.get('active_guest_accounts', 0)}")
    lines.append(f"Equipment not operational (count flagged): {blob.get('equipment_out_of_band', 0)}")
    return "\n".join(lines)


def run_daily_report_analysis() -> dict[str, Any]:
    """
    Sends aggregate hotel context to Claude; returns structured display payload.
    """
    bundle = build_daily_analysis_context_bundle()
    cli = _client()
    digest = bundle["plain_text_digest"]
    serialized = json.dumps(bundle, indent=2, default=str)[:32000]

    if not cli:
        html = (
            '<section class="ai-card"><p class="muted">'
            "Anthropic credentials are unavailable. Showing structured snapshot only.</p>"
            f"<pre>{_escape_for_pre(serialized)}</pre></section>"
        )
        return {
            "ok": False,
            "structured": bundle,
            "html": html,
            "markdown": "```json\n" + serialized + "\n```",
        }

    try:
        message = cli.messages.create(
            model="claude-3-5-sonnet-latest",
            max_tokens=1500,
            system=(
                "You are LOUNGE HOTEL's overnight operations synthesizer."
                " Return ONLY compact JSON shaped as "
                '{"executive_summary":"markdown paragraph","risk_alerts":[{"title":"","detail":"","severity":"high|medium|low"}]'
                ',"recommended_actions":[{"title":"","owner_role":"guest|staff|management","due":"ASAP OR date"}]'
                ', "pulse_line":"single sentence morale line"}.'
            ),
            messages=[
                {
                    "role": "user",
                    "content": digest + "\n\nRAW CONTEXT (trimmed):\n" + serialized,
                }
            ],
        )
        raw = "".join(part.text for part in message.content if hasattr(part, "text")).strip()
        decoded = json.loads(_coerce_json_payload(raw))
        html = _decoded_to_dashboard_html(decoded)
        markdown = decoded.get("executive_summary") or ""
        pulse = decoded.get("pulse_line") or ""
        return {
            "ok": True,
            "structured": bundle,
            "decoded": decoded,
            "html": html + f'<p class="pulse-line">{_escape_inline(pulse)}</p>',
            "markdown": markdown,
        }
    except Exception as exc:
        logger.exception("run_daily_report_analysis failed: %s", exc)
        html = (
            '<section class="ai-card ai-card--danger"><p>AI analysis unavailable right now.'
            '</p><pre>' + _escape_for_pre(serialized) + '</pre></section>'
        )
        return {
            "ok": False,
            "structured": bundle,
            "html": html,
            "markdown": str(exc),
            "error": str(exc),
        }


def _escape_inline(val: str) -> str:
    return (
        str(val)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _escape_for_pre(val: str) -> str:
    return _escape_inline(val)


def _decoded_to_dashboard_html(blob: dict[str, Any]) -> str:
    exec_summary = blob.get("executive_summary") or ""
    exec_html = f'<article class="ai-card"><div class="ai-card__label">Executive summary</div><div>{_simple_markdown_to_html(exec_summary)}</div></article>'

    risks = blob.get("risk_alerts") or []
    risk_items = "".join(
        f'<li class="severity-{str(r.get("severity","medium")).lower()}">'
        f'<strong>{_escape_inline(str(r.get("title","")))}</strong>'
        f'<p>{_escape_inline(str(r.get("detail","")))}</p></li>'
        for r in risks
        if isinstance(r, dict)
    )
    risk_html = f'<section class="ai-card"><div class="ai-card__label">Risk signals</div><ul class="ai-list">{risk_items}</ul></section>'

    actions = blob.get("recommended_actions") or []
    action_items = "".join(
        f'<li><strong>{_escape_inline(str(a.get("title","")))}</strong>'
        f'<span class="pill">{_escape_inline(str(a.get("owner_role","staff")))}</span>'
        f'<em>{_escape_inline(str(a.get("due","ASAP")))}</em></li>'
        for a in actions
        if isinstance(a, dict)
    )
    action_html = f'<section class="ai-card"><div class="ai-card__label">Recommended actions</div><ol class="ai-ordered">{action_items}</ol></section>'

    return exec_html + risk_html + action_html


def _simple_markdown_to_html(text: str) -> str:
    """Minimal markdown: paragraphs split by blank lines, **bold** pairs."""
    blocks = [b.strip() for b in text.strip().split("\n\n") if b.strip()]
    html_blocks = []
    for block in blocks:
        segments = _escape_inline(block).split("**")
        stitched = []
        for idx, seg in enumerate(segments):
            if idx % 2 == 1:
                stitched.append(f"<strong>{seg}</strong>")
            else:
                stitched.append(seg)
        html_blocks.append(f"<p>{''.join(stitched)}</p>")
    return "".join(html_blocks)


def build_dining_intelligence_context_bundle() -> dict[str, Any]:
    """Structured snapshot for dining / F&B AI and rule-based fallbacks."""
    from inventory.models import Consumable, FoodReview

    reviews = []
    for r in FoodReview.objects.select_related("created_by").order_by("-year", "-month")[:36]:
        reviews.append(
            {
                "year": r.year,
                "month": r.month,
                "month_label": r.get_month_display(),
                "average_score": str(r.average_score) if r.average_score is not None else None,
                "summary_excerpt": (r.summary or "")[:400],
            }
        )

    fb_items: list[dict[str, Any]] = []
    alerts: list[dict[str, Any]] = []
    for item in Consumable.objects.filter(
        category__name__in=("Food", "Beverages"),
    ).select_related("category").order_by("category__sort_order", "category__name", "name"):
        row = {
            "name": item.name,
            "category": item.category.name,
            "quantity": item.quantity_on_hand,
            "threshold": item.low_stock_threshold,
            "unit": item.unit_label,
        }
        fb_items.append(row)
        if item.quantity_on_hand <= item.low_stock_threshold:
            alerts.append(
                {
                    "item": item.name,
                    "category": item.category.name,
                    "severity": "critical" if item.quantity_on_hand == 0 else "warning",
                    "detail": (
                        f"{item.quantity_on_hand} {item.unit_label} on hand "
                        f"(threshold {item.low_stock_threshold})"
                    ),
                }
            )

    scores_chrono = [
        (f"{x['year']}-{x['month']}", float(x["average_score"]))
        for x in reversed(reviews)
        if x.get("average_score") is not None
    ]
    trend_note = ""
    if len(scores_chrono) >= 2:
        first, last = scores_chrono[0][1], scores_chrono[-1][1]
        if last > first + 0.2:
            trend_note = "Recorded dining scores trend upward over recent periods."
        elif last < first - 0.2:
            trend_note = "Recorded dining scores trend downward over recent periods."
        else:
            trend_note = "Recorded dining scores are relatively stable across recent periods."
    elif scores_chrono:
        trend_note = "Limited score history; collect more monthly reviews for trend analysis."
    else:
        trend_note = "No numeric scores in archive yet; qualitative summaries only."

    out: dict[str, Any] = {
        "generated_at_iso": timezone.now().isoformat(),
        "monthly_dining_reviews": reviews,
        "food_and_beverage_inventory": fb_items,
        "low_stock_alerts_fnb": alerts,
        "score_trend_heuristic": trend_note,
        "review_count": len(reviews),
    }
    out["plain_text_digest"] = _render_dining_digest_lines(out)
    return out


def _render_dining_digest_lines(blob: dict[str, Any]) -> str:
    lines: list[str] = ["=== LOUNGE HOTEL dining & F&B intelligence digest ==="]
    for a in blob.get("low_stock_alerts_fnb", []):
        lines.append(f"STOCK_ALERT: {a['item']} — {a['detail']}")
    lines.append(blob.get("score_trend_heuristic", ""))
    lines.append(f"Archived monthly reviews: {blob.get('review_count', 0)}")
    for r in (blob.get("monthly_dining_reviews") or [])[:6]:
        lines.append(
            f"REVIEW {r.get('year')}-{r.get('month')}: score={r.get('average_score')} "
            f"excerpt={r.get('summary_excerpt', '')[:120]}"
        )
    return "\n".join(lines)


def _dining_decoded_to_html(decoded: dict[str, Any]) -> str:
    demand = decoded.get("demand_forecast") or ""
    trends = decoded.get("consumption_trends") or ""
    synth = decoded.get("synthesis_report") or ""

    stock_items = decoded.get("stock_intelligence") or []
    stock_lis = "".join(
        f'<li class="severity-{str(s.get("severity", "medium")).lower()}">'
        f"<strong>{_escape_inline(str(s.get('item', '')))}</strong>"
        f"<p>{_escape_inline(str(s.get('alert', '')))}</p></li>"
        for s in stock_items
        if isinstance(s, dict)
    )
    stock_html = (
        f'<section class="ai-card"><div class="ai-card__label">Low stock intelligence</div>'
        f'<ul class="ai-list">{stock_lis}</ul></section>'
        if stock_lis
        else '<section class="ai-card"><div class="ai-card__label">Low stock intelligence</div>'
        "<p>No critical F&amp;B stock flags in the current snapshot.</p></section>"
    )

    demand_html = (
        f'<article class="ai-card"><div class="ai-card__label">Demand outlook</div>'
        f"<div>{_simple_markdown_to_html(demand)}</div></article>"
    )
    trends_html = (
        f'<article class="ai-card"><div class="ai-card__label">Consumption trends</div>'
        f"<div>{_simple_markdown_to_html(trends)}</div></article>"
    )
    synth_html = (
        f'<article class="ai-card"><div class="ai-card__label">Report</div>'
        f"<div>{_simple_markdown_to_html(synth)}</div></article>"
    )
    return demand_html + stock_html + trends_html + synth_html


def _dining_fallback_html(bundle: dict[str, Any]) -> str:
    heuristic = _escape_inline(str(bundle.get("score_trend_heuristic", "")))
    alerts = bundle.get("low_stock_alerts_fnb") or []
    alert_block = "".join(
        f"<li><strong>{_escape_inline(a.get('item', ''))}</strong> — "
        f"{_escape_inline(a.get('detail', ''))}</li>"
        for a in alerts
    )
    if not alert_block:
        alert_block = "<li>No food or beverage SKUs are below threshold right now.</li>"
    serialized = json.dumps(bundle, indent=2, default=str)[:12000]
    return (
        f'<article class="ai-card"><div class="ai-card__label">Heuristic trend signal</div>'
        f"<p>{heuristic}</p></article>"
        f'<section class="ai-card"><div class="ai-card__label">Low stock (rules-based)</div>'
        f'<ul class="ai-list">{alert_block}</ul></section>'
        f'<section class="ai-card"><div class="ai-card__label">Structured snapshot</div>'
        f"<pre>{_escape_for_pre(serialized)}</pre></section>"
    )


def run_dining_intelligence_analysis() -> dict[str, Any]:
    """
    F&B / monthly dining console: demand-style narrative, stock intelligence, trends, report body.
    """
    bundle = build_dining_intelligence_context_bundle()
    digest = bundle["plain_text_digest"]
    serialized = json.dumps(bundle, indent=2, default=str)[:28000]
    cli = _client()

    if not cli:
        html = (
            '<section class="ai-card"><p class="muted">Anthropic credentials are unavailable. '
            "Showing rules-based dining and inventory snapshot.</p></section>"
            + _dining_fallback_html(bundle)
        )
        return {
            "ok": False,
            "structured": {"context": bundle, "decoded": {}},
            "html": html,
            "markdown": bundle["score_trend_heuristic"],
        }

    try:
        message = cli.messages.create(
            model="claude-3-5-sonnet-latest",
            max_tokens=2200,
            system=(
                "You are LOUNGE HOTEL's F&B and dining operations analyst. "
                "Using ONLY the digest and JSON context provided, respond with compact JSON:\n"
                '{"demand_forecast":"markdown: plausible near-term dining demand drivers and caveats",'
                '"consumption_trends":"markdown: how inventory and review history suggest consumption patterns",'
                '"stock_intelligence":[{"item":"","alert":"","severity":"high|medium|low"}],'
                '"synthesis_report":"markdown: concise executive report for the manager"}\n'
                "Be practical and hotel-specific; if data is thin, say so explicitly."
            ),
            messages=[
                {
                    "role": "user",
                    "content": digest + "\n\nRAW CONTEXT (trimmed):\n" + serialized,
                }
            ],
        )
        raw = "".join(part.text for part in message.content if hasattr(part, "text")).strip()
        decoded = json.loads(_coerce_json_payload(raw))
        if not isinstance(decoded, dict):
            decoded = {}
        html = _dining_decoded_to_html(decoded)
        md_parts = [
            str(decoded.get("demand_forecast") or ""),
            str(decoded.get("consumption_trends") or ""),
            str(decoded.get("synthesis_report") or ""),
        ]
        markdown = "\n\n".join(p for p in md_parts if p.strip())
        return {
            "ok": True,
            "structured": {"context": bundle, "decoded": decoded},
            "html": html,
            "markdown": markdown,
        }
    except Exception as exc:
        logger.exception("run_dining_intelligence_analysis failed: %s", exc)
        html = (
            '<section class="ai-card ai-card--danger"><p>AI dining analysis unavailable. '
            f"{_escape_inline(str(exc))}</p></section>"
            + _dining_fallback_html(bundle)
        )
        return {
            "ok": False,
            "structured": {"context": bundle, "decoded": {}, "error": str(exc)},
            "html": html,
            "markdown": str(exc),
        }
