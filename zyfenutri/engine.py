"""The calculation: one document in, one document out.

    from zyfenutri import compute
    result = compute({"cooking_minutes": 30, "fermentation_hours": 36,
                      "ingredients": [...]})

Input and output are plain dictionaries, which is also exactly what YAML and
JSON give you. The document is read into a `recipe.Recipe`, and the recipe's
sheet is written back out with what a label needs.

An unknown anywhere — an ingredient without composition or weight, a missing
setting, a gap in a transform — makes the affected values unknown in the
product. Never a zero, never a partial sum.

The shape of both documents is described in the README.
"""
from collections.abc import Callable

from zyfenutri import transforms as tf
from zyfenutri.checks import ADDITIVE, MASS_BALANCE_SUSPECT_G, mass_balance
from zyfenutri.label import CLAIMS, claims, declared_label, energy
from zyfenutri.nutrients import NUTRIENTS, SUBSET_OF, NutritionFacts
from zyfenutri.recipe import Ingredient, Recipe


def _step(make: Callable[[float], tf.Transform], value: object, unknown: str,
          missing: list[str], what: str) -> tf.Transform:
    """A transform from its setting; an `Unknown` one if the setting is absent or wrong."""
    if value is None:
        missing.append(f"no {what}")
        return tf.Unknown(unknown)
    try:
        return make(value)
    except (TypeError, ValueError):
        missing.append(f"invalid {what}: {value!r}")
        return tf.Unknown(unknown)


def _ingredient(raw: dict, document: dict, missing: list[str]) -> tuple[dict, Ingredient | None]:
    """One ingredient: its line on the sheet, and what enters the recipe."""
    name = raw.get("name") or "—"
    role = (raw.get("role") or "").strip().lower()
    line: dict = {"name": name, "role": role or None, "counted": True,
                  "transforms": [], "contributes_g": {}}

    if excluded := tf.EXCLUDED.get(role):
        line.update(counted=False, excluded_because=excluded)
        return line, None

    facts = NutritionFacts.from_mapping(raw.get("per_100g"))
    weight = raw.get("weight_g")
    if facts == NutritionFacts():
        missing.append(f"{name} — no composition given")
    else:
        line["incomplete_sheet"] = list(facts.unknown)
        missing.extend(f"{name} — sheet has no {n}" for n in facts.unknown)
    if not weight:
        missing.append(f"{name} — no weight given")
        facts = NutritionFacts()     # an ingredient of unknown mass: all unknown

    steps = tf.PIPELINE.get(role, ())
    transforms: list[tf.Transform] = []
    # The weight before any transform, hulls included: what the hulls weighed
    # is in the yield factor, not here.
    raw_mass = float(weight or 0.0)
    if "dehulling" in steps and raw.get("dehulled"):
        transforms.append(tf.Dehulling())
    if "roasting" in steps and raw.get("roasted"):
        transforms.append(tf.Roasting())
    if "soaking" in steps:
        transforms.append(tf.Soaking())
    if "cooking" in steps:
        # ⚠️ Cooking time belongs to the INGREDIENT, with the document as a
        # fallback. A soybean, a lentil and a chickpea do not cook for the same
        # time, and they cook in separate pots: one duration for a mixed recipe
        # would apply to one substrate a cooking it never had, and every
        # coefficient here is a function of time.
        #
        # Fermentation is the opposite: the whole block incubates together, for
        # the same hours. It is a fact of the batch, and stays on the document.
        minutes = raw.get("cooking_minutes")
        if minutes is None:
            minutes = document.get("cooking_minutes")
        transforms.append(_step(tf.Cooking, minutes, "Cuisson (durée inconnue)",
                                missing, f"cooking time for {name} (cooking_minutes)"))
    if "fermentation" in steps:
        transforms.append(_step(tf.Fermentation, document.get("fermentation_hours"),
                                "Fermentation (durée inconnue)", missing,
                                "fermentation time (fermentation_hours)"))

    # What this ingredient's mass becomes, from raw weight to harvest. Anything
    # that is not a substrate keeps its mass unless the caller says otherwise —
    # a laboratory sample, for instance, loses water while it ferments.
    yield_factor = raw.get("yield")
    ingredient = Ingredient(name=name, facts=facts, raw_mass=raw_mass,
                            transforms=tuple(transforms), yield_factor=yield_factor or 1.0)

    prepared = tf.process(facts, ingredient.transforms)
    line["transforms"] = [t.label for t in ingredient.transforms]
    line["contributes_g"] = {n: None if v is None else round(raw_mass * v / 100, 3)
                             for n, v in prepared.as_dict().items()}
    line["yield_known"] = role != "substrate" or bool(raw.get("yield"))
    return line, ingredient


def _plain(value: object) -> object:
    """Tuples as lists: YAML cannot write a tuple."""
    if isinstance(value, tuple | list):
        return [_plain(v) for v in value]
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    return value


