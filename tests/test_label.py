"""Annex XIV energy, table 4 rounding, table 1 tolerances.

These are legal figures, checked against the source documents on 2026-09-12.
They are not opinions, and a failure here means the label would be wrong.
"""
import pytest

from zyfenutri import claims, declared, declared_label, energy, tolerance
from zyfenutri.label import SALT_DECLARED_MENTION, SALT_NEGLIGIBLE_G

SHEET = {"fat": 10.0, "carbs": 5.0, "protein": 20.0, "fibre": 6.0}


def test_energy_uses_annex_xiv_factors():
    kj, kcal = energy(SHEET)
    assert kj == pytest.approx(10 * 37 + 5 * 17 + 20 * 17 + 6 * 8)
    assert kcal == pytest.approx(10 * 9 + 5 * 4 + 20 * 4 + 6 * 2)


def test_kcal_is_not_kj_divided_by_4184():
    """Annex XIV gives two independent sets of factors. Converting would make
    the two printed figures disagree with each other."""
    kj, kcal = energy(SHEET)
    assert kcal != pytest.approx(kj / 4.184, rel=1e-3)


def test_a_missing_macro_yields_no_energy_at_all():
    """Better nothing than an energy short of one nutrient."""
    assert energy({**SHEET, "fibre": None}) == (None, None)


@pytest.mark.parametrize("name, value, written", [
    ("fat", 12.4, "12 g"),          # >= 10 g : to the gram
    ("fat", 9.54, "9,5 g"),         # < 10 g : to the decigram
    ("fat", 0.4, "< 0,5 g"),        # negligible
    ("saturates", 0.05, "< 0,1 g"), # saturates have a lower threshold
    ("salt", 1.44, "1,4 g"),        # >= 1 g : decigram
    ("salt", 0.35, "0,35 g"),       # < 1 g : centigram
    ("energy_kj", 876.3, "876 kJ"),
    ("energy_kcal", 210.4, "210 kcal"),
])
def test_rounding_follows_table_4(name, value, written):
    assert declared(name, value) == written


def test_an_unknown_value_has_no_written_form():
    """A dash on screen, never a zero: "0 g" is a claim."""
    assert declared("fat", None) is None


def test_salt_is_never_zero_and_is_written_below_the_threshold():
    """A tempeh's salt is not added: it is the sodium naturally in the inputs.
    So it is never nil, and always under the negligibility threshold."""
    assert SALT_NEGLIGIBLE_G == 0.0125
    assert SALT_DECLARED_MENTION == "0,01"
    # The threshold and the printed text differ: printing the threshold would
    # give "< 0,0125 g", which appears on no label anywhere.
    for tiny in (0.004, 0.01, 0.0125):
        assert declared("salt", tiny) == "< 0,01 g"
    assert declared("salt", 0.02) == "0,02 g"


def test_energy_is_not_rounded():
    """`declared` rounds to the whole unit. Rounding here too would move that
    figure: 577.481 kJ through the decigram is 577.5, which prints "578 kJ"."""
    kj, _ = energy({"fat": 3.013, "carbs": 20.0, "protein": 6.0, "fibre": 3.0})
    assert kj == pytest.approx(577.481)
    assert declared("energy_kj", kj) == "577 kJ"
    assert declared("energy_kj", round(kj, 1)) == "578 kJ"  # what two rounds would give


@pytest.mark.parametrize("name, value, written", [
    ("protein", 2.449, "2,4 g"),   # through the centigram: 2.45, printed "2,5 g"
    ("fibre", 3.9499, "3,9 g"),    # through the centigram: 3.95, printed "4,0 g"
    ("fat", 0.5049, "0,5 g"),      # through the centigram: 0.50, called negligible
])
def test_a_value_is_rounded_once_only(name, value, written):
    """Table 4 rounds the computed value, not a value already rounded. Two
    rounds in a row move the figure by a decigram, and can turn a value above
    the negligibility threshold into a "< 0,5 g" — which is a claim, not a
    rounding."""
    assert declared(name, value) == written
    assert declared(name, round(value, 2)) != written  # what two rounds would give


def test_the_label_carries_the_nine_values():
    label = declared_label({**SHEET, "saturates": 2.0, "sugars": 1.0,
                            "salt": 0.01, "energy_kj": 876.3, "energy_kcal": 210.4})
    assert label["energy"] == "876 kJ / 210 kcal"
    assert set(label) == {"energy", "energy_kj", "energy_kcal", "fat", "saturates",
                          "carbs", "sugars", "fibre", "protein", "salt"}


