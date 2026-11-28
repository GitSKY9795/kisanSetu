"""
Sell-Decision Engine — SELL NOW / WAIT / STORE / AGGREGATE

Design:
  1. Tries to use the trained XGBoost model (app/ml/models/decision_model.json).
  2. If model is not yet trained, falls back to the rule-based engine — so the
     API always returns a valid response even during early development.
  3. Generates per-prediction SHAP explanation so farmers understand WHY the
     recommendation was made, not just what it is.
  4. Returns a standardised dict consumed by routes_decision.py and the agent.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

logger = logging.getLogger("kisansetu.decision")

MODEL_DIR = Path(__file__).resolve().parent.parent / "ml" / "models"
MODEL_PATH = MODEL_DIR / "decision_model.json"
LABELS_PATH = MODEL_DIR / "decision_model_labels.json"
SHAP_PATH = MODEL_DIR / "decision_model_shap_summary.json"

FEATURE_COLUMNS = [
    "current_price",
    "predicted_price_7d",
    "price_volatility_30d",
    "storage_capacity_kg",
    "quantity_kg",
    "days_since_harvest",
    "distance_to_nearest_buyer_km",
    "rain_probability_pct",
    "demand_score",
]


# ─────────────────────────── helpers ────────────────────────────────────────

def _load_xgb_model():
    """Load XGBoost model. Returns (None, None) if not yet trained."""
    if not MODEL_PATH.exists() or not LABELS_PATH.exists():
        logger.warning("Decision model files not found at %s; using the rule-based engine", MODEL_PATH)
        return None, None
    try:
        import xgboost as xgb

        model = xgb.XGBClassifier()
        model.load_model(str(MODEL_PATH))
        with open(LABELS_PATH) as f:
            labels = json.load(f)
        return model, labels
    except Exception:
        logger.exception("Could not load the decision model from %s; using the rule-based engine", MODEL_PATH)
        return None, None


def _engineer_features(raw: dict) -> dict:
    """Add derived features — must match train_decision_model.py exactly."""
    current = raw.get("current_price", 0)
    predicted = raw.get("predicted_price_7d", current)
    storage = raw.get("storage_capacity_kg", 0)
    quantity = raw.get("quantity_kg", 0)

    raw["price_change_pct"] = (predicted - current) / max(current, 0.01)
    raw["has_storage"] = int(storage >= quantity)
    raw["expected_gain_per_kg"] = round(predicted - current, 2)
    return raw


def _get_shap_explanation(model, features_dict: dict, labels: list[str]) -> dict[str, float]:
    """Returns per-feature SHAP contribution for the predicted class.

    Normalises across shap/xgboost API versions: multiclass SHAP values come back
    either as a list of one (n_samples, n_features) array per class, or as a single
    (n_samples, n_features, n_classes) ndarray, depending on installed versions.
    """
    try:
        import numpy as np
        import pandas as pd

        all_features = FEATURE_COLUMNS + ["price_change_pct", "has_storage", "expected_gain_per_kg"]
        available = [c for c in all_features if c in features_dict]
        X = pd.DataFrame([{c: features_dict.get(c, 0.0) for c in available}])

        try:
            import shap
        except ImportError:
            # No shap package (e.g. on Vercel): XGBoost computes the same TreeSHAP values
            # natively. Multiclass output is (n_samples, n_classes, n_features + 1 bias).
            import xgboost as xgb

            contribs = np.asarray(model.get_booster().predict(xgb.DMatrix(X), pred_contribs=True))
            pred_class_idx = int(model.predict(X)[0])
            sv = contribs[0, pred_class_idx, :-1] if contribs.ndim == 3 else contribs[0, :-1]
            return {feat: round(float(val), 4) for feat, val in zip(available, sv)}

        explainer = shap.TreeExplainer(model)
        shap_values = explainer.shap_values(X)

        if isinstance(shap_values, list):
            sv_arr = np.stack(shap_values, axis=-1)  # -> (1, features, classes)
        else:
            sv_arr = np.asarray(shap_values)

        if sv_arr.ndim == 3:
            pred_class_idx = int(model.predict(X)[0])
            sv = sv_arr[0, :, pred_class_idx]
        else:
            sv = sv_arr[0]

        return {feat: round(float(val), 4) for feat, val in zip(available, sv)}
    except Exception:
        return {}


# SHAP features that describe the same fact, so a reason is given once per fact.
_REASON_GROUP = {
    "price_change_pct": "price", "expected_gain_per_kg": "price",
    "predicted_price_7d": "price", "current_price": "price",
    "has_storage": "storage", "storage_capacity_kg": "storage", "quantity_kg": "storage",
    "rain_probability_pct": "rain",
    "demand_score": "demand",
    "days_since_harvest": "harvest",
    "price_volatility_30d": "volatility",
}


def _reason_for(group: str, f: dict) -> str | None:
    """A sentence stating what the farm's input actually is. Worded from the value, not
    from a SHAP sign, so it can never claim the opposite of the data. Each sentence must
    also be listed in frontend/src/i18n/serverText.js to be translated."""
    if group == "price":
        pct = f.get("price_change_pct", 0.0) * 100
        if pct >= 1.0:
            return f"Price is expected to rise by {pct:.1f}% in 7 days."
        if pct <= -1.0:
            return f"Price is forecast to fall {abs(pct):.1f}% this week."
        return "Market prices are stable with minor expected fluctuation."
    if group == "storage":
        if f.get("has_storage"):
            return f"You have enough storage ({f.get('storage_capacity_kg', 0):.0f} kg available)."
        return "Lack of storage is limiting your options."
    if group == "rain":
        rain = f.get("rain_probability_pct", 0.0)
        if rain > 60:
            return "High chance of rain is a risk to stored produce."
        return f"Rain risk is low this week ({rain:.0f}%)."
    if group == "demand":
        score = f.get("demand_score", 0.5)
        if score > 0.75:
            return "Buyer demand in your area is strong right now."
        if score < 0.45:
            return "Low buyer demand in your area suggests waiting."
        return "Buyer demand in your area is moderate."
    if group == "harvest":
        days = int(f.get("days_since_harvest", 0))
        if days > 14:
            return f"Crop harvested {days} days ago — perishability risk is increasing."
        return "Crop has been harvested recently — holding is feasible."
    if group == "volatility":
        return f"Prices have fluctuated by about {f.get('price_volatility_30d', 0.0) * 100:.0f}% over the last 30 days."
    return None


def _human_readable_shap(shap_per_feat: dict[str, float], features: dict | None = None) -> list[str]:
    """Plain-language reasons for the chosen action.

    SHAP values here are for the predicted class: a positive value means that input pushed
    the model TOWARD the action it chose. Only those are reported, strongest first, each
    described by its real value — so every reason supports the decision shown."""
    features = features or {}
    explanations, seen = [], set()
    for feat, val in sorted(shap_per_feat.items(), key=lambda x: x[1], reverse=True):
        if val <= 0 or len(explanations) == 4:
            break
        group = _REASON_GROUP.get(feat)
        if group is None or group in seen:
            continue
        seen.add(group)
        msg = _reason_for(group, features)
        if msg:
            explanations.append(msg)
    return explanations if explanations else ["Based on current market conditions and farm data."]


# ─────────────────────────── rule-based fallback ─────────────────────────────

def _rule_based_decision(
    current_price: float,
    predicted_price_7d: float,
    storage_capacity_kg: float,
    quantity_kg: float,
    rain_probability_pct: float = 15.0,
    demand_score: float = 0.5,
    days_since_harvest: int = 0,
) -> tuple[str, float, list[str]]:
    """Pure rule-based engine. No ML dependency — always works."""
    price_delta_pct = (predicted_price_7d - current_price) / max(current_price, 0.01)
    can_store = storage_capacity_kg >= quantity_kg

    if rain_probability_pct > 60 and not can_store:
        return (
            "SELL_NOW", 0.85,
            [
                f"Rain probability is high ({rain_probability_pct:.0f}%) and you have no storage.",
                "Selling now protects you from crop spoilage risk.",
            ],
        )

    if demand_score > 0.75 and price_delta_pct >= 0.0:
        return (
            "SELL_NOW", 0.80,
            [
                "Buyer demand in your area is strong right now.",
                "Current price is fair — take advantage of the demand.",
            ],
        )

    if price_delta_pct >= 0.10 and can_store:
        return (
            "STORE", 0.78,
            [
                f"Price is expected to rise by {price_delta_pct*100:.1f}% in 7 days.",
                f"You have enough storage ({storage_capacity_kg:.0f} kg available).",
                "Holding now will earn more per kg after accounting for storage cost.",
            ],
        )

    if price_delta_pct >= 0.08 and not can_store:
        return (
            "AGGREGATE", 0.74,
            [
                f"Price is expected to rise {price_delta_pct*100:.1f}% but your storage is insufficient.",
                "Pooling with your local FPO unlocks shared storage and bulk buyer access.",
                "FPO aggregation also gives you stronger negotiating power.",
            ],
        )

    if price_delta_pct <= -0.05:
        return (
            "SELL_NOW", 0.82,
            [
                f"Price is forecast to fall {abs(price_delta_pct)*100:.1f}% this week.",
                "Selling now secures today's better margin.",
            ],
        )

    if days_since_harvest > 14 and not can_store:
        return (
            "SELL_NOW", 0.70,
            [
                f"Crop harvested {days_since_harvest} days ago — perishability risk is increasing.",
                "Selling now prevents quality deterioration and price penalty.",
            ],
        )

    return (
        "WAIT", 0.62,
        [
            "Market prices are stable with minor expected fluctuation.",
            "Short wait recommended to observe buyer demand trends before committing.",
        ],
    )


# ─────────────────────────── main public API ─────────────────────────────────

def recommend_action(
    crop_name: str,
    current_price_per_kg: float,
    quantity_kg: float,
    storage_capacity_kg: float = 0.0,
    transport_cost_per_kg: float = 0.0,
    storage_cost_per_kg: float = 0.0,
    district: str = "Central",
    days_since_harvest: int = 0,
    demand_score: float = 0.5,
    price_volatility_30d: float | None = None,
    distance_to_nearest_buyer_km: float = 20.0,
) -> dict:
    """
    Main entry point — called by routes_decision.py and the agent.

    Returns a dict with:
      action, confidence, reasons, shap_feature_contributions,
      net_realization_per_kg, logistics, demand_level,
      weather_condition, and full input echo for traceability.
    """
    from app.services.price_forecast_service import forecast_price, price_volatility_30d as crop_volatility
    from app.services.demand_forecast_service import get_demand_forecast
    from app.services.weather_service import get_weather_forecast
    from app.services.net_realization import calculate_net_realization
    from app.services.logistics_service import calculate_logistics

    predicted_price = forecast_price(crop_name, current_price_per_kg, horizon_days=7)
    if price_volatility_30d is None:  # measured from the crop's real price history
        price_volatility_30d = crop_volatility(crop_name)
    demand = get_demand_forecast(crop_name, district)
    weather = get_weather_forecast(district=district)
    rain_prob = weather.get("rain_probability_pct", 15.0)
    actual_demand_score = demand.get("demand_score", demand_score)

    features = {
        "current_price": current_price_per_kg,
        "predicted_price_7d": predicted_price,
        "price_volatility_30d": price_volatility_30d,
        "storage_capacity_kg": storage_capacity_kg,
        "quantity_kg": quantity_kg,
        "days_since_harvest": days_since_harvest,
        "distance_to_nearest_buyer_km": distance_to_nearest_buyer_km,
        "rain_probability_pct": rain_prob,
        "demand_score": actual_demand_score,
    }
    features = _engineer_features(features)

    model, labels = _load_xgb_model()
    shap_per_feat = {}

    if model is not None:
        try:
            import pandas as pd
            all_features = FEATURE_COLUMNS + ["price_change_pct", "has_storage", "expected_gain_per_kg"]
            available = [c for c in all_features if c in features]
            X = pd.DataFrame([{c: features.get(c, 0.0) for c in available}])

            proba = model.predict_proba(X)[0]
            pred_idx = proba.argmax()
            action = labels[pred_idx]
            confidence = round(float(proba[pred_idx]), 3)

            shap_per_feat = _get_shap_explanation(model, features, labels)
            reasons = _human_readable_shap(shap_per_feat, features)
            engine_used = "XGBoost"
        except Exception as e:
            action, confidence, reasons = _rule_based_decision(
                current_price_per_kg, predicted_price, storage_capacity_kg,
                quantity_kg, rain_prob, actual_demand_score, days_since_harvest
            )
            engine_used = f"Rule-based (ML error: {e})"
    else:
        action, confidence, reasons = _rule_based_decision(
            current_price_per_kg, predicted_price, storage_capacity_kg,
            quantity_kg, rain_prob, actual_demand_score, days_since_harvest
        )
        engine_used = "Rule-based (model not yet trained — run train_decision_model.py)"

    sell_price = current_price_per_kg if action == "SELL_NOW" else predicted_price
    storage_cost = storage_cost_per_kg if action in ("STORE", "WAIT") else 0.0
    net_realization = calculate_net_realization(
        selling_price_per_kg=sell_price,
        transport_cost_per_kg=transport_cost_per_kg,
        storage_cost_per_kg=storage_cost,
    )

    logistics = calculate_logistics(
        origin=district,
        destination=f"{district} Central Mandi",
        quantity_kg=quantity_kg,
        is_fpo_pooled=(action == "AGGREGATE"),
    )

    return {
        "action": action,
        "confidence": confidence,
        "engine": engine_used,
        "reasons": reasons,
        "explanation": " ".join(reasons),
        "crop_name": crop_name,
        "quantity_kg": quantity_kg,
        "district": district,
        "current_price_per_kg": current_price_per_kg,
        "predicted_price_per_kg_7d": predicted_price,
        "demand_level": demand.get("demand_level", "Moderate"),
        "demand_forecast": demand,
        "weather_condition": weather.get("weather_condition", "Clear"),
        "rain_probability_pct": rain_prob,
        "net_realization_per_kg": net_realization,
        "total_net_realization": round(net_realization * quantity_kg, 2),
        "shap_feature_contributions": shap_per_feat,
        "logistics": logistics,
    }