def compute(document: dict) -> dict:
    """Nutritional composition per 100 g of finished tempeh.

    Never raises on missing data: it reports. `complete` says whether the
    result may be put on a label, and `missing` says what stands in the way.
    """
    missing: list[str] = []
    warnings: list[str] = []
    pairs = [_ingredient(raw, document, missing) for raw in document.get("ingredients") or []]
    lines = [line for line, _ in pairs]
    counted = tuple(i for _, i in pairs if i is not None)

    # ⚠️ The weight of tempeh is ALWAYS predicted, from the yield factors. There
    # is no weighed harvest to give: a label carries an average value, not one
    # batch's, and a weighed batch would make the sheet move from one making to
    # the next. The yield factor is the single denominator.
    # ⚠️ Pas d'exigence de substrat : un échantillon de laboratoire, pris après
    # cuisson, n'en porte pas et a pourtant un rendement mesuré. Ce qu'il faut,
    # c'est que CHAQUE intrant compté sache ce que sa masse devient.
    if counted and all(line.get("yield_known", True) for line in lines):
        product_mass = round(sum(i.raw_mass * i.yield_factor for i in counted), 1)
    else:
        product_mass = None
        missing.append("no yield factor on a substrate: the weight of tempeh "
                       "cannot be worked out")
    for line in lines:
        line.pop("yield_known", None)

    recipe = Recipe(name=document.get("recipe") or "—", ingredients=counted,
                    product_mass=product_mass)
    facts = recipe.facts() if counted and product_mass else NutritionFacts()

    # Exact all the way to `declared_label`, which is the only thing that rounds
    # a value someone reads. Rounding here as well would move the printed
    # figure: 2.449 g would go through 2.45 and come out written "2,5 g".
    exact = facts.as_dict()
    # A "dont" above its total has no physical meaning. Fermentation raises the
    # share of saturates while the fat they come from stays put, and nothing
    # upstream caps one against the other.
    for subset, total in SUBSET_OF.items():
        if exact[subset] is not None and exact[total] is not None:
            exact[subset] = min(exact[subset], exact[total])
    if counted and product_mass:
        missing.extend(f"{n} unknown in the product: an ingredient or a transform "
                       "does not know it yet" for n in NUTRIENTS if exact[n] is None)

    kj, kcal = energy(exact)
    exact_full = {**exact, "energy_kj": kj, "energy_kcal": kcal}

    # The same values, rounded once for reading. Nothing reads them back: the
    # label below is written from `exact_full`, not from these.
    per_100g = {n: None if v is None else round(v, 2) for n, v in exact.items()}
    per_100g_full = {**per_100g,
                     "energy_kj": None if kj is None else round(kj, 1),
                     "energy_kcal": None if kcal is None else round(kcal, 1)}

    balance = (mass_balance(exact)
               if all(exact[n] is not None for n in ADDITIVE) else None)
    if balance is not None and balance > MASS_BALANCE_SUSPECT_G:
        warnings.append(f"macronutrients add up to {balance:g} g per 100 g: "
                        "almost nothing left for water and ash")
    if any(raw.get("raw_weight_g") is not None for raw in document.get("ingredients") or []):
        warnings.append("raw_weight_g is no longer read: weight_g is the weight before any "
                        "transform, hulls included, and their loss is in the yield factor")
    if any(raw.get("roasting_intensity") is not None for raw in document.get("ingredients") or []):
        warnings.append("roasting_intensity is no longer read: roasting is yes or no (roasted)")
    if document.get("soaking_hours") is not None:
        warnings.append("soaking_hours is no longer read: soaking is taken as one night, "
                        "10 to 15 h")
    if document.get("coefficients"):
        warnings.append("coefficients are no longer read from the document: "
                        "they live in zyfenutri/transforms.py, each with its source")

    missing = list(dict.fromkeys(missing))
    return {
        "recipe": document.get("recipe"),
        # The denominator of the single division, in grams.
        "tempeh_g": product_mass,
        "complete": bool(counted) and bool(product_mass) and not missing,
        "per_100g": per_100g_full,
        "label": declared_label(exact_full),
        "claims": (allowed := claims(exact_full)),
        "dry_matter_g": balance,
        "ingredients": lines,
        "missing": missing,
        "warnings": warnings,
        "steps": _steps(recipe, product_mass, per_100g, allowed, exact_full),
        "coefficients": _plain(tf.COEFFICIENTS),
    }


def _steps(recipe: Recipe, product_mass: float | None,
           per_100g: dict[str, float | None], allowed: dict[str, bool],
           exact: dict[str, float | None]) -> list[str]:
    """The chain, spelled out. This is the sheet one shows when challenged."""
    n = len(recipe.ingredients)
    out = [f"Apport de chaque intrant : masse pesée × composition pour 100 g "
           f"({n} intrant{'s' if n > 1 else ''})", *recipe.steps()]
    if product_mass:
        # ⚠️ Le facteur de rendement porte DÉJÀ tout ce qui change la masse d'un
        # substrat, du grain brut à la récolte. La fiche n'a donc pas à détailler
        # ici ce que cette division recouvre : elle dit par quoi on divise.
        out.append(f"Ramené à 100 g de produit fini : ÷ {product_mass:g} g de tempeh, "
                   "donnés par les facteurs de rendement")
        out.append("Énergie calculée depuis les macros (annexe XIV), jamais recopiée")
        out.extend(_claim_steps(allowed, claims(exact, margin=False)))
    if any(v is None for v in per_100g.values()):
        out.append("Une valeur inconnue d'un intrant ou d'une transformation rend la valeur "
                   "du produit inconnue : elle n'est jamais remplacée par un zéro")
    return out


def _strongest(allowed: dict[str, bool]) -> list[str]:
    """A "riche" claim says all a "source" one would: name only the stronger."""
    return [n for n in CLAIMS if allowed[n]
            and not (n.startswith("source_of_") and allowed[n.replace("source_of_", "high_")])]


def _claim_steps(allowed: dict[str, bool], at_threshold: dict[str, bool]) -> list[str]:
    said = _strongest(allowed)
    out = ["Allégations permises (règlement (CE) 1924/2006), la valeur abaissée de sa "
           "tolérance : " + (", ".join(CLAIMS[n] for n in said).lower() if said else "aucune")]
    close = [n for n in _strongest(at_threshold) if not allowed[n]]
    if close:
        out.append("Seuil atteint mais dans la marge de tolérance, à confirmer par une analyse : "
                   + ", ".join(CLAIMS[n] for n in close).lower())
    return out