def test_the_energy_comes_joined_and_apart():
    """A caller holding energy in two fields takes the two mentions as they
    are. Writing them again from a rounded value would round twice."""
    label = declared_label({**SHEET, "energy_kj": 876.3, "energy_kcal": 210.4})
    assert (label["energy_kj"], label["energy_kcal"]) == ("876 kJ", "210 kcal")
    assert label["energy"] == f'{label["energy_kj"]} / {label["energy_kcal"]}'


@pytest.mark.parametrize("name, value, expected", [
    ("fibre", 6.0, 2.0),        # under 10 g: ABSOLUTE, and far wider than 20 %
    ("salt", 0.02, 0.375),      # under 1,25 g: absolute
    ("protein", 20.0, 4.0),     # 10-40 g: 20 %
    ("fat", 50.0, 8.0),         # over 40 g: absolute again
])
def test_tolerance_is_not_twenty_percent_everywhere(name, value, expected):
    """The point of table 1: under the thresholds an ABSOLUTE margin applies,
    often much wider. A "30 % error" says nothing until you know on what."""
    assert tolerance(name, value) == pytest.approx(expected)


# --- Nutrition claims: annex of Regulation (EC) 1924/2006 ---------------------
# Judged with the margin by default: the value lowered by its table 1
# tolerance must still reach the threshold (tolerance guidance, point 5.3).

def at_threshold(**values):
    return claims(values, margin=False)


def test_protein_claims_follow_the_share_of_energy():
    # 4 x 20 g = 80 kcal of 400 kcal: 20 %, exactly the "riche" threshold.
    rich = at_threshold(protein=20.0, fibre=0.0, energy_kcal=400.0)
    assert rich["high_protein"] is True and rich["source_of_protein"] is True
    # 4 x 12 g = 48 kcal of 400 kcal: 12 %, a source but not rich.
    source = at_threshold(protein=12.0, fibre=0.0, energy_kcal=400.0)
    assert source["source_of_protein"] is True and source["high_protein"] is False
    assert at_threshold(protein=11.9, fibre=0.0, energy_kcal=400.0)["source_of_protein"] is False


@pytest.mark.parametrize("fibre, kcal, source, rich", [
    (3.0, 400.0, True, False),     # 3 g / 100 g
    (6.0, 400.0, True, True),      # 6 g / 100 g
    (2.0, 100.0, True, False),     # under 3 g / 100 g, but 2 g / 100 kcal
    (4.0, 120.0, True, True),      # under 6 g / 100 g, but 3,3 g / 100 kcal
    (2.9, 400.0, False, False),
])
def test_fibre_claims_take_either_basis(fibre, kcal, source, rich):
    allowed = at_threshold(protein=0.0, fibre=fibre, energy_kcal=kcal)
    assert (allowed["source_of_fibre"], allowed["high_fibre"]) == (source, rich)


@pytest.mark.parametrize("fibre, source, rich", [
    (6.3, True, False),            # 6,3 - 2 = 4,3 g: a source, not rich
    (7.9, True, False),
    (8.0, True, True),             # 8 - 2 = 6 g: rich from 8 g on
    (4.9, False, False),
    (5.0, True, False),            # 5 - 2 = 3 g: a source from 5 g on
])
def test_the_margin_takes_the_tolerance_off_first(fibre, source, rich):
    allowed = claims({"protein": 0.0, "fibre": fibre, "energy_kcal": 400.0})
    assert (allowed["source_of_fibre"], allowed["high_fibre"]) == (source, rich)


def test_the_margin_applies_to_the_protein_share_too():
    # 20 g is 20 % of 400 kcal, but 20 - 20 % = 16 g is only 16 %.
    allowed = claims({"protein": 20.0, "fibre": 0.0, "energy_kcal": 400.0})
    assert allowed["high_protein"] is False and allowed["source_of_protein"] is True


def test_claims_are_judged_on_the_exact_value():
    # 2,96 g prints "3,0 g", but is not 3 g: no claim on a rounded value.
    assert at_threshold(protein=0.0, fibre=2.96, energy_kcal=400.0)["source_of_fibre"] is False


def test_energy_is_computed_when_not_given():
    assert claims(SHEET) == claims({**SHEET, "energy_kcal": energy(SHEET)[1]})


def test_an_unknown_value_allows_no_claim_it_would_need():
    assert claims({"protein": None, "fibre": 9.0, "carbs": 5.0, "fat": 1.0}) == {
        "source_of_protein": False, "high_protein": False,
        "source_of_fibre": True, "high_fibre": True}   # 9 g / 100 g needs no energy
    assert set(claims({}).values()) == {False}
